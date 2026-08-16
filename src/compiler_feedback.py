from pathlib import Path
import subprocess
import ollama
import re


ROOT = Path(__file__).resolve().parent.parent
GENERATED = ROOT / "generated"

MODEL = "qwen2.5-coder:7b"


def clean_llm_output(text: str) -> str:
    text = text.strip()

    text = re.sub(
        r"^```(?:systemverilog|verilog)?\s*",
        "",
        text
    )

    text = re.sub(
        r"\s*```$",
        "",
        text
    )

    return text.strip()


def make_checker(assertion: str) -> str:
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


def compile_assertion(assertion: str):

    checker_path = GENERATED / "feedback_checker.sv"

    checker_path.write_text(
        make_checker(assertion)
    )

    command = [
        "verilator",
        "--lint-only",
        "--timing",
        "--assert",
        "-Wno-fatal",
        str(checker_path),
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )

    output = result.stdout + result.stderr

    success = result.returncode == 0

    return success, output


def repair_assertion(
    assertion: str,
    compiler_error: str
):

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

The following assertion failed to compile:

ORIGINAL ASSERTION:
{assertion}

VERILATOR DIAGNOSTIC:
{compiler_error}

Perform the MINIMUM possible edit required to fix the compiler error.

Important rules:
- Preserve the logical structure of the original assertion.
- Do NOT replace expressions that already compile correctly.
- Do NOT introduce a different security condition.
- Do NOT replace a temporal comparison with a comparison to another signal.
- If an unsupported temporal function is used, replace it with the appropriate valid SystemVerilog temporal function.
- Use only the available signals.
- Return ONLY one corrected 'assert property' statement.
- No explanation.
- No Markdown.
"""

    response = ollama.chat(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content":
                    "You repair SystemVerilog Assertions using compiler diagnostics."
            },
            {
                "role": "user",
                "content": prompt,
            }
        ],
        options={
            "temperature": 0.2,
            "seed": 1,
        },
    )

    try:
        text = response.message.content
    except AttributeError:
        text = response["message"]["content"]

    return clean_llm_output(text)


def main():

    assertion_path = GENERATED / "bm1_assertion.txt"

    assertion = assertion_path.read_text().strip()

    print("\n=== ORIGINAL ASSERTION ===")
    print(assertion)

    success, compiler_output = compile_assertion(assertion)

    if success:

        print("\n✅ Original assertion compiles.")
        print("No compiler repair is required.")

        return

    print("\n❌ Original assertion failed compilation.")

    print("\n=== VERILATOR ERROR ===")
    print(compiler_output)

    repaired = repair_assertion(
        assertion,
        compiler_output
    )

    print("\n=== REPAIRED ASSERTION ===")
    print(repaired)

    repaired_path = GENERATED / "bm1_assertion_repaired.txt"
    repaired_path.write_text(repaired)

    success_after, output_after = compile_assertion(repaired)

    if success_after:

        print("\n✅ Repaired assertion compiles.")

    else:

        print("\n❌ Repaired assertion still fails.")

        print("\n=== SECOND VERILATOR ERROR ===")
        print(output_after)


if __name__ == "__main__":
    main()
