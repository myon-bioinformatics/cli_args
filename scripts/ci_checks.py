"""Declarative CI entry points for cli_args stdlib smoke check and selective pytest execution."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE_NAME = re.compile(r"^test_[a-z0-9_]+$")


def select_targets(root: Path, run_all: str, selected_suites: str) -> list[str]:
    """Resolve safe suite file paths from classify-changes outputs, or fall back to full suite."""
    if run_all != "false":
        return []
    try:
        parsed = json.loads(selected_suites)
    except ValueError:
        return []
    if not isinstance(parsed, list) or not parsed:
        return []
    targets: list[str] = []
    for name in parsed:
        if not isinstance(name, str) or not SUITE_NAME.fullmatch(name):
            return []
        rel = f"tests/{name}.py"
        if not (root / rel).is_file():
            return []
        targets.append(rel)
    return targets


def cmd_smoke() -> int:
    """Import cli_args without site-packages and assert its public __all__ contract."""
    sys.path.insert(0, str(ROOT))
    import cli_args
    assert cli_args.__all__
    return 0


def cmd_run_tests(root: Path, *, junitxml: str, run_all: str, selected_suites: str) -> int:
    """Execute selected suites or full non-network pytest suite with JUnit XML output."""
    sys.path.insert(0, str(root))
    import cli_args

    targets = select_targets(root, run_all, selected_suites)
    (root / junitxml).parent.mkdir(parents=True, exist_ok=True)
    cmd = ["uv", "run", "--locked", "pytest", "-q", "-m", "not network", "-ra", "--tb=short", f"--junitxml={junitxml}", *targets]
    result = cli_args.run_command(cli_args.Command(cmd), cwd=root, capture=False)
    return 0 if result.returncode is None else result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("smoke", help="Verify cli_args imports cleanly and exposes __all__.")
    run = sub.add_parser("run-tests", help="Run selected or full non-network pytest suite via uv run --locked.")
    run.add_argument("--junitxml", default="test-results/pytest-3.15.xml", help="JUnit XML output path.")
    run.add_argument("--run-all", default=os.environ.get("RUN_ALL", "true"), help="classify-changes run_all flag.")
    run.add_argument("--selected-suites", default=os.environ.get("SELECTED_SUITES", "[]"), help="JSON array of suite names.")
    args = parser.parse_args(argv)
    if args.command == "smoke":
        return cmd_smoke()
    if args.command == "run-tests":
        return cmd_run_tests(ROOT, junitxml=args.junitxml, run_all=args.run_all, selected_suites=args.selected_suites)
    raise SystemExit(2)


if __name__ == "__main__":
    raise SystemExit(main())
