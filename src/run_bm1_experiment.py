from pathlib import Path
import subprocess
import ollama
import pandas as pd
import re

ROOT = Path(__file__).resolve().parent.parent
DUT_PATH = ROOT / "benchmarks" / "bm1" / "dut_correct.sv"
GENERATED = ROOT / "generated"
RESULTS = ROOT / "results"

GENERATED.mkdir(exist_ok=True)
RESULTS.mkdir(exist_ok=True)

MODEL = "qwen2.5-coder:7b"


def clean_output(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:systemverilog|verilog)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def generate_assertion(seed: int) -> str:
    dut = DUT_PATH.read_text()

    prompt = f"""
You are a hardware security verification engineer.

Design Under Test:

{dut}

Generate one SystemVerilog concurrent assertion for this security requirement:

The data register must not change when it is locked.

Requirements:
- Use signal names from the design.
- Check on the positive edge of clk.
- Account for clock-cycle timing.
- Return ONLY one assert property statement.
- Do not return a module.
- No explanation.
- No Markdown.
"""

    response = ollama.chat(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "Generate syntactically valid SystemVerilog assertions."
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        options={
            "temperature": 0.4,
            "seed": seed
        }
    )

    try:
        text = response.message.content
    except AttributeError:
        text = response["message"]["content"]

    return clean_output(text)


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


def compile_assertion(assertion: str, suffix: str):
    path = GENERATED / f"bm1_checker_{suffix}.sv"
    path.write_text(checker_code(assertion))

    command = [
        "verilator",
        "--lint-only",
        "--timing",
        "--assert",
        "-Wno-fatal",
        str(path)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )

    output = result.stdout + result.stderr
    return result.returncode == 0, output


def repair_assertion(assertion: str, error: str, seed: int) -> str:
    prompt = f"""
You are repairing a SystemVerilog security assertion.

Security requirement:
The value of data must not change while the register is locked.

Available signals:
clk
rst
lock
w_en
data_in
data

ORIGINAL ASSERTION:
{assertion}

VERILATOR DIAGNOSTIC:
{error}

Perform the MINIMUM possible edit required to fix the compiler error.

Rules:
- Preserve the logical structure of the original assertion.
- Do NOT replace expressions that already compile correctly.
- Do NOT introduce a different security condition.
- Do NOT replace a temporal comparison with a comparison to another signal.
- If an unsupported temporal function is used, replace it with the appropriate valid SystemVerilog temporal function.
- Use only the available signals.
- Return ONLY one corrected assert property statement.
- No explanation.
- No Markdown.
"""

    response = ollama.chat(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "Repair SystemVerilog assertions using compiler diagnostics."
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        options={
            "temperature": 0.2,
            "seed": seed
        }
    )

    try:
        text = response.message.content
    except AttributeError:
        text = response["message"]["content"]

    return clean_output(text)


rows = []

for seed in range(1, 11):

    print(f"\n===== SEED {seed} =====")

    assertion = generate_assertion(seed)

    print("Generated:")
    print(assertion)

    compile_before, error = compile_assertion(
        assertion,
        f"{seed}_before"
    )

    repaired = ""
    compile_after = compile_before

    if not compile_before:

        print("Compile failed -> sending feedback")

        repaired = repair_assertion(
            assertion,
            error,
            seed
        )

        print("Repaired:")
        print(repaired)

        compile_after, error_after = compile_assertion(
            repaired,
            f"{seed}_after"
        )

    else:
        print("Compile PASS")

    rows.append({
        "seed": seed,
        "assertion": assertion,
        "compile_before": compile_before,
        "compiler_error": error if not compile_before else "",
        "repaired_assertion": repaired,
        "compile_after": compile_after
    })


df = pd.DataFrame(rows)

output_path = RESULTS / "bm1_compile_results.csv"
df.to_csv(output_path, index=False)

print("\n==============================")
print("EXPERIMENT COMPLETE")
print("==============================")

print(df[
    [
        "seed",
        "compile_before",
        "compile_after"
    ]
])

print("\nInitial compile rate:")
print(df["compile_before"].mean())

print("\nPost-feedback compile rate:")
print(df["compile_after"].mean())

print(f"\nSaved to: {output_path}")
