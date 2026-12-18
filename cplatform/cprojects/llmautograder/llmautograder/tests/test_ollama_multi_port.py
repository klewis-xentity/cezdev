import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(os.name == "nt", "Windows batch wrappers")
class OllamaMultiPortTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ("ollama.serve.bat", "ollama.stop.bat"):
            shutil.copy(ROOT / name, self.root / name)
        for name in ("ollama.serve-ssh.bat", "ollama.stop-ssh.bat"):
            (self.root / name).write_text(
                '@echo off\n'
                'echo %~n0 %*\n'
                'if "%MOCK_FAIL_PORT%"=="" exit /b 0\n'
                'echo %* | findstr /c:"--port %MOCK_FAIL_PORT%" >nul\n'
                'if not errorlevel 1 exit /b 1\n'
                'exit /b 0\n'
            )

    def run_wrapper(self, name, *args, fail_port=""):
        env = os.environ.copy()
        env["MOCK_FAIL_PORT"] = fail_port
        return subprocess.run(
            ["cmd.exe", "/d", "/c", str(self.root / name), *args],
            env=env, capture_output=True, text=True,
        )

    def test_multiple_launches_use_requested_resources(self):
        result = self.run_wrapper("ollama.serve.bat", "11434:96G", "11435:48G")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("ollama.serve-ssh --gpu any --mem 96G --port 11434 --time 02:00:00 --cpus 8", result.stdout)
        self.assertIn("ollama.serve-ssh --gpu any --mem 48G --port 11435 --time 02:00:00 --cpus 8", result.stdout)

    def test_multiple_stops_continue_after_failure(self):
        result = self.run_wrapper("ollama.stop.bat", "11434", "11435", fail_port="11434")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ollama.stop-ssh --port 11434", result.stdout)
        self.assertIn("ollama.stop-ssh --port 11435", result.stdout)

    def test_invalid_input_does_not_invoke_any_script(self):
        for name, args in (
            ("ollama.serve.bat", ("11434:96G", "11435:bad")),
            ("ollama.serve.bat", ("11434:96G", "11434:48G")),
            ("ollama.serve.bat", ("65536:96G",)),
            ("ollama.stop.bat", ("11434", "1023")),
            ("ollama.stop.bat", ("11434", "11434")),
        ):
            with self.subTest(name=name, args=args):
                result = self.run_wrapper(name, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("-ssh --", result.stdout)


if __name__ == "__main__":
    unittest.main()
