import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "src" / "c3dclassessdk_py"))

import grade_submission
from compute_final_grade import CFinalSubmissionGrader, calculate_grade_summary


class FinalGradeTests(unittest.TestCase):
    def setUp(self):
        self.rubric = {
            "correctness": {"weight": 0.6, "questions": [0, 1], "op": "or"},
            "style": {"weight": 0.4, "questions": [2], "op": "majority"},
        }
        self.submission = {
            "metadata": {
                "compilable": 1.0, "complete": 1.0, "similarity_percentage": 0.5,
                "percentage_of_nontemplate_files": 0.5,
                "percentage_of_template_files": 0.5,
            },
            "filenames": {"a.java": [1.0, 0.5, 0.8], "b.java": [0.5, 0.8, 0.6]},
        }

    def summary(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return calculate_grade_summary(self.submission, self.rubric)

    def test_custom_output_directory_creates_and_reuses_submission_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rubric = root / "questions.txt"
            rubric.write_text("Question\n", encoding="utf-8")
            output = root / "custom output" / "nested"
            grader = grade_submission.CSubmissionGrader()
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(grader.create(str(root / "1"), str(rubric), output_dir=str(output)))
            self.assertEqual(Path(grader.m_strjsonsubmissionfilename), output / "1.json")
            self.assertTrue(output.is_dir())
            cached = {"metadata": {"complete": 1}}
            (output / "1.json").write_text(json.dumps(cached), encoding="utf-8")
            grader = grade_submission.CSubmissionGrader()
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(grader.create(str(root / "1"), str(rubric), output_dir=str(output)))
            self.assertEqual(grader.m_jsonsubmission, cached)

    def test_grading_modes_forward_custom_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            for mode in (grade_submission.grade_submission, grade_submission.grade_submission_meta_data):
                with self.subTest(mode=mode.__name__), \
                     patch.object(grade_submission, "get_data_directory", return_value=tmp), \
                     patch.object(grade_submission, "CSubmissionGrader") as grader_class, \
                     contextlib.redirect_stdout(io.StringIO()):
                    mode("submission", "rubric", "template", "model", "11435", "custom output")
                    grader_class.return_value.create.assert_called_once_with(
                        "submission", "rubric", "template", "model", "11435", "custom output"
                    )

    def test_numeric_letter_and_weighted_scores(self):
        result = self.summary()
        correctness = result["criteria"]["correctness"]
        style = result["criteria"]["style"]
        self.assertAlmostEqual(correctness["numeric_grade"], 90)
        self.assertEqual(correctness["letter_grade"], "A")
        self.assertAlmostEqual(correctness["weighted_numeric_grade"], 54)
        self.assertEqual(style["numeric_grade"], 80)
        self.assertEqual(style["letter_grade"], "A")
        self.assertAlmostEqual(style["weighted_numeric_grade"], 32)
        self.assertAlmostEqual(result["numeric_grade"], 86)
        self.assertEqual(result["letter_grade"], "A")

    def test_compilation_and_completeness_overrides(self):
        self.submission["metadata"]["compilable"] = 0.0
        result = self.summary()
        self.assertEqual(result["criteria"]["correctness"]["numeric_grade"], 49)
        self.assertEqual(result["criteria"]["correctness"]["letter_grade"], "F")
        self.assertAlmostEqual(result["numeric_grade"], 61.4)
        self.assertEqual(result["letter_grade"], "C")
        self.submission["metadata"]["complete"] = 0.0
        result = self.summary()
        self.assertAlmostEqual(result["numeric_grade"], 30)
        self.assertEqual(result["letter_grade"], "F")

    def test_sum_aggregation_returns_average(self):
        self.rubric = {
            "average": {"weight": 1.0, "questions": [0, 1], "op": "sum"},
        }
        result = self.summary()
        self.assertAlmostEqual(result["numeric_grade"], 70)
        self.assertEqual(result["letter_grade"], "B")

    def test_invalid_or_missing_file_scores_are_rejected(self):
        for values in (None, [1.0], [1.0, 0.5, float("nan")]):
            with self.subTest(values=values):
                self.submission["filenames"]["a.java"] = values
                with self.assertRaises(ValueError):
                    self.summary()

    def test_standalone_grader_updates_submission_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            submission = root / "1.json"
            rubric = root / "rubric.json"
            submission.write_text(json.dumps(self.submission), encoding="utf-8")
            rubric.write_text(json.dumps(self.rubric), encoding="utf-8")
            grader = CFinalSubmissionGrader(create_output=False)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(grader.create(str(submission), str(rubric)))
                grader.m_stroutputpathfile = str(root / "m_grades.json")
                total = grader.doEvaluation()
            stored = json.loads(submission.read_text(encoding="utf-8"))
            self.assertAlmostEqual(stored["final_grade"]["numeric_grade"], total)
            self.assertEqual(stored["final_grade"]["letter_grade"], "A")
            self.assertEqual(stored["filenames"], self.submission["filenames"])

    def test_incomplete_grading_removes_stale_final_grade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            submission = root / "submission"
            template = root / "template"
            submission.mkdir()
            template.mkdir()
            for directory in (submission, template):
                (directory / "A.java").write_text("class A {}", encoding="utf-8")
            output = root / "1.json"
            grader = grade_submission.CSubmissionGrader()
            grader.m_strsubmissionpath = str(submission)
            grader.m_strtemplatepath = str(template)
            grader.m_strjsonsubmissionfilename = str(output)
            grader.m_jsonsubmission = {
                "metadata": {}, "final_grade": {"numeric_grade": 100},
                "filenames": {"a.java": [1.0, 0.5, 0.8]},
            }
            with patch.object(grader, "evaluateJavaSubmission", return_value=True), \
                 patch.object(grader, "gradeSubmissionSummaryOfAFile", side_effect=ValueError("failed")), \
                 patch.object(grade_submission, "writeTextToFilename"), \
                 contextlib.redirect_stdout(io.StringIO()) as output_stream:
                self.assertFalse(grader.gradeSubmissionSummary())
            stored = json.loads(output.read_text(encoding="utf-8"))
            self.assertNotIn("final_grade", stored)
            self.assertEqual(stored["processing"]["files"]["A.java"]["status"], "failed")
            self.assertGreaterEqual(stored["processing"]["total_seconds"], 0)
            self.assertIn("Final grade not calculated", output_stream.getvalue())


if __name__ == "__main__":
    unittest.main()
