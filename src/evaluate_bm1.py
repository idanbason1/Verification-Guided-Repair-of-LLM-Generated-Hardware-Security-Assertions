from pathlib import Path
import subprocess
import pandas as pd
import shutil

ROOT = Path(__file__).resolve().parent.parent

RESULTS = ROOT / "results"
GENERATED = ROOT / "generated"

CSV_PATH = RESULTS / "bm1_compile_results.csv"

CORRECT_DUT = ROOT / "benchmarks" / "bm1" / "dut_correct.sv"
BUGGY_DUT = ROOT / "benchmarks" / "bm1" / "dut_buggy.sv"
TB = ROOT / "benchmarks" / "bm1" / "tb.sv"


def checker_code(assertion: str) -> str:
    return f"""
module bm1_checker (
    input logic clk,
    input logic rst,
    input logic lock,
    input logic w_en,
    input logic data_in,
    input logic data
);

{assertion}

endmodule
"""


def run_simulation(assertion: str, seed: int, dut_type: str):
    checker_path = GENERATED / f"semantic_checker_seed_{seed}.sv"
    checker_path.write_text(checker_code(assertion))

    if dut_type == "correct":
        dut = CORRECT_DUT
    else:
        dut = BUGGY_DUT

    build_dir = ROOT / f"obj_semantic_{seed}_{dut_type}"

    if build_dir.exists():
        shutil.rmtree(build_dir)

    compile_command = [
        "verilator",
        "--binary",
        "--timing",
        "--assert",
        "-Wno-fatal",
        "--top-module",
        "tb",
        "--Mdir",
        str(build_dir),
        str(dut),
        str(checker_path),
        str(TB),
    ]

    compile_result = subprocess.run(
        compile_command,
        capture_output=True,
        text=True,
    )

    compile_output = compile_result.stdout + compile_result.stderr

    if compile_result.returncode != 0:
        return {
            "build_success": False,
            "simulation_pass": False,
            "assertion_failed": False,
            "output": compile_output,
        }

    executable = build_dir / "Vtb"

    run_result = subprocess.run(
        [str(executable)],
        capture_output=True,
        text=True,
    )

    output = run_result.stdout + run_result.stderr

    assertion_failed = "Assertion failed" in output

    return {
        "build_success": True,
        "simulation_pass": run_result.returncode == 0,
        "assertion_failed": assertion_failed,
        "output": output,
    }


df = pd.read_csv(CSV_PATH)

results = []

for _, row in df.iterrows():

    seed = int(row["seed"])

    compile_before = bool(row["compile_before"])
    compile_after = bool(row["compile_after"])

    if compile_before:
        assertion = str(row["assertion"])
        source = "original"

    elif compile_after and pd.notna(row["repaired_assertion"]):
        assertion = str(row["repaired_assertion"])
        source = "repaired"

    else:
        print(f"Seed {seed}: no compiling assertion -> skipping semantic test")

        results.append({
            "seed": seed,
            "assertion_source": "none",
            "correct_dut_pass": False,
            "buggy_dut_detected": False,
            "behaviorally_correct": False,
        })

        continue

    print(f"\n===== SEED {seed} ({source}) =====")

    print("Testing Correct DUT...")

    correct_result = run_simulation(
        assertion,
        seed,
        "correct"
    )

    correct_pass = (
        correct_result["build_success"]
        and correct_result["simulation_pass"]
        and not correct_result["assertion_failed"]
    )

    print("Correct DUT pass:", correct_pass)

    print("Testing Buggy DUT...")

    buggy_result = run_simulation(
        assertion,
        seed,
        "buggy"
    )

    buggy_detected = (
        buggy_result["build_success"]
        and buggy_result["assertion_failed"]
    )

    print("Bug detected:", buggy_detected)

    behaviorally_correct = (
        correct_pass
        and buggy_detected
    )

    print(
        "Behaviorally correct:",
        behaviorally_correct
    )

    results.append({
        "seed": seed,
        "assertion_source": source,
        "correct_dut_pass": correct_pass,
        "buggy_dut_detected": buggy_detected,
        "behaviorally_correct": behaviorally_correct,
    })


result_df = pd.DataFrame(results)

output_path = RESULTS / "bm1_semantic_results.csv"

result_df.to_csv(
    output_path,
    index=False
)

print("\n================================")
print("SEMANTIC EVALUATION COMPLETE")
print("================================")

print(result_df)

print("\nCorrect DUT pass rate:")
print(result_df["correct_dut_pass"].mean())

print("\nBuggy DUT detection rate:")
print(result_df["buggy_dut_detected"].mean())

print("\nBehavioral correctness rate:")
print(result_df["behaviorally_correct"].mean())

print("\nSaved to:")
print(output_path)
