#!/bin/bash
set -euo pipefail

BUILD_DIR="/build"
SRC_FILE="$BUILD_DIR/source.java"
STDIN_FILE="$BUILD_DIR/stdin.txt"
COMPILE_ERR="$BUILD_DIR/compile_err.txt"

# Decode user code from env var -> source file
echo "${USER_CODE_B64:-}" | base64 -d > "$SRC_FILE"

# Decode stdin (may be empty) -> stdin file
if [ -n "${USER_STDIN_B64:-}" ]; then
    echo "${USER_STDIN_B64}" | base64 -d > "$STDIN_FILE"
else
    : > "$STDIN_FILE"
fi

# javac requires the file name to match the public class name. Sniff the entry
# class out of the source and rename the file to match, so learners can name
# their class whatever they like instead of being forced to use `Main`.
find_class() {
    grep -m1 -Eo \
        "(^|[[:space:]])public[[:space:]]+(final[[:space:]]+|abstract[[:space:]]+|strictfp[[:space:]]+)*class[[:space:]]+[A-Za-z_\$][A-Za-z0-9_\$]*" \
        "$SRC_FILE" 2>/dev/null | awk '{print $NF}'
}
find_any_class() {
    grep -m1 -Eo \
        "(^|[[:space:]])class[[:space:]]+[A-Za-z_\$][A-Za-z0-9_\$]*" \
        "$SRC_FILE" 2>/dev/null | awk '{print $NF}'
}

CLASS_NAME="$(find_class || true)"
if [ -z "$CLASS_NAME" ]; then
    CLASS_NAME="$(find_any_class || true)"
fi
CLASS_NAME="${CLASS_NAME:-Main}"

mv "$SRC_FILE" "$BUILD_DIR/$CLASS_NAME.java"

# Compile. Compile errors go to a file, then we print them to stderr so the
# API captures them separately from program stdout.
if ! javac -nowarn -d "$BUILD_DIR" "$BUILD_DIR/$CLASS_NAME.java" 2>"$COMPILE_ERR"; then
    cat "$COMPILE_ERR" >&2
    exit 1
fi

# Run the compiled class with stdin redirected from the decoded input file.
# -XX:-UsePerfData stops the JVM writing /tmp/hsperfdata_*; SerialGC keeps its
# footprint down for short single-threaded programs; java.io.tmpdir points at
# the writable tmpfs since the rest of the filesystem is read-only.
exec java \
    -XX:-UsePerfData \
    -XX:+UseSerialGC \
    -Djava.io.tmpdir="$BUILD_DIR" \
    -cp "$BUILD_DIR" \
    "$CLASS_NAME" < "$STDIN_FILE"
