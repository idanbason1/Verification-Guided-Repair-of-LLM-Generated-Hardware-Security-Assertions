from pathlib import Path
import subprocess
import shutil
import re

import ollama
import pandas as pd


# ============================================================
# GLOBAL CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parent.parent

GENERATED_ROOT = (
    ROOT
    / "generated"
    / "final_verification_guided_experiment"
)

RESULTS_ROOT = ROOT / "results"

GENERATED_ROOT.mkdir(
    parents=True,
    exist_ok=True,
)

RESULTS_ROOT.mkdir(
    parents=True,
    exist_ok=True,
)

MODEL = "qwen2.5-coder:7b"

NUM_SEEDS = 10

PROMPT_TYPES = [
    "brief",
    "detailed",
]

# Maximum semantic repair attempts.
MAX_SEMANTIC_ROUNDS = 2


# ============================================================
# BENCHMARK CONFIGURATION
# ============================================================

BENCHMARKS = {

    # ========================================================
    # BM1 - LOCKABLE REGISTER
    # ========================================================

    "bm1": {

        "checker_module": "bm1_checker",

        "requirements": {

            "brief": (
                "The data register must not change when it is locked."
            ),

            "detailed": (
                "At every positive edge of clk, if data differs from "
                "its value in the previous sampled clock cycle, "
                "lock must have been 0 in the previous sampled "
                "clock cycle. Ignore checking while rst is asserted."
            ),
        },

        "signals": [
            "clk",
            "rst",
            "lock",
            "w_en",
            "data_in",
            "data",
        ],

        "ports": """
    input logic clk,
    input logic rst,
    input logic lock,
    input logic w_en,
    input logic data_in,
    input logic data
""",

        "correct_dut":
            ROOT / "benchmarks" / "bm1" / "dut_correct.sv",

        "buggy_dut":
            ROOT / "benchmarks" / "bm1" / "dut_buggy.sv",

        "tb":
            ROOT / "benchmarks" / "bm1" / "tb.sv",

        # Added automatically to a temporary copy of the TB.
        # We sample at negedge so DUT state from the previous
        # posedge has already stabilized.
        "trace_monitor": """
    integer trace_cycle = 0;

    always @(negedge clk) begin
        trace_cycle = trace_cycle + 1;

        $display(
            "TRACE cycle=%0d rst=%0b lock=%0b w_en=%0b data_in=%0b data=%0b",
            trace_cycle,
            rst,
            lock,
            w_en,
            data_in,
            data
        );
    end
""",
    },


    # ========================================================
    # BM2 - TRAFFIC LIGHT
    # ========================================================

    "bm2": {

        "checker_module": "bm2_checker",

        "requirements": {

            "brief": (
                "The traffic light must change to RED only from YELLOW."
            ),

            "detailed": (
                "At every positive edge of clk, when red becomes 1 "
                "after being 0 in the previous sampled clock cycle, "
                "yellow must have been 1 in the previous sampled "
                "clock cycle. Ignore checking while rst is asserted."
            ),
        },

        "signals": [
            "clk",
            "rst",
            "walk_req",
            "red",
            "yellow",
            "green",
        ],

        "ports": """
    input logic clk,
    input logic rst,
    input logic walk_req,
    input logic red,
    input logic yellow,
    input logic green
""",

        "correct_dut":
            ROOT / "benchmarks" / "bm2" / "dut_correct.sv",

        "buggy_dut":
            ROOT / "benchmarks" / "bm2" / "dut_buggy.sv",

        "tb":
            ROOT / "benchmarks" / "bm2" / "tb.sv",

        "trace_monitor": """
    integer trace_cycle = 0;

    always @(negedge clk) begin
        trace_cycle = trace_cycle + 1;

        $display(
            "TRACE cycle=%0d rst=%0b walk_req=%0b red=%0b yellow=%0b green=%0b",
            trace_cycle,
            rst,
            walk_req,
            red,
            yellow,
            green
        );
    end
""",
    },
}


# ============================================================
# CLEAN MODEL OUTPUT
# ============================================================

def clean_output(text: str) -> str:

    text = text.strip()

    text = re.sub(
        r"^```(?:systemverilog|verilog)?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        r"\s*```$",
        "",
        text,
    )

    return text.strip()


# ============================================================
# CHECK FOR ACTIVE ASSERTION
# ============================================================

def has_active_assertion(text: str) -> bool:

    return bool(
        re.search(
            r"\bassert\s+property\b",
            text,
            flags=re.IGNORECASE,
        )
    )


# ============================================================
# WRAP ASSERTION IN CHECKER MODULE
# ============================================================

def make_checker(
    config,
    assertion,
):

    return f"""
module {config["checker_module"]} (
{config["ports"]}
);

{assertion}

endmodule
"""


# ============================================================
# CREATE INSTRUMENTED TESTBENCH
# ============================================================

def create_trace_testbench(
    benchmark_name,
    config,
    seed,
    prompt_type,
    stage,
):

    original = (
        config["tb"]
        .read_text()
    )

    monitor = (
        config["trace_monitor"]
    )

    # Replace the LAST endmodule only.
    index = original.rfind(
        "endmodule"
    )

    if index == -1:

        raise RuntimeError(
            f"Could not find endmodule in "
            f"{config['tb']}"
        )

    instrumented = (
        original[:index]
        + "\n"
        + monitor
        + "\nendmodule\n"
    )

    output_dir = (
        GENERATED_ROOT
        / benchmark_name
        / prompt_type
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    path = (
        output_dir
        / f"tb_seed_{seed}_{stage}.sv"
    )

    path.write_text(
        instrumented
    )

    return path


# ============================================================
# OLLAMA CALL
# ============================================================

def call_model(
    messages,
    temperature,
    seed,
):

    response = ollama.chat(

        model=MODEL,

        messages=messages,

        options={
            "temperature": temperature,
            "seed": seed,
        },
    )

    try:

        text = (
            response.message.content
        )

    except AttributeError:

        text = (
            response["message"]["content"]
        )

    return clean_output(
        text
    )


# ============================================================
# INITIAL GENERATION
# ============================================================

def generate_assertion(
    config,
    seed,
    prompt_type,
):

    dut_source = (
        config["correct_dut"]
        .read_text()
    )

    signals = ", ".join(
        config["signals"]
    )

    requirement = (
        config["requirements"][
            prompt_type
        ]
    )

    prompt = f"""
You are a hardware security verification engineer.

DESIGN UNDER TEST:

{dut_source}

SECURITY REQUIREMENT:

{requirement}

AVAILABLE SIGNALS:

{signals}

Generate one SystemVerilog concurrent assertion that checks
the security requirement.

Rules:
- Use only signals from the available signal list.
- Check on the positive edge of clk.
- Account for clock-cycle timing.
- Return ONLY SystemVerilog assertion code.
- The result must contain an active 'assert property'.
- Do not return a module.
- Do not explain the answer.
- Do not use Markdown.
"""

    messages = [

        {
            "role": "system",
            "content": (
                "Generate syntactically valid "
                "SystemVerilog security assertions."
            ),
        },

        {
            "role": "user",
            "content": prompt,
        },
    ]

    return call_model(
        messages,
        temperature=0.4,
        seed=seed,
    )


# ============================================================
# COMPILE CHECKER
# ============================================================

def compile_assertion(
    benchmark_name,
    config,
    assertion,
    seed,
    prompt_type,
    stage,
):

    output_dir = (
        GENERATED_ROOT
        / benchmark_name
        / prompt_type
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    checker_path = (
        output_dir
        / f"checker_seed_{seed}_{stage}.sv"
    )

    checker_path.write_text(
        make_checker(
            config,
            assertion,
        )
    )

    command = [
        "verilator",
        "--lint-only",
        "--timing",
        "--assert",
        "-Wno-fatal",
        "--top-module",
        config["checker_module"],
        str(checker_path),
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
    )

    return {

        "success":
            result.returncode == 0,

        "output":
            result.stdout
            + result.stderr,

        "checker_path":
            checker_path,
    }


# ============================================================
# COMPILER REPAIR
# ============================================================

def compiler_repair(
    config,
    assertion,
    compiler_error,
    seed,
    prompt_type,
    repair_seed_offset=0,
):

    requirement = (
        config["requirements"][
            prompt_type
        ]
    )

    signals = ", ".join(
        config["signals"]
    )

    prompt = f"""
You are repairing a SystemVerilog security assertion.

SECURITY REQUIREMENT:

{requirement}

AVAILABLE SIGNALS:

{signals}

CURRENT ASSERTION:

{assertion}

VERILATOR COMPILER DIAGNOSTIC:

{compiler_error}

The assertion does not compile.

Perform the MINIMUM possible edit required to fix the
compiler error.

Rules:
- Preserve the intended security meaning.
- Preserve valid logical and temporal expressions.
- Do not rewrite working expressions unnecessarily.
- Use only the available signals.
- Return ONLY SystemVerilog assertion code.
- The result must contain an active 'assert property'.
- Do not return a module.
- No explanation.
- No Markdown.
"""

    messages = [

        {
            "role": "system",
            "content": (
                "Repair SystemVerilog assertions using "
                "compiler diagnostics while preserving "
                "their intended semantics."
            ),
        },

        {
            "role": "user",
            "content": prompt,
        },
    ]

    return call_model(
        messages,
        temperature=0.2,
        seed=seed + repair_seed_offset,
    )


# ============================================================
# RUN SIMULATION WITH ACTUAL TRACE
# ============================================================

def run_simulation(
    benchmark_name,
    config,
    checker_path,
    seed,
    prompt_type,
    dut_type,
    stage,
):

    if dut_type == "correct":

        dut_path = (
            config["correct_dut"]
        )

    else:

        dut_path = (
            config["buggy_dut"]
        )

    trace_tb = (
        create_trace_testbench(
            benchmark_name,
            config,
            seed,
            prompt_type,
            f"{stage}_{dut_type}",
        )
    )

    build_dir = (
        ROOT
        / (
            f"obj_final_"
            f"{benchmark_name}_"
            f"{prompt_type}_"
            f"{seed}_"
            f"{stage}_"
            f"{dut_type}"
        )
    )

    if build_dir.exists():

        shutil.rmtree(
            build_dir
        )

    command = [
        "verilator",
        "--binary",
        "--timing",
        "--assert",
        "-Wno-fatal",
        "--top-module",
        "tb",
        "--Mdir",
        str(build_dir),
        str(dut_path),
        str(checker_path),
        str(trace_tb),
    ]

    build = subprocess.run(
        command,
        capture_output=True,
        text=True,
    )

    build_output = (
        build.stdout
        + build.stderr
    )

    if build.returncode != 0:

        return {

            "build_success":
                False,

            "simulation_pass":
                False,

            "assertion_failed":
                False,

            "output":
                build_output,
        }

    executable = (
        build_dir
        / "Vtb"
    )

    try:

        run = subprocess.run(
            [str(executable)],
            capture_output=True,
            text=True,
            timeout=30,
        )

    except subprocess.TimeoutExpired:

        return {

            "build_success":
                True,

            "simulation_pass":
                False,

            "assertion_failed":
                False,

            "output":
                "SIMULATION TIMEOUT",
        }

    output = (
        run.stdout
        + run.stderr
    )

    assertion_failed = (
        "Assertion failed"
        in output
    )

    return {

        "build_success":
            True,

        "simulation_pass":
            run.returncode == 0,

        "assertion_failed":
            assertion_failed,

        "output":
            output,
    }


# ============================================================
# SEMANTIC TEST
# ============================================================

def semantic_test(
    benchmark_name,
    config,
    assertion,
    checker_path,
    seed,
    prompt_type,
    stage,
):

    correct = run_simulation(
        benchmark_name,
        config,
        checker_path,
        seed,
        prompt_type,
        "correct",
        stage,
    )

    buggy = run_simulation(
        benchmark_name,
        config,
        checker_path,
        seed,
        prompt_type,
        "buggy",
        stage,
    )

    format_valid = (
        has_active_assertion(
            assertion
        )
    )

    correct_pass = (

        correct["build_success"]

        and

        correct["simulation_pass"]

        and

        not correct[
            "assertion_failed"
        ]
    )

    buggy_detected = (

        buggy["build_success"]

        and

        buggy[
            "assertion_failed"
        ]
    )

    behaviorally_correct = (

        format_valid

        and

        correct_pass

        and

        buggy_detected
    )

    return {

        "format_valid":
            format_valid,

        "correct_dut_pass":
            correct_pass,

        "buggy_dut_detected":
            buggy_detected,

        "behaviorally_correct":
            behaviorally_correct,

        # These are now REAL simulator outputs.
        "correct_output":
            correct["output"],

        "buggy_output":
            buggy["output"],
    }


# ============================================================
# EMPTY SEMANTIC RESULT
# ============================================================

def empty_semantic_result():

    return {

        "format_valid":
            False,

        "correct_dut_pass":
            False,

        "buggy_dut_detected":
            False,

        "behaviorally_correct":
            False,

        "correct_output":
            "",

        "buggy_output":
            "",
    }


# ============================================================
# FULL EVALUATION
# ============================================================

def evaluate_assertion(
    benchmark_name,
    config,
    assertion,
    seed,
    prompt_type,
    stage,
):

    compilation = (
        compile_assertion(
            benchmark_name,
            config,
            assertion,
            seed,
            prompt_type,
            stage,
        )
    )

    if not compilation[
        "success"
    ]:

        return {

            "compile_success":
                False,

            "compiler_output":
                compilation[
                    "output"
                ],

            "semantic":
                empty_semantic_result(),
        }

    semantic = (
        semantic_test(
            benchmark_name,
            config,
            assertion,
            compilation[
                "checker_path"
            ],
            seed,
            prompt_type,
            stage,
        )
    )

    return {

        "compile_success":
            True,

        "compiler_output":
            compilation[
                "output"
            ],

        "semantic":
            semantic,
    }


# ============================================================
# QUALITY SCORE
#
# Used for best-so-far rollback.
# ============================================================

def quality_score(
    evaluation,
):

    # Non-compiling candidate is always worst.
    if not evaluation[
        "compile_success"
    ]:

        return -1

    semantic = (
        evaluation["semantic"]
    )

    # A completely correct assertion dominates everything.
    if semantic[
        "behaviorally_correct"
    ]:

        return 100

    score = 0

    if semantic[
        "format_valid"
    ]:
        score += 1

    if semantic[
        "correct_dut_pass"
    ]:
        score += 1

    if semantic[
        "buggy_dut_detected"
    ]:
        score += 1

    return score


# ============================================================
# BUILD SEMANTIC FEEDBACK
# ============================================================

def build_feedback_text(
    semantic,
):

    lines = []

    if not semantic[
        "format_valid"
    ]:

        lines.append(
            "The generated code does not contain an active "
            "'assert property' statement."
        )

    if not semantic[
        "correct_dut_pass"
    ]:

        lines.append(
            "FALSE POSITIVE: the assertion triggered or failed "
            "on the known-correct implementation."
        )

    if not semantic[
        "buggy_dut_detected"
    ]:

        lines.append(
            "FALSE NEGATIVE: the assertion did not trigger on "
            "the known-buggy implementation even though that "
            "implementation violates the requirement."
        )

    return "\n".join(
        "- " + x
        for x in lines
    )


# ============================================================
# KEEP TRACE OUTPUT REASONABLY SHORT
# ============================================================

def truncate_output(
    text,
    max_chars=6000,
):

    if len(text) <= max_chars:

        return text

    return (
        text[:max_chars]
        + "\n... OUTPUT TRUNCATED ..."
    )


# ============================================================
# ACTUAL SIMULATION-TRACE GUIDED REPAIR
# ============================================================

def semantic_repair(
    config,
    assertion,
    semantic,
    seed,
    prompt_type,
    round_number,
    previous_attempt_rejected,
):

    requirement = (
        config["requirements"][
            prompt_type
        ]
    )

    signals = ", ".join(
        config["signals"]
    )

    correct_dut = (
        config["correct_dut"]
        .read_text()
    )

    buggy_dut = (
        config["buggy_dut"]
        .read_text()
    )

    tb_source = (
        config["tb"]
        .read_text()
    )

    feedback = (
        build_feedback_text(
            semantic
        )
    )

    correct_output = (
        truncate_output(
            semantic[
                "correct_output"
            ]
        )
    )

    buggy_output = (
        truncate_output(
            semantic[
                "buggy_output"
            ]
        )
    )

    retry_note = ""

    if previous_attempt_rejected:

        retry_note = """
A previous semantic repair attempt was rejected because it did
not improve verification behavior. Try a different correction
rather than repeating the same change.
"""

    prompt = f"""
You are repairing a behaviorally incorrect SystemVerilog
security assertion using actual simulator feedback.

REPAIR ROUND:

{round_number}

SECURITY REQUIREMENT:

{requirement}

AVAILABLE SIGNALS:

{signals}

CURRENT ASSERTION:

{assertion}

VERIFICATION CLASSIFICATION:

{feedback}

{retry_note}


============================================================
ACTUAL CORRECT-DUT SIMULATION OUTPUT
============================================================

{correct_output}


============================================================
ACTUAL BUGGY-DUT SIMULATION OUTPUT
============================================================

{buggy_output}


============================================================
KNOWN-CORRECT DUT SOURCE
============================================================

{correct_dut}


============================================================
KNOWN-BUGGY DUT SOURCE
============================================================

{buggy_dut}


============================================================
TESTBENCH SOURCE
============================================================

{tb_source}


Repair the assertion so that it represents the security
requirement more accurately.

Important rules:

- Use the ACTUAL simulation traces above to understand the
  sequence of signal values.

- The correct implementation must not trigger a violation.

- The buggy implementation must trigger a violation when it
  exhibits the security bug.

- Carefully reason about the values sampled on consecutive
  clock cycles.

- Carefully reason about current versus previous sampled values.

- Carefully reason about implication direction.

- A -> B is not equivalent to B -> A.

- Do not compare a signal to itself.

- Do not disable the assertion during the cycle in which the
  security violation becomes observable.

- Use only the available signals.

- Return ONLY SystemVerilog assertion code.

- The result must contain an active 'assert property'.

- Do not return a module.

- Do not explain the answer.

- Do not use Markdown.
"""

    messages = [

        {
            "role": "system",

            "content": (
                "You are an expert in SystemVerilog Assertions "
                "and hardware security verification. Repair "
                "assertions using concrete simulator traces."
            ),
        },

        {
            "role": "user",
            "content": prompt,
        },
    ]

    # Different seed per repair round so a rejected attempt
    # is not deterministically repeated.
    repair_seed = (
        seed
        + 1000 * round_number
    )

    return call_model(
        messages,
        temperature=0.2,
        seed=repair_seed,
    )


# ============================================================
# COMPILER RESCUE FOR A SEMANTIC CANDIDATE
# ============================================================

def rescue_candidate_if_needed(
    benchmark_name,
    config,
    candidate,
    candidate_eval,
    seed,
    prompt_type,
    round_number,
):

    rescue_used = False

    if candidate_eval[
        "compile_success"
    ]:

        return (
            candidate,
            candidate_eval,
            rescue_used,
        )

    rescue_used = True

    print(
        "\nCandidate broke compilation."
    )

    print(
        "Running compiler rescue..."
    )

    rescued = (
        compiler_repair(
            config,
            candidate,
            candidate_eval[
                "compiler_output"
            ],
            seed,
            prompt_type,
            repair_seed_offset=(
                5000
                + round_number
            ),
        )
    )

    print(
        "\nCompiler-rescued candidate:"
    )

    print(
        rescued
    )

    rescued_eval = (
        evaluate_assertion(
            benchmark_name,
            config,
            rescued,
            seed,
            prompt_type,
            f"round_{round_number}_compiler_rescue",
        )
    )

    return (
        rescued,
        rescued_eval,
        rescue_used,
    )


# ============================================================
# RUN ONE SAMPLE
# ============================================================

def run_sample(
    benchmark_name,
    config,
    seed,
    prompt_type,
):

    # ========================================================
    # INITIAL GENERATION
    # ========================================================

    initial_assertion = (
        generate_assertion(
            config,
            seed,
            prompt_type,
        )
    )

    print(
        "\n=== INITIAL ASSERTION ==="
    )

    print(
        initial_assertion
    )

    initial_eval = (
        evaluate_assertion(
            benchmark_name,
            config,
            initial_assertion,
            seed,
            prompt_type,
            "initial",
        )
    )

    print(
        "\nInitial compile:",
        initial_eval[
            "compile_success"
        ],
    )

    print(
        "Initial behavior:",
        initial_eval[
            "semantic"
        ][
            "behaviorally_correct"
        ],
    )


    # ========================================================
    # BEST-SO-FAR STATE
    # ========================================================

    best_assertion = (
        initial_assertion
    )

    best_eval = (
        initial_eval
    )


    # ========================================================
    # INITIAL COMPILER FEEDBACK
    # ========================================================

    compiler_feedback_attempted = (
        False
    )

    if not best_eval[
        "compile_success"
    ]:

        compiler_feedback_attempted = (
            True
        )

        print(
            "\n>>> INITIAL COMPILER FEEDBACK"
        )

        repaired = (
            compiler_repair(
                config,
                best_assertion,
                best_eval[
                    "compiler_output"
                ],
                seed,
                prompt_type,
            )
        )

        repaired_eval = (
            evaluate_assertion(
                benchmark_name,
                config,
                repaired,
                seed,
                prompt_type,
                "initial_compiler_repair",
            )
        )

        # Since initial is non-compiling, any successful compile
        # is an improvement.
        if (
            quality_score(
                repaired_eval
            )
            >
            quality_score(
                best_eval
            )
        ):

            best_assertion = (
                repaired
            )

            best_eval = (
                repaired_eval
            )

            print(
                "Compiler repair ACCEPTED."
            )

        else:

            print(
                "Compiler repair REJECTED."
            )


    # Save state after compiler stage.
    assertion_after_compiler = (
        best_assertion
    )

    eval_after_compiler = (
        best_eval
    )


    # ========================================================
    # SEMANTIC REPAIR ROUNDS
    # ========================================================

    semantic_rounds_attempted = 0
    semantic_candidates_accepted = 0
    compiler_rescues = 0

    previous_attempt_rejected = False

    round1_behavior = (
        best_eval[
            "semantic"
        ][
            "behaviorally_correct"
        ]
    )

    round2_behavior = (
        round1_behavior
    )


    for round_number in range(
        1,
        MAX_SEMANTIC_ROUNDS + 1,
    ):

        # Cannot perform semantic repair if best version
        # still does not compile.
        if not best_eval[
            "compile_success"
        ]:

            break

        # Already solved.
        if best_eval[
            "semantic"
        ][
            "behaviorally_correct"
        ]:

            break

        semantic_rounds_attempted += 1

        print(
            f"\n>>> ACTUAL-TRACE SEMANTIC REPAIR "
            f"ROUND {round_number}"
        )

        print(
            build_feedback_text(
                best_eval[
                    "semantic"
                ]
            )
        )

        candidate = (
            semantic_repair(
                config,
                best_assertion,
                best_eval[
                    "semantic"
                ],
                seed,
                prompt_type,
                round_number,
                previous_attempt_rejected,
            )
        )

        print(
            "\nCandidate assertion:"
        )

        print(
            candidate
        )

        candidate_eval = (
            evaluate_assertion(
                benchmark_name,
                config,
                candidate,
                seed,
                prompt_type,
                f"semantic_round_{round_number}",
            )
        )


        # ====================================================
        # COMPILER RESCUE
        # ====================================================

        (
            candidate,
            candidate_eval,
            rescue_used,

        ) = rescue_candidate_if_needed(
            benchmark_name,
            config,
            candidate,
            candidate_eval,
            seed,
            prompt_type,
            round_number,
        )

        if rescue_used:

            compiler_rescues += 1


        # ====================================================
        # BEST-SO-FAR / ROLLBACK
        # ====================================================

        old_score = (
            quality_score(
                best_eval
            )
        )

        new_score = (
            quality_score(
                candidate_eval
            )
        )

        print(
            "\nBest score before:",
            old_score,
        )

        print(
            "Candidate score:",
            new_score,
        )


        if new_score > old_score:

            print(
                "Candidate ACCEPTED."
            )

            best_assertion = (
                candidate
            )

            best_eval = (
                candidate_eval
            )

            semantic_candidates_accepted += 1

            previous_attempt_rejected = (
                False
            )

        else:

            print(
                "Candidate REJECTED -> "
                "ROLLBACK to best previous assertion."
            )

            previous_attempt_rejected = (
                True
            )


        if round_number == 1:

            round1_behavior = (
                best_eval[
                    "semantic"
                ][
                    "behaviorally_correct"
                ]
            )

        elif round_number == 2:

            round2_behavior = (
                best_eval[
                    "semantic"
                ][
                    "behaviorally_correct"
                ]
            )


    # If only one/no rounds occurred, propagate final state.
    if semantic_rounds_attempted == 0:

        round1_behavior = (
            best_eval[
                "semantic"
            ][
                "behaviorally_correct"
            ]
        )

        round2_behavior = (
            round1_behavior
        )

    elif semantic_rounds_attempted == 1:

        round2_behavior = (
            round1_behavior
        )


    # ========================================================
    # FINAL
    # ========================================================

    final_assertion = (
        best_assertion
    )

    final_eval = (
        best_eval
    )

    print(
        "\n=== FINAL BEST ASSERTION ==="
    )

    print(
        final_assertion
    )

    print(
        "\nFinal compile:",
        final_eval[
            "compile_success"
        ],
    )

    print(
        "Final correct DUT:",
        final_eval[
            "semantic"
        ][
            "correct_dut_pass"
        ],
    )

    print(
        "Final buggy detection:",
        final_eval[
            "semantic"
        ][
            "buggy_dut_detected"
        ],
    )

    print(
        "Final behavior:",
        final_eval[
            "semantic"
        ][
            "behaviorally_correct"
        ],
    )


    # ========================================================
    # RESULT ROW
    # ========================================================

    return {

        "benchmark":
            benchmark_name,

        "prompt_type":
            prompt_type,

        "seed":
            seed,


        # ----------------------------------------------------
        # INITIAL
        # ----------------------------------------------------

        "initial_assertion":
            initial_assertion,

        "compile_initial":
            initial_eval[
                "compile_success"
            ],

        "correct_dut_initial":
            initial_eval[
                "semantic"
            ][
                "correct_dut_pass"
            ],

        "buggy_detected_initial":
            initial_eval[
                "semantic"
            ][
                "buggy_dut_detected"
            ],

        "behavior_initial":
            initial_eval[
                "semantic"
            ][
                "behaviorally_correct"
            ],


        # ----------------------------------------------------
        # AFTER INITIAL COMPILER FEEDBACK
        # ----------------------------------------------------

        "compiler_feedback_attempted":
            compiler_feedback_attempted,

        "assertion_after_compiler":
            assertion_after_compiler,

        "compile_after_compiler":
            eval_after_compiler[
                "compile_success"
            ],

        "behavior_after_compiler":
            eval_after_compiler[
                "semantic"
            ][
                "behaviorally_correct"
            ],


        # ----------------------------------------------------
        # SEMANTIC ROUNDS
        # ----------------------------------------------------

        "behavior_after_round1":
            round1_behavior,

        "behavior_after_round2":
            round2_behavior,

        "semantic_rounds_attempted":
            semantic_rounds_attempted,

        "semantic_candidates_accepted":
            semantic_candidates_accepted,

        "compiler_rescues":
            compiler_rescues,


        # ----------------------------------------------------
        # FINAL
        # ----------------------------------------------------

        "final_assertion":
            final_assertion,

        "compile_final":
            final_eval[
                "compile_success"
            ],

        "correct_dut_final":
            final_eval[
                "semantic"
            ][
                "correct_dut_pass"
            ],

        "buggy_detected_final":
            final_eval[
                "semantic"
            ][
                "buggy_dut_detected"
            ],

        "behavior_final":
            final_eval[
                "semantic"
            ][
                "behaviorally_correct"
            ],
    }


# ============================================================
# RUN ONE BENCHMARK
# ============================================================

def run_benchmark(
    benchmark_name,
    config,
):

    print("\n")
    print("=" * 90)
    print(
        f"RUNNING {benchmark_name.upper()}"
    )
    print("=" * 90)

    rows = []

    for prompt_type in PROMPT_TYPES:

        print("\n")
        print("#" * 90)

        print(
            f"{benchmark_name.upper()} "
            f"- {prompt_type.upper()}"
        )

        print("#" * 90)


        for seed in range(
            1,
            NUM_SEEDS + 1,
        ):

            print("\n")
            print("-" * 80)

            print(
                f"{benchmark_name.upper()} "
                f"| {prompt_type.upper()} "
                f"| SEED {seed}"
            )

            print("-" * 80)

            row = (
                run_sample(
                    benchmark_name,
                    config,
                    seed,
                    prompt_type,
                )
            )

            rows.append(
                row
            )


    df = pd.DataFrame(
        rows
    )

    output_path = (
        RESULTS_ROOT
        / (
            f"{benchmark_name}_"
            f"final_verification_guided_results.csv"
        )
    )

    df.to_csv(
        output_path,
        index=False,
    )


    # ========================================================
    # SUMMARY
    # ========================================================

    print("\n\n")
    print("=" * 90)

    print(
        f"{benchmark_name.upper()} SUMMARY"
    )

    print("=" * 90)


    for prompt_type in PROMPT_TYPES:

        subset = df[
            df["prompt_type"]
            == prompt_type
        ]

        print("\n")
        print("-" * 70)
        print(
            prompt_type.upper()
        )
        print("-" * 70)


        print(
            "Initial compile rate:",
            subset[
                "compile_initial"
            ].mean(),
        )

        print(
            "After compiler feedback compile rate:",
            subset[
                "compile_after_compiler"
            ].mean(),
        )

        print(
            "Final compile rate:",
            subset[
                "compile_final"
            ].mean(),
        )


        print()


        print(
            "Initial behavioral correctness:",
            subset[
                "behavior_initial"
            ].mean(),
        )

        print(
            "After compiler feedback:",
            subset[
                "behavior_after_compiler"
            ].mean(),
        )

        print(
            "After semantic round 1:",
            subset[
                "behavior_after_round1"
            ].mean(),
        )

        print(
            "After semantic round 2:",
            subset[
                "behavior_after_round2"
            ].mean(),
        )

        print(
            "Final behavioral correctness:",
            subset[
                "behavior_final"
            ].mean(),
        )


        failures = subset[
            subset[
                "behavior_after_compiler"
            ]
            == False
        ]

        if len(
            failures
        ) > 0:

            print(
                "\nFinal trace-guided repair success "
                "among behavioral failures:",
                failures[
                    "behavior_final"
                ].mean(),
            )


        print(
            "Semantic rounds attempted:",
            subset[
                "semantic_rounds_attempted"
            ].sum(),
        )

        print(
            "Semantic candidates accepted:",
            subset[
                "semantic_candidates_accepted"
            ].sum(),
        )

        print(
            "Compiler rescues:",
            subset[
                "compiler_rescues"
            ].sum(),
        )


    print(
        "\nSaved:",
        output_path,
    )

    return df


# ============================================================
# MAIN
# ============================================================

def main():

    all_results = []


    for (
        benchmark_name,
        config
    ) in BENCHMARKS.items():

        df = (
            run_benchmark(
                benchmark_name,
                config,
            )
        )

        all_results.append(
            df
        )


    combined = pd.concat(
        all_results,
        ignore_index=True,
    )

    combined_path = (
        RESULTS_ROOT
        / "combined_final_verification_guided_results.csv"
    )

    combined.to_csv(
        combined_path,
        index=False,
    )


    # ========================================================
    # FINAL SUMMARY
    # ========================================================

    print("\n\n")
    print("=" * 90)
    print(
        "FINAL COMBINED SUMMARY"
    )
    print("=" * 90)


    summary = (

        combined

        .groupby(
            [
                "benchmark",
                "prompt_type",
            ]
        )

        .agg(

            samples=(
                "seed",
                "count",
            ),

            compile_initial=(
                "compile_initial",
                "mean",
            ),

            compile_after_compiler=(
                "compile_after_compiler",
                "mean",
            ),

            compile_final=(
                "compile_final",
                "mean",
            ),

            behavior_initial=(
                "behavior_initial",
                "mean",
            ),

            behavior_after_compiler=(
                "behavior_after_compiler",
                "mean",
            ),

            behavior_round1=(
                "behavior_after_round1",
                "mean",
            ),

            behavior_round2=(
                "behavior_after_round2",
                "mean",
            ),

            behavior_final=(
                "behavior_final",
                "mean",
            ),
        )
    )

    print(
        "\n",
        summary,
    )


    # ========================================================
    # OVERALL BY PROMPT
    # ========================================================

    print("\n")
    print("=" * 90)
    print(
        "OVERALL BY PROMPT TYPE"
    )
    print("=" * 90)


    prompt_summary = (

        combined

        .groupby(
            "prompt_type"
        )

        .agg(

            samples=(
                "seed",
                "count",
            ),

            compile_initial=(
                "compile_initial",
                "mean",
            ),

            compile_after_compiler=(
                "compile_after_compiler",
                "mean",
            ),

            compile_final=(
                "compile_final",
                "mean",
            ),

            behavior_initial=(
                "behavior_initial",
                "mean",
            ),

            behavior_after_compiler=(
                "behavior_after_compiler",
                "mean",
            ),

            behavior_round1=(
                "behavior_after_round1",
                "mean",
            ),

            behavior_round2=(
                "behavior_after_round2",
                "mean",
            ),

            behavior_final=(
                "behavior_final",
                "mean",
            ),
        )
    )

    print(
        "\n",
        prompt_summary,
    )


    # ========================================================
    # TOTAL OVERALL
    # ========================================================

    print("\n")
    print("=" * 90)
    print(
        "TOTAL OVERALL"
    )
    print("=" * 90)


    print(
        "\nInitial compile rate:",
        combined[
            "compile_initial"
        ].mean(),
    )

    print(
        "After compiler feedback compile rate:",
        combined[
            "compile_after_compiler"
        ].mean(),
    )

    print(
        "Final compile rate:",
        combined[
            "compile_final"
        ].mean(),
    )


    print(
        "\nInitial behavioral correctness:",
        combined[
            "behavior_initial"
        ].mean(),
    )

    print(
        "After compiler feedback:",
        combined[
            "behavior_after_compiler"
        ].mean(),
    )

    print(
        "After semantic round 1:",
        combined[
            "behavior_after_round1"
        ].mean(),
    )

    print(
        "After semantic round 2:",
        combined[
            "behavior_after_round2"
        ].mean(),
    )

    print(
        "Final behavioral correctness:",
        combined[
            "behavior_final"
        ].mean(),
    )


    failures = combined[
        combined[
            "behavior_after_compiler"
        ]
        == False
    ]

    if len(
        failures
    ) > 0:

        print(
            "\nOverall final trace-guided repair "
            "success among behavioral failures:",
            failures[
                "behavior_final"
            ].mean(),
        )


    print(
        "Total semantic rounds attempted:",
        combined[
            "semantic_rounds_attempted"
        ].sum(),
    )

    print(
        "Total semantic candidates accepted:",
        combined[
            "semantic_candidates_accepted"
        ].sum(),
    )

    print(
        "Total compiler rescues:",
        combined[
            "compiler_rescues"
        ].sum(),
    )


    print(
        "\nCombined results saved to:",
        combined_path,
    )


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    main()
