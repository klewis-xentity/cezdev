import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "src" / "c3dclassessdk_py"))

from grade_submission import CSubmissionGrader
from c3dclasses.csystem.cai.cllm.cllm import CSimpleOllama


def stream_response(*chunks):
    return io.BytesIO(
        b"".join(json.dumps(chunk).encode("utf-8") + b"\n" for chunk in chunks)
    )


class GradeStreamingTests(unittest.TestCase):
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
