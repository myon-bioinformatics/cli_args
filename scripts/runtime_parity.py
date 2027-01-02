"""Emit stable cli_args runtime results for cross-version comparison."""

import argparse
from contextlib import redirect_stderr
from io import StringIO
import json
import os
import sys

import cli_args


# Observed CI range, not a maximum supported Python version.
RUNTIME_TEST_VERSIONS = ("3.12", "3.13", "3.14", "3.15")


def main():
    parser = cli_args.make_parser(suggest_unknown=True)
    parser.add_argument("--count", type=int)
    parsed = vars(parser.parse_args(["--count", "3"]))
    stderr = StringIO()
    try:
        with redirect_stderr(stderr):
            parser.parse_args(["--cout", "3"])
    except SystemExit as error:
        typo_exit = error.code
    else:
        typo_exit = 0

    rejected = []
    for value in ("0", "-1", "nan", "inf", "bad"):
        try:
            cli_args.positive_seconds(value)
        except argparse.ArgumentTypeError:
            rejected.append(value)

    # Keep the actual CLI render path in the same comparison fixture.
    payload = {"argv": ["example", "日本語"], "returncode": 0, "stdout": "ok",
               "stderr": "", "executed": True}
    rendered = cli_args.run_cli(cli_args.__file__, "render", "--format", "json",
                                python_options=("-B", "-S"), timeout=30,
                                stdin=json.dumps(payload, ensure_ascii=False) + "\n")
    if rendered.returncode != 0 or rendered.json() != payload:
        raise SystemExit("CLI render fixture failed")

    # The native usage message varies by Python version. Compare the hint and status.
    result = {
        "rendered_stdout": rendered.stdout,
        "parsed": parsed,
        "positive_seconds": cli_args.positive_seconds("1.5"),
        "rejected_seconds": rejected,
        "typo_exit": typo_exit,
        "typo_suggestion": "did you mean '--count'?" in stderr.getvalue(),
    }
    print(json.dumps(result, sort_keys=True))


def verify_runtime():
    """Install the managed versions once and run the same stdlib tests on each."""
    from cli_args import Command, run_command, uv_python_command

    def execute(command, *, env=None, timeout=180):
        result = run_command(command, env=env, timeout=timeout, max_output_bytes=2_000_000)
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        if result.returncode != 0 or result.timed_out or result.output_limited:
            raise SystemExit("runtime command failed: " + repr(command.argv))

    execute(Command(("uv", "python", "install", *RUNTIME_TEST_VERSIONS)), timeout=300)
    for version in RUNTIME_TEST_VERSIONS:
        print("Verify cli_args on managed Python " + version, flush=True)
        env = {**os.environ, "CLI_ARGS_EXPECT_PYTHON": version,
               "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        execute(uv_python_command(version, "-B", "-S", "-m", "unittest", "discover",
                                  "-s", "tests", "-p", "test_runtime_compatibility.py", "-v"),
                env=env)


def verify_stdlib_surface():
    """Check the public stdlib surface without site packages."""
    assert cli_args.__all__


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-runtime", action="store_true",
                      help="verify the actual managed Python runtime matrix")
    mode.add_argument("--verify-stdlib", action="store_true",
                      help="check the public stdlib surface without site packages")
    args = parser.parse_args()
    if args.verify_runtime:
        verify_runtime()
    elif args.verify_stdlib:
        verify_stdlib_surface()
    else:
        main()
