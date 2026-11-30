"""Emit stable cli_args runtime results for cross-version comparison."""

import argparse
from contextlib import redirect_stderr
from io import StringIO
import json

import cli_args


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

    # The native usage message varies by Python version. Compare the hint and status.
    result = {
        "parsed": parsed,
        "positive_seconds": cli_args.positive_seconds("1.5"),
        "rejected_seconds": rejected,
        "typo_exit": typo_exit,
        "typo_suggestion": "did you mean '--count'?" in stderr.getvalue(),
    }
    print(json.dumps(result, sort_keys=True))
