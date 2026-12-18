"""Launch independent grading processes for multiple Ollama endpoints."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parent.parent
MODEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*(?::[A-Za-z0-9][A-Za-z0-9._-]*)?\Z")


def parse_endpoints(values):
    endpoints = []
    directories = set()
    for value in values:
        port, separator, model = value.partition(":")
        if not separator or not re.fullmatch(r"[1-9][0-9]*", port) or not 1 <= int(port) <= 65535:
            raise ValueError(f"Invalid port:model: {value}")
        if not MODEL_PATTERN.fullmatch(model):
            raise ValueError(f"Invalid Ollama model in: {value}")
        safe_model = re.sub(r"[^A-Za-z0-9._-]", "_", model)
        directory = f"grade_submission_{port}_{safe_model}"
        key = directory.casefold()
        if key in directories:
            raise ValueError(f"Duplicate or conflicting output directory: {directory}")
        directories.add(key)
        endpoints.append((port, model, directory))
    return endpoints


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("submission", "submissions"))
    parser.add_argument("submission", help="Submission ID or IDs filename")
    parser.add_argument("endpoints", nargs="+", metavar="PORT:MODEL")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9._ -]+", args.submission) or args.submission in (".", ".."):
        parser.error("Submission ID or IDs filename contains invalid characters")
    try:
        endpoints = parse_endpoints(args.endpoints)
    except ValueError as error:
        parser.error(str(error))

    script = ROOT / "bin" / f"grade_{args.mode}.bat"
    if not script.is_file():
        parser.error(f"Grading wrapper not found: {script}")
    if os.name != "nt":
        parser.error("Port/model launchers require Windows")

    for port, model, directory in endpoints:
        output_dir = ROOT / "data" / directory
        command = [
            os.environ["COMSPEC"], "/d", "/c", "call", str(script),
            args.submission, "--output-dir", str(output_dir), port, model,
        ]
        try:
            subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE)
        except OSError as error:
            print(f"[ERROR] Could not launch {port}:{model}: {error}", file=sys.stderr)
            print("[ERROR] Previously launched grading windows are still running.", file=sys.stderr)
            return 1
        print(f"Launched {port}:{model}; output: {output_dir}")
    print("Check each grading window for completion or errors.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
