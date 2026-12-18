import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import grade_submission_by_port_model


class C3Tests(unittest.TestCase):
    def test_parse_models_and_reject_colliding_outputs(self):
        self.assertEqual(
            grade_submission_by_port_model.parse_endpoints(["11434:qwen2.5:32b", "11435:team/model:7b"]),
            [
                ("11434", "qwen2.5:32b", "grade_submission_11434_qwen2.5_32b"),
                ("11435", "team/model:7b", "grade_submission_11435_team_model_7b"),
            ],
        )
        for values in (
            ["0:model"], ["65536:model"], ["11434:"], ["11434:model;bad"],
            ["11434:qwen:7b", "11434:qwen_7b"],
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                grade_submission_by_port_model.parse_endpoints(values)

    @unittest.skipUnless(os.name == "nt", "Windows console launch")
    def test_launches_each_model_in_separate_console_and_directory(self):
        for mode, target in (("submission", "1"), ("submissions", "ids.txt")):
            with self.subTest(mode=mode), \
                 patch.object(grade_submission_by_port_model.subprocess, "Popen") as popen, \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(grade_submission_by_port_model.main([
                    mode, target, "11434:qwen2.5:32b", "11435:llama3.1"
                ]), 0)
                self.assertEqual(popen.call_count, 2)
                first, second = popen.call_args_list
                self.assertEqual(first.args[0][4:], [
                    str(ROOT / "bin" / f"grade_{mode}.bat"), target, "--output-dir",
                    str(ROOT / "data" / "grade_submission_11434_qwen2.5_32b"),
                    "11434", "qwen2.5:32b",
                ])
                self.assertEqual(second.args[0][-2:], ["11435", "llama3.1"])
                self.assertEqual(first.kwargs["creationflags"], subprocess.CREATE_NEW_CONSOLE)

    @unittest.skipUnless(os.name == "nt", "Windows console launch")
    def test_real_console_launch_invokes_wrapper_with_quoted_output_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project with spaces"
            (root / "bin").mkdir(parents=True)
            (root / "bin" / "grade_submission.bat").write_text(
                '@echo off\n'
                '> "%C3_TEST_LOG%\\%~4.txt" echo TARGET=%~1\n'
                '>> "%C3_TEST_LOG%\\%~4.txt" echo DIR=%~3\n'
                '>> "%C3_TEST_LOG%\\%~4.txt" echo MODEL=%~5\n'
            )
            processes = []
            real_popen = subprocess.Popen

            def launch(*args, **kwargs):
                process = real_popen(*args, **kwargs)
                processes.append(process)
                return process

            with patch.object(grade_submission_by_port_model, "ROOT", root), \
                 patch.dict(os.environ, {"C3_TEST_LOG": tmp}), \
                 patch.object(grade_submission_by_port_model.subprocess, "Popen", side_effect=launch), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(grade_submission_by_port_model.main([
                    "submission", "1", "11434:qwen2.5:32b", "11435:llama3.1"
                ]), 0)
                for process in processes:
                    self.assertEqual(process.wait(timeout=15), 0)
            for port, model, directory in (
                ("11434", "qwen2.5:32b", "grade_submission_11434_qwen2.5_32b"),
                ("11435", "llama3.1", "grade_submission_11435_llama3.1"),
            ):
                result = (Path(tmp) / f"{port}.txt").read_text()
                self.assertIn("TARGET=1", result)
                self.assertIn(f"DIR={root / 'data' / directory}", result)
                self.assertIn(f"MODEL={model}", result)

    @unittest.skipUnless(os.name == "nt", "Windows batch wrappers")
    def test_batch_wrappers_forward_all_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = "grade_submission_by_port_model.bat"
            shutil.copy(ROOT / "bin" / name, root / name)
            (root / "pythonx.bat").write_text("@echo off\necho ARGS %*\n")
            env = os.environ.copy()
            env["PATH"] = str(root) + os.pathsep + env["PATH"]
            endpoints = [f"{11434 + i}:model:{i}" for i in range(10)]
            result = subprocess.run(
                ["cmd.exe", "/d", "/c", str(root / name), "1", *endpoints],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(" submission 1 " + " ".join(endpoints), result.stdout)


if __name__ == "__main__":
    unittest.main()
