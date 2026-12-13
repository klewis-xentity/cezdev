import io
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "src" / "c3dclassessdk_py"))

import grade_submission
from grade_submission import CSubmissionGrader
from c3dclasses.csystem.cai.cllm.cllm import CSimpleOllama


def stream_response(*chunks):
    return io.BytesIO(
        b"".join(json.dumps(chunk).encode("utf-8") + b"\n" for chunk in chunks)
    )


def write_marking_rubric(data):
    rubric_dir = data / "rubic" / "markingRubric"
    rubric_dir.mkdir(parents=True)
    (rubric_dir / "rubric.json").write_text(json.dumps({
        "criterion": {"weight": 1.0, "questions": [0], "op": "or"},
    }), encoding="utf-8")


class GradeStreamingTests(unittest.TestCase):
    def test_mixed_cached_and_new_chunks_keep_their_own_model_details(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            write_marking_rubric(data)
            submission = root / "submission"
            template = root / "template"
            submission.mkdir()
            template.mkdir()
            for directory in (submission, template):
                (directory / "Hello.java").write_text("x" * 5000, encoding="utf-8")
            output_file = root / "submission.json"
            old_details = {
                "model": "previous-model",
                "configured_url": "http://localhost:11111/v1",
                "duration_seconds": 4.0,
            }
            grader = CSubmissionGrader()
            grader.m_strsubmissionpath = str(submission)
            grader.m_strtemplatepath = str(template)
            grader.m_strjsonsubmissionfilename = str(output_file)
            grader.m_strspec = "Question"
            grader.m_strmodel = "new-model"
            grader.m_cllm = Mock()
            grader.m_cllm.api_base = "http://localhost:22222/v1"
            grader.m_cllm.getPromptResponse.side_effect = ["answer", "feedback"]
            grader.m_cllm.parseJSON.return_value = ["yes - all - excellent"]
            grader.m_jsonsubmission = {
                "metadata": {},
                "filenames": {"hello.java.0": [1]},
                "machine_feedback": {"hello.java.0": "cached"},
                "assessment_details": {"hello.java.0": old_details},
            }
            with patch.object(grade_submission, "get_data_directory", return_value=str(data)), \
                 patch.object(grade_submission, "split_text_into_chunks", return_value=["part one", "part two"]), \
                 patch.object(grader, "evaluateJavaSubmission", return_value=True), \
                 patch.object(grade_submission, "writeTextToFilename"), \
                 redirect_stdout(io.StringIO()):
                self.assertTrue(grader.gradeSubmissionSummary())
            stored = json.loads(output_file.read_text(encoding="utf-8"))
            file_info = stored["processing"]["files"]["Hello.java"]
            self.assertEqual(file_info["status"], "mixed")
            self.assertEqual(file_info["cached_chunks"], 1)
            self.assertEqual(file_info["processed_chunks"], 1)
            self.assertGreaterEqual(stored["processing"]["total_seconds"], file_info["duration_seconds"])
            self.assertEqual(stored["assessment_details"]["hello.java.0"], old_details)
            self.assertEqual(stored["assessment_details"]["hello.java.1"]["model"], "new-model")
            self.assertEqual(stored["assessment_details"]["hello.java.1"]["configured_url"], "http://localhost:22222/v1")

    def test_simulation_suite_output_updates_cached_submission(self):
        for compilable in (True, False):
            with self.subTest(compilable=compilable), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                data = root / "data"
                suite = data / "test_suite"
                suite.mkdir(parents=True)
                write_marking_rubric(data)
                (suite / "SimulationTestSuite.java").write_text(
                    "public class SimulationTestSuite {\n"
                    " public static void main(String[] args) {\n"
                    '  System.out.println("test_id,status");\n'
                    '  System.out.println("T01,pass");\n'
                    '  System.out.println("T02,skip");\n'
                    '  System.out.println("F01,pending");\n'
                    '  System.err.println("test details");\n'
                    " }\n"
                    "}\n", encoding="utf-8"
                )
                (suite / "OtherTest.java").write_text(
                    "public class OtherTest { public static void main(String[] args) {"
                    ' System.out.println("unexpected"); } }', encoding="utf-8"
                )
                submission = root / "submission"
                submission.mkdir()
                template = root / "template"
                template.mkdir()
                source = "public class Hello {}" if compilable else "public class Hello { invalid }"
                for directory in (submission, template):
                    (directory / "Hello.java").write_text(source, encoding="utf-8")
                (submission / "SimulationTestSuite.java").write_text(
                    "this outdated suite cannot compile", encoding="utf-8"
                )
                output_file = root / "submission.json"
                grader = CSubmissionGrader()
                grader.m_strsubmissionpath = str(submission)
                grader.m_strtemplatepath = str(template)
                grader.m_strjsonsubmissionfilename = str(output_file)
                grader.m_jsonsubmission = {
                    "metadata": {"test_results": "old"},
                    "filenames": {"hello.java": [1], "simulationtestsuite.java": [1]},
                    "machine_feedback": {"hello.java": "cached", "simulationtestsuite.java": "cached"},
                }
                output = io.StringIO()
                with patch.object(grade_submission, "get_data_directory", return_value=str(data)), \
                     patch.object(grade_submission, "writeTextToFilename"), \
                     redirect_stdout(output):
                    self.assertTrue(grader.gradeSubmissionSummary())
                messages = output.getvalue()
                stages = [
                    "Starting compilation...",
                    f"Compilation finished: {'PASSED' if compilable else 'FAILED'}",
                    "Starting testing...",
                    f"Testing finished: {'PENDING REVIEW' if compilable else 'INCOMPLETE'}",
                ]
                positions = [messages.index(stage) for stage in stages]
                self.assertEqual(positions, sorted(positions))
                self.assertIn("Passed: 1, Failed: 0, Skipped: 1, Pending: 1", messages)
                self.assertNotIn("T01,pass", messages)
                self.assertNotIn("test details", messages)
                if not compilable:
                    self.assertIn("Compiler diagnostics:", messages)
                    self.assertIn("submission compilation failed", messages.lower())
                results = json.loads(output_file.read_text(encoding="utf-8"))["metadata"]["test_results"]
                stored = json.loads(output_file.read_text(encoding="utf-8"))
                self.assertIn("final_grade", stored)
                self.assertEqual(stored["final_grade"]["numeric_grade"], 30)
                self.assertEqual(stored["final_grade"]["letter_grade"], "F")
                self.assertIsNone(stored["processing"]["model"])
                self.assertIsNone(stored["processing"]["configured_url"])
                self.assertEqual(stored["processing"]["files"]["Hello.java"]["status"], "cached")
                self.assertIsNone(stored["assessment_details"]["hello.java"]["model"])
                self.assertEqual(results["compile"]["success"], compilable)
                self.assertEqual(
                    results["test"]["results_csv"].splitlines(),
                    ["test_id,status", "T01,pass", "T02,skip", "F01,pending"],
                )
                self.assertEqual(results["test"]["errors_txt"].strip(), "test details")
                self.assertEqual(results["test"]["passed"], 1)
                self.assertEqual(results["test"]["skipped"], 1)
                self.assertEqual(results["test"]["pending"], 1)
                self.assertEqual(results["test"]["failed"], 0)
                self.assertFalse(results["test"]["success"])
                if not compilable:
                    self.assertTrue(any("incomplete build" in error for error in results["errors"]))

    def test_missing_simulation_suite_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            grader = CSubmissionGrader()
            output = io.StringIO()
            with patch.object(grade_submission, "get_data_directory", return_value=tmp), \
                 patch.object(grade_submission, "compile", return_value=True), \
                 redirect_stdout(output):
                grader.evaluateJavaSubmission()
            self.assertTrue(any("source file not found" in error for error in grader.m_testresults["errors"]))
            self.assertIn("Testing finished: NOT RUN", output.getvalue())
            self.assertIn("source file not found", output.getvalue())

    def test_progress_is_printed_before_compile_and_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = Path(tmp) / "test_suite"
            suite.mkdir()
            (suite / "SimulationTestSuite.java").touch()
            output = io.StringIO()

            def compile_submission(source, build, results, exclude_files=()):
                self.assertIn("Starting compilation...", output.getvalue())
                results["compile"] = {"stdout": "compiler message", "stderr": ""}
                return True

            def run_tests(source, build, results, test_class=None):
                self.assertIn("Compilation finished: PASSED", output.getvalue())
                self.assertIn("Starting testing...", output.getvalue())
                results["test"] = {
                    "return_code": 1, "failed": 1, "success": False,
                    "results_csv": "T01,fail\n", "errors_txt": "failure detail",
                }
                results["errors"] = ["failure detail"]

            grader = CSubmissionGrader()
            with patch.object(grade_submission, "get_data_directory", return_value=tmp), \
                 patch.object(grade_submission, "compile", side_effect=compile_submission), \
                 patch.object(grade_submission, "test", side_effect=run_tests), \
                 redirect_stdout(output):
                grader.evaluateJavaSubmission()
            self.assertIn("compiler message", output.getvalue())
            self.assertIn("Testing finished: FAILED", output.getvalue())
            self.assertNotIn("T01,fail", output.getvalue())
            self.assertNotIn("failure detail", output.getvalue())
            self.assertEqual(grader.m_testresults["test"]["errors_txt"], "failure detail")

    def test_direct_java_evaluations_clean_up_each_build_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []

            def compile_submission(source, output, results, exclude_files=()):
                self.assertTrue(Path(output).is_dir())
                paths.append(output)
                return False

            grader = CSubmissionGrader()
            with patch.object(grade_submission, "get_data_directory", return_value=tmp), \
                 patch.object(grade_submission, "compile", side_effect=compile_submission):
                self.assertFalse(grader.evaluateJavaSubmission())
                self.assertFalse(grader.evaluateJavaSubmission())

            self.assertEqual(len(set(paths)), 2)
            self.assertTrue(all(not Path(path).exists() for path in paths))

    def test_build_path_is_printed_and_saved_for_each_grading_mode(self):
        cases = [
            ("grade_submission", False, True),
            ("grade_submission", True, False),
            ("grade_submission_meta_data", False, True),
        ]
        for mode, cached, compilable in cases:
            with self.subTest(mode=mode, cached=cached):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    data = root / "data"
                    data.mkdir()
                    write_marking_rubric(data)
                    submission = root / "1"
                    submission.mkdir()
                    template = root / "template"
                    template.mkdir()
                    for directory in (submission, template):
                        (directory / "Hello.java").write_text(
                            "public class Hello {}", encoding="utf-8"
                        )
                    rubric = root / "rubric.txt"
                    rubric.write_text("Question\n", encoding="utf-8")
                    output_file = root / "grade_submission" / "1.json"
                    if cached:
                        output_file.parent.mkdir()
                        output_file.write_text(json.dumps({
                            "metadata": {"build_directory": "old"},
                            "filenames": {"hello.java": [1]},
                            "machine_feedback": {"hello.java": "cached"},
                        }), encoding="utf-8")
                    paths = []

                    def compile_submission(source, output, results, exclude_files=()):
                        self.assertTrue(Path(output).is_dir())
                        paths.append(output)
                        results["compile"] = {"success": compilable}
                        return compilable

                    output = io.StringIO()
                    with patch.object(grade_submission, "get_data_directory", return_value=str(data)), \
                         patch.object(grade_submission, "compile", side_effect=compile_submission), \
                         patch.object(grade_submission, "test"), \
                         patch.object(grade_submission, "writeTextToFilename"), \
                         patch.object(grade_submission, "CLLM") as llm_class, \
                         redirect_stdout(output):
                        llm = llm_class.return_value
                        llm.getPromptResponse.side_effect = ["ok", "answer", "feedback"]
                        llm.parseJSON.return_value = ["yes - all - excellent"]
                        getattr(grade_submission, mode)(
                            str(submission), str(rubric), str(template)
                        )

                    self.assertEqual(len(paths), 1)
                    build_path = Path(paths[0])
                    self.assertEqual(build_path.parent, data)
                    self.assertIn(f"  Build path:      {build_path}", output.getvalue())
                    self.assertIn(
                        f"  Test suite path: {data / 'test_suite' / 'SimulationTestSuite.java'}",
                        output.getvalue(),
                    )
                    self.assertEqual(
                        json.loads(output_file.read_text(encoding="utf-8"))["metadata"]["build_directory"],
                        str(build_path),
                    )
                    stored = json.loads(output_file.read_text(encoding="utf-8"))
                    if mode == "grade_submission":
                        self.assertIn("[OK] Grading completed successfully", output.getvalue())
                        self.assertIn("final_grade", stored)
                        processing = stored["processing"]
                        self.assertGreaterEqual(processing["total_seconds"], 0)
                        self.assertGreaterEqual(processing["files"]["Hello.java"]["duration_seconds"], 0)
                        details = stored["assessment_details"]["hello.java"]
                        if cached:
                            self.assertEqual(processing["files"]["Hello.java"]["status"], "cached")
                            self.assertIsNone(processing["model"])
                            self.assertIsNone(details["duration_seconds"])
                            self.assertIsNone(details["model"])
                        else:
                            self.assertEqual(processing["files"]["Hello.java"]["status"], "processed")
                            self.assertEqual(processing["model"], "llama3.1")
                            self.assertEqual(processing["configured_url"], "http://localhost:11434/v1")
                            self.assertEqual(details["model"], "llama3.1")
                            self.assertEqual(details["configured_url"], "http://localhost:11434/v1")
                            self.assertGreaterEqual(details["duration_seconds"], 0)
                    else:
                        self.assertNotIn("final_grade", stored)
                        self.assertGreaterEqual(stored["metadata_processing"]["total_seconds"], 0)
                        self.assertIsNone(stored["metadata_processing"]["model"])
                    self.assertFalse(build_path.exists())

    def test_grader_streams_and_assembles_each_response(self):
        responses = [
            stream_response({"response": "o", "done": False}, {"response": "k", "done": True}),
            stream_response(
                {"response": '```json\n["yes', "done": False},
                {"response": ' - all - excellent"]\n```', "done": True},
            ),
            stream_response({"response": "Good ", "done": False}, {"response": "work.", "done": True}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rubric = root / "rubric.txt"
            rubric.write_text("Question\n", encoding="utf-8")
            grader = CSubmissionGrader()
            self.assertTrue(grader.create(str(root / "1"), str(rubric), str(root), "llama3.2:3b", "11435"))
            with patch("urllib.request.urlopen", side_effect=responses) as urlopen:
                grader.m_cllm.prompt("connection test")
                self.assertEqual(grader.m_cllm.getPromptResponse(), "ok")
                grader.m_cllm.prompt("grade")
                self.assertEqual(grader.m_cllm.parseJSON(), ["yes - all - excellent"])
                grader.m_cllm.prompt("feedback")
                self.assertEqual(grader.m_cllm.getPromptResponse(), "Good work.")

            self.assertEqual(urlopen.call_count, 3)
            for call in urlopen.call_args_list:
                request = call.args[0]
                payload = json.loads(request.data)
                self.assertEqual(request.full_url, "http://localhost:11435/api/generate")
                self.assertEqual(payload["model"], "llama3.2:3b")
                self.assertIs(payload["stream"], True)

    def test_stream_errors_and_incomplete_responses_are_not_accepted(self):
        llm = CSimpleOllama(stream=True)
        responses = [
            (stream_response({"error": "model failed"}), "model failed"),
            (stream_response({"response": "partial", "done": False}), "before completion"),
        ]
        for response, message in responses:
            with self.subTest(message=message):
                with patch("urllib.request.urlopen", return_value=response):
                    with self.assertRaisesRegex(RuntimeError, message):
                        llm.invoke("test")

    def test_streaming_over_http(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                self.wfile.write(b'{"response":"Hello ","done":false}\n')
                self.wfile.flush()
                self.wfile.write(b'{"response":"world","done":true}\n')

            def log_message(self, format, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                llm = CSimpleOllama(api_base=f"http://127.0.0.1:{server.server_port}", stream=True)
                self.assertEqual(llm.invoke("test"), "Hello world")
            finally:
                server.shutdown()
                worker.join()
        self.assertIs(requests[0]["stream"], True)

    def test_non_streaming_client_remains_supported(self):
        llm = CSimpleOllama()
        with patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"response":"ok"}')) as urlopen:
            self.assertEqual(llm.invoke("test"), "ok")
        payload = json.loads(urlopen.call_args.args[0].data)
        self.assertIs(payload["stream"], False)


if __name__ == "__main__":
    unittest.main()
