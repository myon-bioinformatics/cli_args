"""Resolve the parent repository default-branch tip for shared vendor tooling."""
from __future__ import annotations

import argparse, hashlib, json, os, sys
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
IDENTITY_SOURCE = ROOT / ".ci-tools/gh_identity/gh_identity.py"
IDENTITY_SHA256 = "4bf23ed6305293ebce6997375d2c3601ae61f1e2e0cd7a96274b982c4b3b0e40"

PARENT_REPOSITORY = "myon-bioinformatics/myon-bioinformatics"
EXPECTED_REPOSITORY_ID = 638801160


def _identity():
    """Execute only the reviewed CI checkout source."""
    if not IDENTITY_SOURCE.is_file():
        raise SystemExit("canonical CI gh_identity checkout is required")
    if hashlib.sha256(IDENTITY_SOURCE.read_bytes()).hexdigest() != IDENTITY_SHA256:
        raise SystemExit("canonical CI gh_identity source digest mismatch")
    return run_path(str(IDENTITY_SOURCE))


def resolve_parent_vendor_tools_head(
    repository: str = PARENT_REPOSITORY,
    expected_repository_id: int = EXPECTED_REPOSITORY_ID,
) -> dict[str, object]:
    ghi = _identity()
    try:
        row = ghi["verified_repo_ref"](repository, "refs/heads/main",
                                       expected_id=expected_repository_id,
                                       expected_branch="main")
    except (ghi["Error"], ValueError) as error:
        raise SystemExit(f"parent repository/ref verification failed: {error}") from error
    return {"repository": row["repository"], "repository_id": row["repository_id"],
            "branch": "main", "sha": row["sha"]}


def _emit_github_actions(resolved: dict[str, object]) -> None:
    github_output = os.environ.get("GITHUB_OUTPUT")
    if not github_output:
        raise SystemExit("GITHUB_OUTPUT is required for --emit-github-actions")
    with open(github_output, "a", encoding="utf-8") as handle:
        handle.write("sha={}\n".format(resolved["sha"]))
        handle.write("branch={}\n".format(resolved["branch"]))
        handle.write("repository_id={}\n".format(resolved["repository_id"]))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("## Resolved parent vendor tools\n\n")
            handle.write(
                "- Repository: `{}` (id `{}`)\n".format(resolved["repository"], resolved["repository_id"])
            )
            handle.write("- Default branch: `{}`\n".format(resolved["branch"]))
            handle.write("- Commit: `{}`\n".format(resolved["sha"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository",
        default=PARENT_REPOSITORY,
        help="parent OWNER/NAME (default: %(default)s)",
    )
    parser.add_argument(
        "--expected-repository-id",
        type=int,
        default=EXPECTED_REPOSITORY_ID,
        help="required GitHub repository id (default: %(default)s)",
    )
    parser.add_argument(
        "--emit-github-actions",
        action="store_true",
        help="write GITHUB_OUTPUT and GITHUB_STEP_SUMMARY for Actions",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print resolved metadata as JSON on stdout",
    )
    args = parser.parse_args(argv)
    resolved = resolve_parent_vendor_tools_head(args.repository, args.expected_repository_id)
    if args.emit_github_actions:
        _emit_github_actions(resolved)
    if args.json or not args.emit_github_actions:
        json.dump(resolved, sys.stdout)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
