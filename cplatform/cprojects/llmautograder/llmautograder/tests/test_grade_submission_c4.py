import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import grade_submission_c4 as c4


class C4Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.submission = self.data / "assignment_3" / "submissions" / "1"
        self.submission.mkdir(parents=True)
        (self.submission / "A.java").write_text("class A {}", encoding="utf-8")
        (self.submission / "B.java").write_text("class B {}", encoding="utf-8")
        (self.data / "rubric_questions.txt").write_text("First?\n\nSecond?\n", encoding="utf-8")
        self.answer = {
            "answer": "Yes", "exists": True, "reason": "A class exists",
            "evidence": "class A", "instances": [
                {"description": "A", "reason": "It is a class", "evidence": "class A"}
            ],
        }

    def test_interactive_reviews_every_pair_and_stores_boolean_responses(self):
        llm = Mock()
        llm.getPromptResponse.return_value = json.dumps(self.answer)
        inputs = ["invalid", "yes", "no", "y"] + ["n", "y", "n"] * 3
        with patch.object(c4, "CLLM", return_value=llm), \
             patch("builtins.input", side_effect=inputs), contextlib.redirect_stdout(io.StringIO()) as out:
            path = c4.run_c4("1", self.data, "test-model", "1234")
        result = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(path, self.data / "grade_submission_c4" / "1.json")
        self.assertEqual([(r["file"], r["question"]) for r in result["reviews"]],
                         [("A.java", "First?"), ("A.java", "Second?"),
                          ("B.java", "First?"), ("B.java", "Second?")])
        self.assertEqual(result["reviews"][0]["human_review"], {
            "existence_correct": True, "quantity_correct": False,
            "instance_quality_correct": [True],
        })
        first_answer = result["reviews"][0]["model_answer"]
        self.assertEqual(first_answer["line_number"], 1)
        self.assertEqual(first_answer["instances"][0]["line_number"], 1)
        self.assertIsNone(result["reviews"][2]["model_answer"]["line_number"])
        self.assertEqual(llm.prompt.call_count, 4)
        prompt = json.loads(llm.prompt.call_args_list[0].args[0])
        self.assertEqual((prompt["question"], prompt["source_code"]), ("First?", "class A {}"))
        self.assertIn("Please enter y or n.", out.getvalue())
        self.assertIn("WARNING: Instance evidence", out.getvalue())

    def test_evidence_locations_for_multiline_missing_and_duplicate_excerpts(self):
        source = "header\nstart\nend\nsame\nmiddle\nsame\n"
        answer = {
            **self.answer, "evidence": "start\nend", "line_number": 999,
            "instances": [
                {"description": "duplicate", "reason": "reason", "evidence": "same"},
                {"description": "missing", "reason": "reason", "evidence": "absent"},
            ],
        }
        with patch("builtins.input", side_effect=["y"] * 4), contextlib.redirect_stdout(io.StringIO()) as out:
            c4.review_answer("A.java", "Question?", answer, source)
        self.assertEqual(answer["line_number"], 2)
        self.assertEqual(answer["matching_line_numbers"], [2])
        self.assertIsNone(answer["instances"][0]["line_number"])
        self.assertEqual(answer["instances"][0]["matching_line_numbers"], [4, 6])
        self.assertIsNone(answer["instances"][1]["line_number"])
        self.assertEqual(answer["instances"][1]["matching_line_numbers"], [])
        self.assertIn("Evidence (line 2)", out.getvalue())
        self.assertIn("possible lines 4, 6", out.getvalue())
        self.assertIn("not an exact excerpt", out.getvalue())

    def test_completed_legacy_result_gets_locations_on_resume_without_model_calls(self):
        llm = Mock()
        llm.getPromptResponse.return_value = json.dumps(self.answer)
        with patch.object(c4, "CLLM", return_value=llm), \
             patch("builtins.input", side_effect=["y"] * 12), contextlib.redirect_stdout(io.StringIO()):
            path = c4.run_c4("1", self.data)
        result = json.loads(path.read_text(encoding="utf-8"))
        for record in result["reviews"]:
            answer = record["model_answer"]
            for item in [answer, *answer["instances"]]:
                item.pop("line_number")
                item.pop("matching_line_numbers")
        original_human = result["reviews"][0]["human_review"]
        path.write_text(json.dumps(result), encoding="utf-8")
        with patch.object(c4, "CLLM") as client:
            c4.run_c4("1", self.data)
        client.assert_not_called()
        updated = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(updated["reviews"][0]["model_answer"]["line_number"], 1)
        self.assertEqual(updated["reviews"][0]["model_answer"]["instances"][0]["line_number"], 1)
        self.assertEqual(updated["reviews"][0]["human_review"], original_human)

    def test_interruption_saves_completed_reviews_and_resume_checks_sources(self):
        llm = Mock()
        llm.getPromptResponse.return_value = json.dumps(self.answer)
        with patch.object(c4, "CLLM", return_value=llm), \
             patch("builtins.input", side_effect=["y", "y", "y", EOFError]), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(EOFError):
                c4.run_c4("1", self.data)
        path = self.data / "grade_submission_c4" / "1.json"
        self.assertEqual(len(json.loads(path.read_text(encoding="utf-8"))["reviews"]), 1)
        (self.submission / "A.java").write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "does not match"):
            c4.run_c4("1", self.data)
        (self.submission / "A.java").write_text("class A {}", encoding="utf-8")
        llm.reset_mock()
        with patch.object(c4, "CLLM", return_value=llm), \
             patch("builtins.input", side_effect=["n"] * 9), \
             contextlib.redirect_stdout(io.StringIO()):
            c4.run_c4("1", self.data)
        self.assertEqual(llm.prompt.call_count, 3)
        self.assertEqual(len(json.loads(path.read_text(encoding="utf-8"))["reviews"]), 4)

    def test_empty_instances_and_invalid_llm_response(self):
        answer = {**self.answer, "exists": False, "evidence": "", "instances": []}
        with patch("builtins.input", side_effect=["y", "n"]), contextlib.redirect_stdout(io.StringIO()):
            review = c4.review_answer("A.java", "Question?", answer, "class A {}")
        self.assertEqual(review["instance_quality_correct"], [])
        self.assertEqual(c4.parse_response("```json\n" + json.dumps(answer) + "\n```"), answer)
        with self.assertRaisesRegex(ValueError, "invalid"):
            c4.parse_response(json.dumps({**answer, "exists": "yes"}))
        with self.assertRaisesRegex(ValueError, "not valid JSON"):
            c4.parse_response("not json")

    def test_direct_command_help(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "src" / "grade_submission_c4.py"), "--help"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PORT:MODEL", result.stdout)

    def test_command_parses_endpoint_and_preserves_model_tag(self):
        with patch.object(c4, "run_c4", return_value=self.data / "result.json") as run, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c4.main(["1", "11434:qwen2.5:32b"]), 0)
        run.assert_called_once_with("1", ROOT / "data", "qwen2.5:32b", "11434")

    def test_command_rejects_missing_or_invalid_endpoint(self):
        for args in (["1"], ["1", "11434"], ["1", "0:llama3.1"],
                     ["1", "65536:llama3.1"], ["1", "11434:"], ["1", "11434:model:"]):
            with self.subTest(args=args), patch.object(c4, "run_c4") as run, \
                 contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                c4.main(args)
            self.assertEqual(error.exception.code, 2)
            run.assert_not_called()

    def test_real_client_streams_to_local_ollama_endpoint(self):
        requests = []
        answer = self.answer

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                body = (json.dumps({"response": json.dumps(answer), "done": True}) + "\n").encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            with patch("builtins.input", side_effect=["y"] * 12), contextlib.redirect_stdout(io.StringIO()):
                path = c4.run_c4("1", self.data, "local-test", str(server.server_port))
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
        self.assertEqual(len(json.loads(path.read_text(encoding="utf-8"))["reviews"]), 4)
        self.assertEqual(len(requests), 4)
        self.assertEqual(requests[0][0], "/api/generate")
        self.assertEqual(requests[0][1]["model"], "local-test")
        self.assertTrue(requests[0][1]["stream"])

    def test_invalid_submission_and_changed_prior_review_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "digits"):
            c4.run_c4("../1", self.data)
        llm = Mock()
        llm.getPromptResponse.return_value = json.dumps(self.answer)
        with patch.object(c4, "CLLM", return_value=llm), \
             patch("builtins.input", side_effect=["y", "y", "y", EOFError]), \
             contextlib.redirect_stdout(io.StringIO()), self.assertRaises(EOFError):
            c4.run_c4("1", self.data)
        path = self.data / "grade_submission_c4" / "1.json"
        result = json.loads(path.read_text(encoding="utf-8"))
        result["reviews"][0]["human_review"]["existence_correct"] = "yes"
        path.write_text(json.dumps(result), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "invalid human"):
            c4.run_c4("1", self.data)


@unittest.skipUnless(os.name == "nt", "Windows batch wrapper")
class C4BatchWrapperTests(unittest.TestCase):
    def test_forwards_endpoint_and_exit_code_from_path_with_spaces(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project with spaces"
            bin_dir = root / "bin"
            bin_dir.mkdir(parents=True)
            shutil.copy(ROOT / "bin" / "grade_submission_c4.bat", bin_dir)
            fake_bin = root / "fake bin"
            fake_bin.mkdir()
            (fake_bin / "pythonx.bat").write_text(
                '@echo off\necho ARGS %*\nexit /b 7\n', encoding="utf-8"
            )
            env = os.environ.copy()
            env["PATH"] = str(fake_bin) + os.pathsep + env["PATH"]
            command = [
                str(bin_dir / "grade_submission_c4.bat"),
                "12", "11434:qwen2.5:32b",
            ]
            result = subprocess.run(
                'cmd.exe /d /s /c "' + subprocess.list2cmdline(command) + '"',
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
            self.assertIn("grade_submission_c4.py", result.stdout)
            self.assertIn("12 11434:qwen2.5:32b", result.stdout)


if __name__ == "__main__":
    unittest.main()
