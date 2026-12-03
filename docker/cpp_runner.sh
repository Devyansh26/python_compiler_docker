#!/bin/bash
set -euo pipefail

CODE_FILE="/build/code.cpp"
BIN_FILE="/build/code.out"
STDIN_FILE="/build/stdin.txt"
COMPILE_ERR="/build/compile_err.txt"

# Decode user code from env var -> source file
echo "${USER_CODE_B64:-}" | base64 -d > "$CODE_FILE"

# Decode stdin (may be empty) -> stdin file
if [ -n "${USER_STDIN_B64:-}" ]; then
    echo "${USER_STDIN_B64}" | base64 -d > "$STDIN_FILE"
else
    : > "$STDIN_FILE"
fi

# Compile. Compile errors go to a file, then we print them to stderr so the
# API captures them separately from program stdout.
if ! g++ -std=c++17 -O2 -o "$BIN_FILE" "$CODE_FILE" 2>"$COMPILE_ERR"; then
    cat "$COMPILE_ERR" >&2
    exit 1
fi

# Run the compiled binary with stdin redirected from the decoded input file.
"$BIN_FILE" < "$STDIN_FILE"
