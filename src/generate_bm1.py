from pathlib import Path
import ollama
import re


ROOT = Path(__file__).resolve().parent.parent

DUT_PATH = ROOT / "benchmarks" / "bm1" / "dut_correct.sv"
OUTPUT_DIR = ROOT / "generated"

OUTPUT_DIR.mkdir(exist_ok=True)


def clean_llm_output(text: str) -> str:
    """
    Remove markdown fences if the model ignored our instruction.
    """
    text = text.strip()

    text = re.sub(r"^```(?:systemverilog|verilog)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    return text.strip()


dut_source = DUT_PATH.read_text()


requirement = """
Generate a SystemVerilog concurrent assertion for the following security requirement:

The data register must not change when it is locked.

Use the signal names from the design.
The assertion is checked on the positive edge of clk.
Take clock-cycle timing into account.

Return ONLY one SystemVerilog 'assert property' statement.
Do not return a module.
Do not return explanations.
Do not use Markdown code fences.
"""


prompt = f"""
You are a hardware security verification engineer.

Here is the Design Under Test:

{dut_source}

Security requirement:

{requirement}
"""


print("Sending BM1 prompt to Qwen...\n")

response = ollama.chat(
    model="qwen2.5-coder:7b",
    messages=[
        {
            "role": "system",
            "content": (
                "You generate syntactically valid SystemVerilog Assertions. "
                "Follow the output format exactly."
            ),
        },
        {
            "role": "user",
            "content": prompt,
        },
    ],
    options={
        "temperature": 0.4,
        "seed": 1,
    },
)

try:
    generated = response.message.content
except AttributeError:
    generated = response["message"]["content"]

generated = clean_llm_output(generated)

print("Generated assertion:")
print("--------------------")
print(generated)
print("--------------------")

assertion_path = OUTPUT_DIR / "bm1_assertion.txt"
assertion_path.write_text(generated)

checker_code = f"""
module bm1_checker (
    input logic clk,
    input logic rst,
    input logic lock,
    input logic w_en,
    input logic data_in,
    input logic data
);

{generated}

endmodule
"""

checker_path = OUTPUT_DIR / "bm1_checker.sv"
checker_path.write_text(checker_code)

print(f"\nSaved assertion to: {assertion_path}")
print(f"Saved compilable checker to: {checker_path}")
