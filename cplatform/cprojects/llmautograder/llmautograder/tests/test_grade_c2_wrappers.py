import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class C2WrapperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name) / "project with spaces"
        self.bin = root / "bin"
        self.bin.mkdir(parents=True)
        for name in (
            "grade_submission_c2.bat", "grade_submissions_c2.bat",
            "grade_submission_c2.sh", "grade_submissions_c2.sh",
        ):
            shutil.copy(ROOT / "bin" / name, self.bin / name)
        ids = root / "data" / "submission_ids"
        ids.mkdir(parents=True)
        (ids / "ids.txt").write_bytes(b"# comment\r\n1\r\n\r\n2")
        (ids / "invalid.txt").write_bytes(b"1\n3 & echo BAD\n")
        (ids / "empty.txt").write_bytes(b"# comment\n\n")
        self.weights = root / "weights file.json"
        self.weights.write_text("{}", encoding="utf-8")
        fake_bin = root / "fake bin"
        fake_bin.mkdir()
        (fake_bin / "pythonx.bat").write_text(
            '@echo off\necho C2_ARGS %*\n'
            'if "%~2"=="%C2_FAIL_ID%" exit /b 7\nexit /b 0\n',
            encoding="utf-8",
        )
        fake_python = fake_bin / "pythonx"
        fake_python.write_text(
            '#!/bin/sh\nprintf "C2_ARGS"; printf " [%s]" "$@"; printf "\\n"\n'
            'if [ "${C2_FAIL_ID:-}" = "${2:-}" ]; then exit 7; fi\n',
            encoding="utf-8",
        )
        fake_python.chmod(0o755)
        self.env = os.environ.copy()
        self.env.pop("C2_FAIL_ID", None)
        self.env["PATH"] = str(fake_bin) + os.pathsep + self.env["PATH"]

    def run_wrapper(self, runner, name, args, env=None):
        command = [str(self.bin / name)] + args
        if name.endswith(".bat"):
            command = ['"' + subprocess.list2cmdline(command) + '"']
        return subprocess.run(
            runner + command,
            env=env or self.env, capture_output=True, text=True,
        )

    def check_wrappers(self, runner, extension):
        single = "grade_submission_c2." + extension
        batch = "grade_submissions_c2." + extension
        for args in (["1"], ["1", "--test-weights", str(self.weights)]):
            with self.subTest(single=args):
                result = self.run_wrapper(runner, single, args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("grade_submission_c2.py", result.stdout)
                self.assertIn("C2_ARGS", result.stdout)
                if len(args) == 3:
                    self.assertIn("--test-weights", result.stdout)
                    self.assertIn(str(self.weights), result.stdout)

        result = self.run_wrapper(runner, batch, ["ids.txt", "--test-weights", str(self.weights)])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count("C2_ARGS"), 2)
        self.assertEqual(result.stdout.count(str(self.weights)), 2)
        self.assertIn("2 processed, 2 succeeded, 0 failed", result.stdout)

        env = self.env.copy()
        env["C2_FAIL_ID"] = "2"
        result = self.run_wrapper(runner, single, ["2"], env)
        self.assertEqual(result.returncode, 7)
        result = self.run_wrapper(runner, batch, ["ids.txt"], env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("2 processed, 1 succeeded, 1 failed", result.stdout)

        for name, args in (
            (single, []),
            (single, ["1", "--test-weights"]),
            (single, ["1", "--wrong", str(self.weights)]),
            (single, ["1", "--test-weights", str(self.weights), "extra"]),
            (batch, ["missing.txt"]),
            (batch, ["empty.txt"]),
            (batch, ["invalid.txt"]),
        ):
            with self.subTest(invalid=(name, args)):
                result = self.run_wrapper(runner, name, args)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                if args == ["invalid.txt"]:
                    self.assertEqual(result.stdout.count("C2_ARGS"), 1)

    @unittest.skipUnless(os.name == "nt", "Windows batch wrappers")
    def test_batch_wrappers(self):
        self.check_wrappers(["cmd.exe", "/d", "/c"], "bat")

    def test_shell_wrappers(self):
        shell = shutil.which("sh")
        if os.name == "nt":
            git_shell = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "sh.exe"
            shell = str(git_shell) if git_shell.exists() else None
        if not shell:
            self.skipTest("A POSIX shell is unavailable")
        self.check_wrappers([shell], "sh")


if __name__ == "__main__":
    unittest.main()
