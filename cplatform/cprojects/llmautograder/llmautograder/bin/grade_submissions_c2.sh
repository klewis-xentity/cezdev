#!/bin/sh

if [ "$#" -ne 1 ] && [ "$#" -ne 3 ]; then
  echo "Usage: $0 <submission_ids_filename> [--test-weights <file.json>]"
  exit 1
fi
if [ "$#" -eq 3 ]; then
  if [ "$2" != "--test-weights" ] || [ ! -f "$3" ]; then
    echo "[ERROR] Provide --test-weights followed by an existing JSON file."
    exit 1
  fi
fi

BASEDIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
AUTOGRADER_DIR="$(CDPATH= cd -- "$BASEDIR/.." && pwd)"
idfilepath="$AUTOGRADER_DIR/data/submission_ids/$1"
if [ ! -f "$idfilepath" ]; then
  echo "[ERROR] Submission IDs file not found: $idfilepath"
  exit 2
fi

total=0
passed=0
failed=0
cr="$(printf '\r')"
while IFS= read -r submission_id || [ -n "$submission_id" ]; do
  submission_id="${submission_id%"$cr"}"
  case "$submission_id" in
    ''|\#*) continue ;;
  esac
  total=$((total + 1))
  echo "[$total] C2 grading submission $submission_id"
  if [ "$#" -eq 3 ]; then
    sh "$BASEDIR/grade_submission_c2.sh" "$submission_id" "$2" "$3"
  else
    sh "$BASEDIR/grade_submission_c2.sh" "$submission_id"
  fi
  if [ "$?" -eq 0 ]; then
    passed=$((passed + 1))
  else
    failed=$((failed + 1))
    echo "[FAILED] Submission $submission_id"
  fi
done < "$idfilepath"

echo "C2 summary: $total processed, $passed succeeded, $failed failed"
if [ "$total" -eq 0 ]; then
  echo "[ERROR] No submission IDs found."
  exit 2
fi
if [ "$failed" -ne 0 ]; then
  exit 1
fi
