"""
runner.py — runs inside the Docker sandbox container.

Protocol:
  Preferred: argv[1] = path to base64-encoded Python code
             argv[2] = path to base64-encoded stdin input
  Fallback:  read two newline-separated base64 strings from stdin

Output (via stdout, JSON):
  { "stdout": "...", "stderr": "...", "exit_code": 0 }
"""

import base64
import json
import subprocess
import tempfile
import os
import sys


def read_payload():
    if len(sys.argv) >= 3:
        with open(sys.argv[1], "r", encoding="ascii") as f:
            code_b64 = f.read().strip()
        with open(sys.argv[2], "r", encoding="ascii") as f:
            input_b64 = f.read().strip()
        return code_b64, input_b64

    raw = sys.stdin.read()
    lines = raw.strip().split("\n", 1)
    code_b64 = lines[0].strip() if len(lines) > 0 else ""
    input_b64 = lines[1].strip() if len(lines) > 1 else ""
    return code_b64, input_b64

def main():
    try:
        code_b64, input_b64 = read_payload()

        code       = base64.b64decode(code_b64).decode("utf-8")
        user_input = base64.b64decode(input_b64).decode("utf-8") if input_b64 else ""

    except Exception as e:
        print(json.dumps({"stdout": "", "stderr": f"Runner decode error: {e}", "exit_code": 1}))
        return

    # Write the user code to a temp file so tracebacks show line numbers
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", dir="/tmp", delete=False, prefix="user_"
    ) as f:
        f.write(code)
        code_path = f.name

    try:
        result = subprocess.run(
            ["python", "-u", code_path],
            input=user_input,
            capture_output=True,
            text=True,
            timeout=10,        # hard timeout inside container too
        )
        output = {
            "stdout":    result.stdout,
            "stderr":    result.stderr,
            "exit_code": result.returncode,
        }
    except subprocess.TimeoutExpired:
        output = {
            "stdout":    "",
            "stderr":    "TimeoutError: execution exceeded 10 seconds.",
            "exit_code": 124,
        }
    except Exception as e:
        output = {
            "stdout":    "",
            "stderr":    f"Runner error: {e}",
            "exit_code": 1,
        }
    finally:
        try:
            os.unlink(code_path)
        except Exception:
            pass

    print(json.dumps(output))

if __name__ == "__main__":
    main()
