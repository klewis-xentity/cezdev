#!/bin/sh

# -------------------------------------------------------------------------------------------------------
# Name: grade_submission.sh
# Usage: grade_submission.sh <submission_id> [--output-dir directory] [meta] [port] [model]
# Output: Outputs grading results to a JSON file in the data/grade_submission/<submission_id>/ directory.
# Example: grade_submission.sh 2
#          grade_submission.sh 2 11435
#          grade_submission.sh 2 11435 llama3.2:3b
#          grade_submission.sh 2 meta
#          grade_submission.sh 2 meta 11435
#          grade_submission.sh 2 meta 11435 llama3.2:3b
# -------------------------------------------------------------------------------------------------------

if [ -z "${1:-}" ]; then
  echo "Usage: $0 <submission_id> [--output-dir directory] [meta] [port] [model]"
  exit 1
fi

output_dir=""
if [ "${2:-}" = "--output-dir" ]; then
  if [ -z "${3:-}" ]; then
    echo "[ERROR] --output-dir requires a directory."
    exit 1
  fi
  output_dir="$3"
  submission_id="$1"
  shift 3
  set -- "$submission_id" "$@"
fi

submission_id="$1"
meta="${2:-}"
port="${3:-}"
model="${4:-}"
if [ "$#" -gt 4 ]; then
  echo "[ERROR] Too many arguments."
  exit 1
fi
if [ -n "$meta" ] && [ "$meta" != "meta" ]; then
  if [ -n "$model" ]; then
    echo "[ERROR] Too many arguments."
    exit 1
  fi
  model="$port"
  port="$meta"
  meta=""
fi
port="${port:-${OLLAMA_PORT:-11434}}"
model="${model:-llama3.1}"

case "$port" in
  ''|*[!0-9]*) echo "[ERROR] Invalid Ollama port: $port"; exit 1 ;;
esac
if [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
  echo "[ERROR] Invalid Ollama port: $port"
  exit 1
fi

BASEDIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
AUTOGRADER_DIR="$(CDPATH= cd -- "$BASEDIR/.." && pwd)"
SDK_PATH="$AUTOGRADER_DIR/src/c3dclassessdk_py"

if [ -n "${PYTHONPATH:-}" ]; then
  export PYTHONPATH="$SDK_PATH${PYTHONPATH:+:$PYTHONPATH}"
else
  export PYTHONPATH="$SDK_PATH"
fi

if command -v pythonx >/dev/null 2>&1; then
  PYTHON_CMD="pythonx"
elif command -v python >/dev/null 2>&1; then
  PYTHON_CMD="python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_CMD="python3"
else
  echo "[ERROR] Python was not found. Install pythonx, python, or add python3 to PATH."
  exit 127
fi

submissions_path="$AUTOGRADER_DIR/data/assignment_3/submissions/$submission_id"
rubric_path="$AUTOGRADER_DIR/data/rubric_questions.txt"
template_code_path="$AUTOGRADER_DIR/data/assignment_3/template_code"

if [ ! -d "$submissions_path" ]; then
  echo "[ERROR] Submission folder not found: $submissions_path"
  echo "[INFO] Choose an existing folder under $AUTOGRADER_DIR/data/assignment_3/submissions"
  exit 2
fi

if [ ! -f "$rubric_path" ]; then
  echo "[ERROR] Rubric file not found: $rubric_path"
  exit 2
fi

if [ ! -d "$template_code_path" ]; then
  echo "[ERROR] Template code folder not found: $template_code_path"
  exit 2
fi

if [ "$meta" = "meta" ]; then
  echo "Mode: Meta Data Grading"
  grade_mode="grade_submission_meta_data"
else
  echo "Mode: Full Submission Grading"
  grade_mode="grade_submission"
fi
echo
if [ -n "$output_dir" ]; then
  "$PYTHON_CMD" "$AUTOGRADER_DIR/src/grade_submission.py" "$grade_mode" "$submissions_path" "$rubric_path" "$template_code_path" "$model" "$port" "$output_dir"
else
  "$PYTHON_CMD" "$AUTOGRADER_DIR/src/grade_submission.py" "$grade_mode" "$submissions_path" "$rubric_path" "$template_code_path" "$model" "$port"
fi

grade_exit_code=$?

echo
echo "============================================================"
echo "  GRADING COMPLETE"
echo "============================================================"
exit "$grade_exit_code"
