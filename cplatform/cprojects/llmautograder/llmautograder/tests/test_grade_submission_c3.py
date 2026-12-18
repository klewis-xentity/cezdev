import contextlib
import io
import json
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
import grade_submission_c3


def grade(first, second, weight=0.25):
    criteria = {
        "correctness": {
            "numeric_grade": first, "letter_grade": grade_submission_c3.get_letter_grade(first), "weight": weight,
            "weighted_numeric_grade": first * weight,
        },
        "style": {
            "numeric_grade": second, "letter_grade": grade_submission_c3.get_letter_grade(second), "weight": 1 - weight,
            "weighted_numeric_grade": second * (1 - weight),
        },
    }
    total = sum(item["weighted_numeric_grade"] for item in criteria.values())
    return {
        "criteria": criteria,
        "numeric_grade": total,
        "letter_grade": grade_submission_c3.get_letter_grade(total),
    }


class C3AverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name) / "data"
        self.endpoints = ["11434:qwen2.5:32b", "11435:llama3.1"]
        self.first = grade(80, 40)
        self.second = grade(60, 80)
        self.write_grade("grade_submission_11434_qwen2.5_32b", self.first)
        self.write_grade("grade_submission_11435_llama3.1", self.second)
        self.human = {
            "correctness": {"num_grades": {"15": 70, "16": 90}, "let_grades": {"15": "A-", "16": "A+"}},
            "style": {"num_grades": {"15": 20, "16": 60}, "let_grades": {"15": "F", "16": "C+"}},
        }
        self.write_human({"1": self.human})

    def write_grade(self, directory, final_grade):
        path = self.data / directory / "1.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"final_grade": final_grade}), encoding="utf-8")

    def write_human(self, grades):
        (self.data / "grades.json").write_text(json.dumps(grades), encoding="utf-8")

    def test_averages_per_criterion_and_preserves_machine_grades(self):
        output = grade_submission_c3.run_c3("1", self.endpoints, self.data)
        self.assertEqual(output, self.data / "grade_submission_c3" / "1.json")
        result = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(result["submissionid"], "1")
        self.assertEqual(result["machine_grades"], [
            {"11434:qwen2.5:32b": {"final_grade": self.first}},
            {"11435:llama3.1": {"final_grade": self.second}},
        ])
        average = result["average_machine_grade"]
        self.assertEqual(average["criteria"]["correctness"], {
            "numeric_grade": 70, "letter_grade": "B", "weight": 0.25,
            "weighted_numeric_grade": 17.5,
        })
        self.assertEqual(average["criteria"]["style"]["numeric_grade"], 60)
        self.assertEqual(average["criteria"]["style"]["letter_grade"], "C")
        self.assertEqual(average["criteria"]["style"]["weighted_numeric_grade"], 45)
        self.assertEqual(average["numeric_grade"], 62.5)
        self.assertEqual(average["letter_grade"], "C")
        self.assertEqual(result["human_grades"][0]["15"]["final_grade"]["criteria"]["correctness"]["letter_grade"], "A-")
        self.assertEqual(result["human_grades"][0]["15"]["final_grade"]["numeric_grade"], 32.5)
        self.assertEqual(result["average_human_grade"]["criteria"]["correctness"]["numeric_grade"], 80)
        self.assertEqual(result["average_human_grade"]["numeric_grade"], 50)
        self.assertEqual(result["error"], {
            "criteria": {"correctness": {"error": 10}, "style": {"error": 20}},
            "error": 12.5,
        })

    def test_missing_human_grades_produce_incomplete_result(self):
        self.write_human({})
        output = grade_submission_c3.run_c3("1", self.endpoints, self.data)
        result = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(result["human_grades"], [])
        self.assertEqual(result["average_human_grade"]["numeric_grade"], "NA")
        self.assertEqual(result["error"]["error"], "NA")
        self.assertEqual(result["error"]["reason"], "missing human grades")
        self.assertTrue(result["error"]["incomplete"])

    def test_partial_human_grader_keeps_available_criteria_and_marks_overall_incomplete(self):
        self.human["style"]["num_grades"].pop("15")
        self.human["style"]["let_grades"].pop("15")
        self.write_human({"1": self.human})
        output = grade_submission_c3.run_c3("1", self.endpoints, self.data)
        result = json.loads(output.read_text(encoding="utf-8"))
        grader = result["human_grades"][0]["15"]["final_grade"]
        self.assertEqual(set(grader["criteria"]), {"correctness"})
        self.assertEqual(grader["numeric_grade"], "NA")
        self.assertEqual(grader["reason"], "missing criteria")
        self.assertTrue(grader["incomplete"])
        self.assertEqual(result["error"]["criteria"]["style"]["error"], 0)
        self.assertEqual(result["error"]["error"], "NA")
        self.assertEqual(result["average_human_grade"]["reason"], "missing criteria")

    def test_missing_human_criterion_and_correctness_alias(self):
        human = {"correctness": self.human["correctness"]}
        self.write_human({"1": human})
        machine = {"criteria": {
            "program_correctness": {"numeric_grade": 70, "weight": 0.25},
            "style": {"numeric_grade": 60, "weight": 0.75},
        }, "numeric_grade": 62.5}
        _, average, error = grade_submission_c3.human_grade_results("1", self.data, machine)
        self.assertEqual(average["criteria"]["program_correctness"]["numeric_grade"], 80)
        self.assertEqual(error["criteria"]["program_correctness"]["error"], 10)
        self.assertEqual(error["criteria"]["style"]["error"], "NA")
        self.assertEqual(error["criteria"]["style"]["reason"], "missing criteria")
        self.assertEqual(error["error"], "NA")

    def test_invalid_or_incompatible_grades_do_not_replace_existing_result(self):
        output = self.data / "grade_submission_c3" / "1.json"
        output.parent.mkdir()
        output.write_text("existing", encoding="utf-8")
        cases = [
            None,
            grade(60, 80, weight=0.5),
            {**self.second, "numeric_grade": 10},
            {**self.second, "letter_grade": "F"},
            {**self.second, "criteria": {"other": self.second["criteria"]["style"]}},
        ]
        for value in cases:
            with self.subTest(value=value):
                self.write_grade("grade_submission_11435_llama3.1", value)
                with self.assertRaises(ValueError):
                    grade_submission_c3.run_c3("1", self.endpoints, self.data)
                self.assertEqual(output.read_text(encoding="utf-8"), "existing")

    def test_cli_reports_missing_input_without_creating_output(self):
        error = io.StringIO()
        with patch.object(grade_submission_c3, "ROOT", self.data.parent), \
             contextlib.redirect_stderr(error):
            status = grade_submission_c3.main(["1", "11434:qwen2.5:32b", "11436:missing"])
        self.assertEqual(status, 1)
        self.assertIn("[ERROR]", error.getvalue())
        self.assertFalse((self.data / "grade_submission_c3" / "1.json").exists())

    def test_rejects_duplicate_endpoint_and_path_traversal(self):
        for submission, endpoints in (
            ("../1", self.endpoints),
            ("1", ["11434:qwen2.5:32b", "11434:qwen2.5:32b"]),
        ):
            with self.subTest(submission=submission), self.assertRaises(ValueError):
                grade_submission_c3.run_c3(submission, endpoints, self.data)

    @unittest.skipUnless(os.name == "nt", "Windows batch wrapper")
    def test_batch_wrapper_forwards_arguments_and_exit_code(self):
        root = Path(self.temp.name)
        name = "grade_submission_c3.bat"
        shutil.copy(ROOT / "bin" / name, root / name)
        (root / "pythonx.bat").write_text(
            "@echo off\necho ARGS %*\nexit /b %MOCK_EXIT_CODE%\n"
        )
        env = os.environ.copy()
        env["PATH"] = str(root) + os.pathsep + env["PATH"]
        env["MOCK_EXIT_CODE"] = "7"
        endpoints = [f"{11434 + i}:model:{i}" for i in range(10)]
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", str(root / name), "1", *endpoints],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertIn("grade_submission_c3.py", result.stdout)
        self.assertIn(" 1 " + " ".join(endpoints), result.stdout)


if __name__ == "__main__":
    unittest.main()
