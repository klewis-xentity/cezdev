import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import grade_submission_c2 as c2


class C2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.submission = self.data / "assignment_3" / "submissions" / "1"
        self.submission.mkdir(parents=True)
        (self.submission / "Main.java").write_text("class Main {}", encoding="utf-8")
        (self.data / "grade_submission").mkdir()
        rubric_dir = self.data / "rubic" / "markingRubric"
        rubric_dir.mkdir(parents=True)
        self.rubric_path = rubric_dir / "rubric.json"
        self.rubric_path.write_text(json.dumps({
            "correctness": {"weight": 0.6, "questions": [0, 1], "op": "or"},
            "style": {"weight": 0.4, "questions": [2], "op": "majority"},
        }), encoding="utf-8")
        self.questions_path = self.data / "rubric_questions.txt"
        self.questions_path.write_text("First?\nSecond?\nStyle?\n", encoding="utf-8")
        suite = self.data / "test_suite"
        suite.mkdir()
        self.suite_path = suite / "SimulationTestSuite.java"
        self.suite_path.write_text("class SimulationTestSuite {}", encoding="utf-8")
        self.assessment_path = self.data / "grade_submission" / "1.json"
        self.assessment = {
            "metadata": {
                "compilable": 1.0, "complete": 1.0, "similarity_percentage": 0.5,
                "test_results": {
                    "compile": {"success": True},
                    "test": {
                        "return_code": 1, "errors_txt": "failed test detail",
                        "cases": [
                            {"test_id": "T01", "status": "pass"},
                            {"test_id": "T02", "status": "fail"},
                        ],
                    },
                    "errors": ["failed test detail"],
                },
            },
            "filenames": {"main.java": [1.0, 1.0, 0.79]},
            "machine_feedback": {"main.java": "Free-text feedback"},
        }
        self.weights = {"correctness": {"T01": 30, "T02": 30}}
        self.save_assessment()

    def save_assessment(self):
        self.assessment_path.write_text(json.dumps(self.assessment), encoding="utf-8")

    def add_provenance(self):
        context = {
            "submission_id": "1",
            "source_hash": c2.submission_hash(self.submission),
            "rubric_hash": c2.file_hash(self.rubric_path),
            "questions_hash": c2.file_hash(self.questions_path),
            "test_suite_hash": c2.file_hash(self.suite_path),
        }
        self.assessment["metadata"]["provenance"] = dict(context)
        self.assessment["metadata"]["test_results"]["provenance"] = dict(context)
        self.save_assessment()

    def run_c2(self, weights=None):
        with contextlib.redirect_stdout(io.StringIO()):
            return c2.run_c2("1", self.data, weights)

    def test_legacy_assessment_retained_and_records_saved(self):
        before = self.assessment_path.read_bytes()
        result = self.run_c2(self.weights)
        self.assertEqual(self.assessment_path.read_bytes(), before)
        self.assertEqual(result["provenance"]["assessment"], "unverified")
        self.assertEqual(result["criteria"][0]["original_score"], 60)
        self.assertEqual(result["criteria"][0]["final_score"], 60)
        self.assertEqual(result["criteria"][0]["action"], "retain_with_unresolved_flag")
        self.assertTrue(result["unresolved"])
        self.assertEqual(result["initial_feedback"], self.assessment["machine_feedback"])
        processing = result["processing"]
        self.assertIsNone(processing["model"])
        self.assertIsNone(processing["configured_url"])
        self.assertEqual(processing["method"], "deterministic_verification")
        self.assertEqual(processing["files"]["Main.java"]["operation"], "source_hash")
        self.assertGreaterEqual(processing["files"]["Main.java"]["duration_seconds"], 0)
        self.assertGreaterEqual(processing["total_seconds"], processing["files"]["Main.java"]["duration_seconds"])
        self.assertEqual(result["source_hash"], c2.submission_hash(self.submission))
        self.assertEqual(result["initial_assessment_details"], {})
        rubric = json.loads(self.rubric_path.read_text(encoding="utf-8"))
        with contextlib.redirect_stdout(io.StringIO()):
            initial_grade = c2.calculate_grade_summary(self.assessment, rubric)
        self.assertEqual(result["final_grade"], initial_grade)
        self.assertEqual(result["final_grade"]["numeric_grade"], result["total_score"])
        output = self.data / "grade_submission_c2"
        self.assertEqual(json.loads((output / "1.json").read_text(encoding="utf-8")), result)
        for suffix, count in (("inputs", 1), ("verification", 2), ("audit", 2), ("results", 1)):
            records = (output / f"1.{suffix}.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(records), count)
            self.assertTrue(all(json.loads(record)["run_id"] == result["run_id"] for record in records))

    def test_verified_evidence_rescores_only_mapped_criterion(self):
        self.add_provenance()
        self.assessment["assessment_details"] = {
            "main.java": {
                "model": "qwen2.5:32b", "configured_url": "http://localhost:11434/v1",
                "duration_seconds": 2.5,
            },
        }
        self.save_assessment()
        result = self.run_c2(self.weights)
        correctness, style = result["criteria"]
        self.assertEqual(correctness["final_score"], 30)
        self.assertEqual(correctness["action"], "deterministic_rescore")
        self.assertEqual(style["action"], "retain_with_unresolved_flag")
        self.assertTrue(result["unresolved"])
        self.assertEqual(result["verifications"][0]["evidence_refs"], ["test-1", "test-2"])
        self.assertEqual(result["initial_assessment_details"], self.assessment["assessment_details"])
        self.assertIsNone(result["processing"]["model"])
        grade = result["final_grade"]
        self.assertEqual(grade["criteria"]["correctness"], {
            "numeric_grade": 50,
            "letter_grade": "D",
            "weight": 0.6,
            "weighted_numeric_grade": 30,
        })
        self.assertEqual(grade["criteria"]["style"]["numeric_grade"], 79)
        self.assertEqual(grade["criteria"]["style"]["letter_grade"], "B")
        self.assertAlmostEqual(grade["numeric_grade"], 61.6)
        self.assertEqual(grade["letter_grade"], "C")
        self.assertEqual(grade["numeric_grade"], result["total_score"])
        output = self.data / "grade_submission_c2" / "1.json"
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["final_grade"], grade)

    def test_unmapped_or_ambiguous_evidence_is_inconclusive(self):
        self.add_provenance()
        self.assertEqual(self.run_c2()["criteria"][0]["final_score"], 60)
        self.assessment["metadata"]["test_results"]["test"]["cases"].append(
            {"test_id": "T02", "status": "fail"}
        )
        self.save_assessment()
        result = self.run_c2(self.weights)
        self.assertEqual(result["criteria"][0]["final_score"], 60)
        self.assertEqual(result["verifications"][0]["score_status"], "inconclusive")
        self.assertIn("ambiguous", result["verifications"][0]["reason"])

    def test_structured_claims_remain_visible_after_rescoring(self):
        self.add_provenance()
        self.assessment["claims"] = [{
            "criterion_id": "correctness", "claim_id": "CL01",
            "text": "T02 passed", "evidence_refs": ["test-2"],
            "kind": "test_outcome", "test_id": "T02", "asserted_status": "pass",
        }, {
            "criterion_id": "correctness", "claim_id": "CL02",
            "text": "Uncited assertion", "evidence_refs": [],
        }]
        self.save_assessment()
        result = self.run_c2(self.weights)
        checks = result["verifications"][0]["claim_checks"]
        self.assertEqual([check["status"] for check in checks], ["contradicted", "inconclusive"])
        self.assertEqual(result["criteria"][0]["final_score"], 30)
        self.assertTrue(result["criteria"][0]["unresolved_claims"])

    def test_provenance_mismatch_and_invalid_scores_are_rejected(self):
        self.add_provenance()
        (self.submission / "Main.java").write_text("class Main { int x; }", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "provenance mismatch"):
            self.run_c2(self.weights)
        self.assessment["filenames"]["main.java"] = [1.0, 1.0]
        self.save_assessment()
        with self.assertRaisesRegex(ValueError, "score array"):
            self.run_c2()

    def test_invalid_test_weights_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "must sum"):
            self.run_c2({"correctness": {"T01": 1}})

    def test_cli_imports_under_isolated_python(self):
        result = subprocess.run(
            [sys.executable, "-I", str(ROOT / "src" / "grade_submission_c2.py"), "invalid"],
            capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Submission ID must contain only digits", result.stderr)


if __name__ == "__main__":
    unittest.main()
