import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class GradeWrapperPortTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.bin = root / "bin"
        self.bin.mkdir()
        for name in (
            "grade_submission.bat",
            "grade_submissions.bat",
            "grade_submission.sh",
            "grade_submissions.sh",
        ):
            shutil.copy(ROOT / "bin" / name, self.bin / name)
        (root / "data" / "assignment_3" / "submissions" / "1").mkdir(parents=True)
        (root / "data" / "assignment_3" / "submissions" / "2").mkdir()
        (root / "data" / "assignment_3" / "template_code").mkdir()
        (root / "data" / "rubric_questions.txt").touch()
        ids = root / "data" / "submission_ids"
        ids.mkdir()
        (ids / "ids.txt").write_bytes(b"1\n2\n")

        fake_bin = root / "fake_bin"
        fake_bin.mkdir()
        (fake_bin / "pythonx.bat").write_text("@echo off\necho PYTHON_ARGS %*\necho OUTPUT_ARG=[%~8]\n")
        fake_python = fake_bin / "pythonx"
        fake_python.write_text('#!/bin/sh\nprintf "PYTHON_ARGS %s\\nOUTPUT_ARG=[%s]\\n" "$*" "${8-}"\n')
        fake_python.chmod(0o755)
        self.env = os.environ.copy()
        self.env.pop("OLLAMA_PORT", None)
        self.env["PATH"] = str(fake_bin) + os.pathsep + self.env["PATH"]

    def check_wrapper(self, command, argument, runner):
        cases = [
            ([], "grade_submission", "11434", "llama3.1"),
            (["11435"], "grade_submission", "11435", "llama3.1"),
            (["meta"], "grade_submission_meta_data", "11434", "llama3.1"),
            (["meta", "11435"], "grade_submission_meta_data", "11435", "llama3.1"),
            (["", "11435"], "grade_submission", "11435", "llama3.1"),
            (["11435", "llama3.2:3b"], "grade_submission", "11435", "llama3.2:3b"),
            (["meta", "11435", "llama3.2:3b"], "grade_submission_meta_data", "11435", "llama3.2:3b"),
            (["", "", "llama3.2:3b"], "grade_submission", "11434", "llama3.2:3b"),
            (["meta", "", "llama3.2:3b"], "grade_submission_meta_data", "11434", "llama3.2:3b"),
        ]
        for args, mode, port, model in cases:
            with self.subTest(command=command, args=args):
                result = subprocess.run(
                    runner + [str(self.bin / command), argument] + args,
                    env=self.env, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stdout.count("PYTHON_ARGS"), 2 if command.startswith("grade_submissions.") else 1)
                self.assertIn(" " + mode + " ", result.stdout)
                self.assertEqual(result.stdout.replace('"', "").count(model + " " + port), 2 if command.startswith("grade_submissions.") else 1)

        env = self.env.copy()
        env["OLLAMA_PORT"] = "11436"
        result = subprocess.run(
            runner + [str(self.bin / command), argument],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("llama3.1 11436", result.stdout.replace('"', ""))

        result = subprocess.run(
            runner + [str(self.bin / command), argument, "11435"],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("llama3.1 11435", result.stdout.replace('"', ""))

        result = subprocess.run(
            runner + [str(self.bin / command), argument, "11435", "llama3.2:3b", "extra"],
            env=self.env, capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Too many arguments", result.stdout)

        for args in (
            ["--output-dir", str(self.bin / "output dir")],
            ["--output-dir", str(self.bin / "output dir"), "meta", "11435", "llama3.2:3b"],
        ):
            result = subprocess.run(
                runner + [str(self.bin / command), argument] + args,
                env=self.env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(
                result.stdout.count("OUTPUT_ARG=[" + str(self.bin / "output dir") + "]"),
                2 if command.startswith("grade_submissions.") else 1,
            )
        result = subprocess.run(
            runner + [str(self.bin / command), argument, "--output-dir"],
            env=self.env, capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--output-dir requires a directory", result.stdout)

    @unittest.skipUnless(os.name == "nt", "Windows batch wrappers")
    def test_batch_wrappers(self):
        for command, argument in (
            ("grade_submission.bat", "1"),
            ("grade_submissions.bat", "ids.txt"),
        ):
            self.check_wrapper(command, argument, ["cmd.exe", "/d", "/c"])

    def test_shell_wrappers(self):
        shell = shutil.which("sh")
        if os.name == "nt":
            git_shell = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "sh.exe"
            shell = str(git_shell) if git_shell.exists() else None
        if not shell:
            self.skipTest("A POSIX shell is unavailable")
        for command, argument in (
            ("grade_submission.sh", "1"),
            ("grade_submissions.sh", "ids.txt"),
        ):
            self.check_wrapper(command, argument, [shell])


if __name__ == "__main__":
    unittest.main()
