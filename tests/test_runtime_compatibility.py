"""Offline behavior checks without pytest or site-packages."""
import argparse, json, os, sys, unittest
import cli_args

class RuntimeCompatibilityTests(unittest.TestCase):
    def test_parse_structured_arguments(self):
        args = cli_args.parse_args([cli_args.Argument(("--count",), {"type": int})], ["--count", "3"])
        self.assertEqual(args.count, 3)

    def test_finite_positive_validation(self):
        self.assertEqual(cli_args.positive_seconds("1.5"), 1.5)
        for value in ("0", "-1", "nan", "inf", "bad"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                cli_args.positive_seconds(value)

    def test_json_rendering(self):
        self.assertEqual(json.loads(cli_args.render_output({"a": [1, 2]}, format="json")), {"a": [1, 2]})

    def test_actual_requested_runtime_and_isolation(self):
        expected = os.environ.get("CLI_ARGS_EXPECT_PYTHON")
        if expected is not None:
            self.assertEqual(f"{sys.version_info.major}.{sys.version_info.minor}", expected)
            self.assertEqual(sys.flags.no_site, 1)

    def test_uv_command_preserves_tokens_and_project_contract(self):
        self.assertEqual(
            cli_args.uv_python_command("3.12", "-S", "tool with spaces.py", "--", "日本語").argv,
            ("uv", "run", "--no-project", "--managed-python", "--python", "3.12",
             "--", "python", "-S", "tool with spaces.py", "--", "日本語"),
        )
        self.assertEqual(
            cli_args.uv_python_command("3.15", "-m", "pytest", "-q", locked=True).argv,
            ("uv", "run", "--locked", "--managed-python", "--python", "3.15",
             "--", "python", "-m", "pytest", "-q"),
        )
        for bad in ("3", "latest", "3.x", "3.012", "--python", "3.12\n", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cli_args.uv_python_command(bad)
        with self.assertRaises(TypeError):
            cli_args.uv_python_command("3.12", locked="true")

    def test_vendor_source_load_without_site_packages(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        name = "cli_args_runtime_vendor"
        with TemporaryDirectory() as directory:
            source = Path(directory) / "tool.py"
            source.write_text("VALUE = 3\n", encoding="utf-8")
            try:
                module = cli_args.load_vendored(name, source)
                self.assertEqual(module.VALUE, 3)
                self.assertIs(cli_args.load_vendored(name, source), module)
            finally:
                sys.modules.pop(name, None)

    def test_real_child_argv_stdin_and_nonzero_status(self):
        code = ("import json, sys; "
                "print(json.dumps([sys.argv[1:], sys.stdin.read(), sys.flags.no_site])); "
                "sys.exit(23)")
        result = cli_args.run_cli("-c", code, "two words", "日本語", "--",
                                  python_options=("-S",), stdin="日本語\n", timeout=10,
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.assertTrue(result.executed)
        self.assertEqual(result.returncode, 23)
        self.assertEqual(result.json(), [["two words", "日本語", "--"], "日本語\n", 1])

    def test_real_child_timeout_and_output_limit(self):
        timeout = cli_args.run_command(
            cli_args.Command((sys.executable, "-S", "-c", "import time; time.sleep(10)")),
            timeout=0.2,
        )
        self.assertTrue(timeout.timed_out)
        self.assertIsNone(timeout.returncode)
        limited = cli_args.run_command(
            cli_args.Command((sys.executable, "-S", "-c", "print('x' * 10000)")),
            max_output_bytes=64, timeout=10,
        )
        self.assertTrue(limited.output_limited)
        self.assertIsNone(limited.returncode)
