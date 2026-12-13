from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "c3dclassessdk_py"))

from c3dclasses.ccore.cutility.cutility import compile, is_compilable, test


class JavaEvaluationTests(unittest.TestCase):
    def test_compile_uses_requested_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_directory = root / "src"
            output_directory = root / "classes"
            source_directory.mkdir()
            output_directory.mkdir()
            (output_directory / "stale.txt").write_text(
                "stale", encoding="utf-8"
            )
            stale_directory = output_directory / "stale"
            stale_directory.mkdir()
            (stale_directory / "old.class").write_bytes(b"old")
            (source_directory / "Hello.java").write_text(
                "public class Hello {}",
                encoding="utf-8",
            )
            results = {}

            self.assertTrue(
                compile(str(source_directory), str(output_directory), results)
            )
            self.assertTrue(results["compile"]["success"])
            self.assertEqual(
                results["compile"]["build_directory"],
                str(output_directory),
            )
            self.assertTrue((output_directory / "Hello.class").is_file())
            self.assertFalse((output_directory / "stale.txt").exists())
            self.assertFalse((output_directory / "stale").exists())

    def test_results_are_written_to_json_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Adder.java").write_text(
                "public class Adder { static int add(int a, int b) { return a + b; } }",
                encoding="utf-8",
            )
            (root / "AdderTest.java").write_text(
                "public class AdderTest {\n"
                " public static void main(String[] args) {\n"
                '  System.out.println("test_id,status");\n'
                '  System.out.println(Adder.add(2, 3) == 5 ? "T01,pass" : "T01,fail");\n'
                "  if (Adder.add(2, 3) != 5) System.exit(1);\n"
                " }\n"
                "}",
                encoding="utf-8",
            )
            results = {"old": True}

            self.assertTrue(is_compilable(str(root), results))
            self.assertTrue(results["compile"]["success"])
            self.assertNotIn("old", results)

            with tempfile.TemporaryDirectory() as build_directory:
                self.assertTrue(
                    is_compilable(
                        str(root),
                        results,
                        [str(root / "AdderTest.java")],
                        build_directory,
                    )
                )
                test_results = test(
                    str(root),
                    build_directory,
                    {}
                )
                self.assertTrue(test_results["test"]["success"])
                self.assertEqual(test_results["test"]["passed"], 1)
                self.assertEqual(test_results["test"]["failed"], 0)
                self.assertEqual(
                    test_results["test"]["cases"],
                    [{"test_id": "T01", "status": "pass"}],
                )

    def test_failed_tests_are_recorded_without_leaving_build_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Broken.java").write_text(
                "public class Broken { static int value() { return 0; } }",
                encoding="utf-8",
            )
            suite = root / "BrokenTest.java"
            suite.write_text(
                "public class BrokenTest {\n"
                " public static void main(String[] args) {\n"
                '  System.out.println("test_id,status");\n'
                '  System.out.println("T01,fail");\n'
                "  System.exit(1);\n"
                " }\n"
                "}",
                encoding="utf-8",
            )
            results = {}

            with tempfile.TemporaryDirectory() as build_directory:
                self.assertTrue(
                    is_compilable(
                        str(root), results, [str(suite)], build_directory
                    )
                )
                test_results = test(str(root), build_directory, {})
                self.assertTrue(test_results["compile"]["success"])
                self.assertFalse(test_results["test"]["success"])
                self.assertEqual(test_results["test"]["failed"], 1)
                self.assertFalse((root / "build").exists())
                self.assertFalse((root / "results.csv").exists())
                self.assertFalse((root / "errors.txt").exists())


if __name__ == "__main__":
    unittest.main()
