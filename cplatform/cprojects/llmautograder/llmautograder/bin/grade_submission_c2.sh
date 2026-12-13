#!/bin/sh

if [ "$#" -ne 1 ] && [ "$#" -ne 3 ]; then
  echo "Usage: $0 <submission_id> [--test-weights <file.json>]"
  exit 1
fi

case "$1" in
  ''|*[!0-9]*) echo "[ERROR] Submission ID must contain only digits."; exit 1 ;;
esac
if [ "$#" -eq 3 ]; then
  if [ "$2" != "--test-weights" ] || [ ! -f "$3" ]; then
    echo "[ERROR] Provide --test-weights followed by an existing JSON file."
    exit 1
  fi
fi

BASEDIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
AUTOGRADER_DIR="$(CDPATH= cd -- "$BASEDIR/.." && pwd)"

if command -v pythonx >/dev/null 2>&1; then
  PYTHON_CMD=pythonx
elif command -v python >/dev/null 2>&1; then
  PYTHON_CMD=python
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_CMD=python3
else
  echo "[ERROR] Python was not found."
  exit 127
fi

"$PYTHON_CMD" "$AUTOGRADER_DIR/src/grade_submission_c2.py" "$@"
