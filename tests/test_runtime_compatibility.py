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

    @unittest.skipUnless(os.name == "posix", "selectable pipes")
    def test_bounded_duplex_without_worker_threads(self):
        from unittest.mock import patch

        # Both outputs exceed normal pipe capacity before the child reads stdin.
        payload = bytes(range(256)) * 1024
        command = cli_args.Command((sys.executable, "-S", "-c",
            "import sys; b=bytes(range(256))*1024; "
            "sys.stderr.buffer.write(b); sys.stderr.flush(); "
            "sys.stdout.buffer.write(b); sys.stdout.flush(); "
            "sys.stdout.buffer.write(sys.stdin.buffer.read())"))
        with patch("threading.Thread.start", side_effect=AssertionError("unexpected thread")):
            result = cli_args.run_command_bytes(command, stdin=payload,
                max_output_bytes=3 * len(payload), timeout=10)
        self.assertEqual(result.stdout, payload * 2)
        self.assertEqual(result.stderr, payload)

    @unittest.skipUnless(os.name == "posix", "selectable pipes")
    def test_bounded_closed_pipes_still_require_exit(self):
        command = cli_args.Command((sys.executable, "-S", "-c",
            "import os,time; os.close(0); os.close(1); os.close(2); time.sleep(10)"))
        result = cli_args.run_command(command, stdin=b"x" * 262144, timeout=0.5, max_output_bytes=0)
        self.assertTrue(result.timed_out)
        self.assertFalse(result.output_limited)
        self.assertIsNone(result.returncode)

    def test_file_output_uses_native_streams_and_preserves_bytes(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        command = cli_args.Command((sys.executable, "-S", "-c",
            "import os,sys; os.write(1,b'A\\xff\\x00'); os.write(2,b'B'); "
            "os.write(1,b'C'); sys.exit(7)"))
        with TemporaryDirectory(prefix="cli args 日本語 ") as directory:
            path = Path(directory) / "child log.bin"
            with path.open("wb") as output:
                output.write(b"prefix:")
                result = cli_args.run_command(command, capture=False,
                    stdout_file=output, merge_stderr=True, timeout=10)
                self.assertFalse(output.closed)
                self.assertEqual(result.returncode, 7)
                self.assertTrue(result.executed)
                self.assertEqual((result.stdout, result.stderr), ("", ""))
                output.write(b":suffix")
            self.assertEqual(path.read_bytes(), b"prefix:A\xff\x00BC:suffix")

    def test_file_output_keeps_stderr_separate_and_checked_status(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import subprocess

        command = cli_args.Command((sys.executable, "-S", "-c",
            "import os,sys; os.write(1,b'output'); os.write(2,b'diagnostic'); sys.exit(9)"))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "stdout"
            with path.open("wb") as output:
                with self.assertRaises(subprocess.CalledProcessError) as raised:
                    cli_args.run_command(command, capture=False,
                        stdout_file=output, timeout=10, check=True)
                self.assertEqual(raised.exception.returncode, 9)
                self.assertFalse(output.closed)
            self.assertEqual(path.read_bytes(), b"output")

    def test_file_output_dry_run_and_invalid_modes(self):
        import io
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            marker = Path(directory) / "ran"
            path = Path(directory) / "out"
            command = cli_args.Command((sys.executable, "-S", "-c",
                "import pathlib,sys; pathlib.Path(sys.argv[1]).touch()", str(marker)))
            with path.open("wb") as output:
                result = cli_args.run_command(command, capture=False,
                    stdout_file=output, merge_stderr=True, dry_run=True)
                self.assertFalse(result.executed)
                self.assertFalse(output.closed)
                for options in (
                    {"stdout_file": output},
                    {"capture": False, "stdout_file": output, "stdin": b"x"},
                    {"capture": False, "stdout_file": output, "max_output_bytes": 1},
                    {"capture": False, "merge_stderr": True},
                ):
                    with self.subTest(options=options), self.assertRaises(ValueError):
                        cli_args.run_command(command, **options)
                with self.assertRaises(TypeError):
                    cli_args.run_command(command, capture=False,
                        stdout_file=output, merge_stderr=1)
                with self.assertRaises(TypeError):
                    cli_args.run_command(command, capture=False, stdout_file=str(path))
                with self.assertRaises(OSError):
                    cli_args.run_command(command, capture=False, stdout_file=io.BytesIO())
            self.assertFalse(marker.exists())
            self.assertEqual(path.read_bytes(), b"")

    def test_file_output_timeout_keeps_partial_log(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import subprocess

        command = cli_args.Command((sys.executable, "-S", "-c",
            "import os,time; os.write(1,b'partial'); time.sleep(60)"))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "out"
            with path.open("wb") as output:
                with self.assertRaises(subprocess.TimeoutExpired):
                    cli_args.run_command(command, capture=False,
                        stdout_file=output, merge_stderr=True, timeout=2, check=True)
                self.assertFalse(output.closed)
            self.assertEqual(path.read_bytes(), b"partial")

