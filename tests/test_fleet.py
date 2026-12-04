"""Fleet contracts through the parent's shared checks (vendor/fleet_check.py): locks, pins, CI setup, benchmark."""
import json, re, tomllib, unittest

import sys
from pathlib import Path


from cli_args import load_vendored


REPO_ROOT = Path(__file__).resolve().parents[1]


fleet = load_vendored("cli_args_fleet_check", REPO_ROOT / "vendor/fleet_check.py")

ROOT = fleet.repo_root(__file__)
PARENT_WORKFLOW_PIN = "main"  # 🔁 own sources follow main (2026-11-28)
ACCEPTED = {
    "vendor/fleet_check.py",
    "vendor/py_launch.cjs"
}  # 🔁 locked destinations; they follow main
SETUP_UV = "astral-sh/setup-uv@2a39bcff78b189a5800d31cfcf0205c7a3e8381e"
JOBS = {
    "ci.yml": {
        "vendor-locked": "3.15",
        "test": "3.15",
        "node-runtime": "3.15",
        "docker-integration": "3.15",
        "portability": "3.15",
        "negative-evidence": "3.15",
        "runtime": "3.15"
    }
}
EXPECTED_REPORTS = [
    "junit-py3.15/pytest-3.15.xml",
    "junit-node-ubuntu-latest-26/node-ubuntu-latest-26.xml",
    "junit-node-ubuntu-latest-latest/node-ubuntu-latest-latest.xml",
    "junit-node-windows-latest-26/node-windows-latest-26.xml",
    "junit-node-windows-latest-latest/node-windows-latest-latest.xml",
    "junit-node-macos-latest-26/node-macos-latest-26.xml",
    "junit-node-macos-latest-latest/node-macos-latest-latest.xml",
    "junit-docker-integration/docker-integration.xml",
    "junit-container-real/container-real.xml",
    "junit-core-windows/core-windows.xml",
    "junit-core-macos/core-macos.xml"
]



def job(workflow, name):
    return fleet.workflow_job(ROOT, name, workflow)


def test_vendor_lock_matches_checked_in_bytes():
    # Every parent row is listed, so a new or renamed vendored file has to be reviewed here.
    sources = {where: (fleet.PARENT, where.rpartition("/")[2]) for where in ACCEPTED}
    sources["vendor/myon-bioinformatics-LICENSE"] = (fleet.PARENT, "LICENSE")
    sources["vendor/xprobe.py"] = ("myon-bioinformatics/xprobe", "xprobe.py")
    sources["vendor/xprobe-LICENSE"] = ("myon-bioinformatics/xprobe", "LICENSE")
    fleet.check_lock(ROOT, sources=sources)


def test_every_action_is_pinned_by_full_sha_with_version_comment(tmp_path):
    directory = tmp_path / ".github" / "workflows"
    directory.mkdir(parents=True)
    for workflow in (ROOT / ".github" / "workflows").glob("*.y*ml"):
        lines = workflow.read_text(encoding="utf-8").splitlines(keepends=True)
        lines = [
            line for line in lines
            if not (line.strip().startswith(f"uses: {fleet.PARENT}/.github/actions/") and line.strip().endswith(f"@{PARENT_WORKFLOW_PIN}"))
        ]
        (directory / workflow.name).write_text("".join(lines), encoding="utf-8")
    assert SETUP_UV in {f"{action}@{sha}" for action, sha, _ in fleet.check_actions(tmp_path)}


def test_parent_workflow_references_use_reviewed_rollout_commit():
    # The .vendor-sync-tools checkout is resolved at runtime (``${{ … }}``): not a pin, checked on its own.
    pins = fleet.parent_refs(ROOT, skip=(".vendor-sync-tools",))
    assert set(pins) == {PARENT_WORKFLOW_PIN}, pins
    assert fleet.parent_refs(ROOT, only=(".vendor-sync-tools",)) == ["${{ steps.parent-vendor-tools.outputs.sha }}"]


def test_vendor_locked_job_resolves_parent_main_at_runtime():
    path = ROOT / ".github/workflows/ci.yml"
    text = path.read_text(encoding="utf-8")
    assert PARENT_WORKFLOW_PIN in text
    assert "parent_vendor_tools_resolve.py" in text
    assert "GITHUB_TOKEN" in text
    assert "steps.parent-vendor-tools.outputs.sha" in text
    script = (ROOT / "scripts/parent_vendor_tools_resolve.py").read_text(encoding="utf-8")
    assert "verified_repo_ref" in script
    assert "api.github.com/repos/" not in script
    assert "ls-remote" not in script and "subprocess" not in script
    assert "638801160" in script
    assert "shell=True" not in script
    assert "4bf23ed6305293ebce6997375d2c3601ae61f1e2e0cd7a96274b982c4b3b0e40" in script
    locked = job("ci.yml", "vendor-locked")
    assert "repository: myon-bioinformatics/gh_identity" in locked
    assert "ref: 89c69ac90c525dd3adafcaa5e0f9a70cbf24a49e" in locked
    assert "path: .ci-tools/gh_identity" in locked
    assert not (ROOT / "vendor/gh_identity.py").exists()


def test_vendor_locked_job_runs_network_parent_vendor_resolve_regressions():
    path = ROOT / ".github/workflows/ci.yml"
    text = path.read_text(encoding="utf-8")
    assert "Network parent vendor tools resolve regressions" in text
    assert (
        "uv run --locked pytest -q -m network tests/test_parent_vendor_tools_resolve.py"
        in text
    )
    marker = "Network parent vendor tools resolve regressions"
    block = text.split(marker, 1)[1].split("- name:", 1)[0]
    assert "GITHUB_TOKEN: ${{ github.token }}" in block
    # The shared recreate operation checks locked bytes before and after materialization.
    locked = job("ci.yml", "vendor-locked")
    assert locked.count("vendor_sync.py recreate --manifest vendor.lock.json") == 1
    assert "vendor_sync.py check" not in locked


def test_pytest_jobs_run_through_uv_and_node_tests_stay():
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "python -m pytest" not in text
    assert text.count("uv run --locked pytest") >= 6
    assert "node --test tests/cli_args.test.cjs" in text
    dockerfile = (ROOT / "tests/docker/Dockerfile").read_text(encoding="utf-8")
    assert 'CMD ["uv", "run", "--locked", "pytest"' in dockerfile
    assert "python -m pytest" not in dockerfile


def test_no_per_tool_wrapper_and_readme_documents_the_direct_command():
    assert not (ROOT / "cli_args.cjs").exists()
    assert not (ROOT / "cli_args.d.cts").exists()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "node vendor/py_launch.cjs --env-var CLI_ARGS_PYTHON -- cli_args.py" in readme
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert pkg["engines"]["node"] == ">=26"


class OptimizedBenchmarkTests(unittest.TestCase):
    def test_wrong_trim_result_stops_without_success_json(self):
        patch = """
g['subprocess'].check_output = lambda *a, **kw: b'def trim_output(text): return "reference"'
g['cli_args'].trim_output = lambda *a, **kw: 'incorrect'
"""
        result = fleet.run_main(ROOT, "scripts/benchmark_trim_memory.py", patch, optimized=True, timeout=30)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("trim output mismatch", result.stderr)
        self.assertEqual(result.stdout, "")


class CiPythonSetupTests(unittest.TestCase):
    def test_project_and_lock_declare_python311_without_runtime_dependencies(self):
        # The runtime support floor is separate from the primary CI version.
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
        self.assertEqual(project["project"]["requires-python"], ">=3.11")
        self.assertEqual(lock["requires-python"], project["project"]["requires-python"])
        self.assertEqual(project["project"]["dependencies"], [])
        self.assertIsNot(project["tool"]["uv"].get("package"), False)
        self.assertEqual(project["tool"]["uv"]["dependency-groups"]["dev"]["requires-python"], ">=3.11")

    def test_supported_runtime_versions_keep_existing_os_coverage(self):
        self.assertFalse((ROOT / ".github/workflows/runtime-compatibility.yml").exists())
        block = job("ci.yml", "runtime")
        matrix = re.search(r"(?ms)^      matrix:\n(.*?)(?=^    steps:)", block)
        self.assertIsNotNone(matrix)
        self.assertIn('["ubuntu-latest", "windows-latest", "macos-latest"]', matrix.group(1))
        self.assertIn("runs-on: ${{ matrix.os }}", block)
        self.assertIn("fail-fast: false", block)
        self.assertNotIn("python:", matrix.group(1))
        self.assertIn('python-version: "3.15"', block)
        self.assertIn("python -B -S -m scripts.runtime_parity --verify-runtime", block)
        from scripts.runtime_parity import RUNTIME_TEST_VERSIONS
        self.assertEqual(RUNTIME_TEST_VERSIONS, ("3.11", "3.12", "3.13", "3.14", "3.15"))
        script = (ROOT / "scripts/runtime_parity.py").read_text(encoding="utf-8")
        self.assertIn('Command(("uv", "python", "install", *RUNTIME_TEST_VERSIONS))', script)
        self.assertIn("uv_python_command(version,", script)
        self.assertIn('"CLI_ARGS_EXPECT_PYTHON": version', script)

    def test_runtime_migration_preserves_schedule_and_failure_routing(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        triggers = ci.split("\njobs:\n", 1)[0]
        self.assertRegex(triggers, r'(?m)^  schedule:\n    - cron: "35 19 \* \* \*"')
        self.assertIn("if: github.event_name != 'schedule'", job("ci.yml", "changes"))
        self.assertIn("github.event_name != 'schedule'", job("ci.yml", "test"))
        self.assertIn("needs.changes.result != 'success'", job("ci.yml", "test"))
        follow = job("ci.yml", "follow-main")
        self.assertIn("if: github.event_name == 'schedule'", follow)
        self.assertIn("contents: write", follow)
        handoff = job("ci.yml", "runtime-log-handoff")
        self.assertIn("needs: [runtime, python-result-parity]", handoff)
        self.assertIn("log-only: true", handoff)
        self.assertIn("producer-failed: ${{ contains(needs.*.result, 'failure') }}", handoff)
        self.assertIn("contents: read", handoff)
        self.assertIn("actions: read", handoff)
        self.assertNotIn(": write", handoff)

    def test_selected_python_is_ready_before_any_python_or_uv_command(self):
        for workflow, jobs in JOBS.items():
            for name, version in jobs.items():
                with self.subTest(workflow=workflow, job=name):
                    fleet.workflow_job(ROOT, name, workflow, setup=SETUP_UV, inputs=(
                        'version: "latest"', f'python-version: "{version}"', "activate-environment: true", "enable-cache: true",
                        "save-cache: ${{ github.event_name == 'push' && github.ref == 'refs/heads/main' }}",  # only main writes
                        "prune-cache: true"))

    def test_compatibility_matrix_and_required_report_identities_are_preserved(self):
        block = job("ci.yml", "test")
        self.assertIn('python-version: "3.15"', block)
        self.assertNotIn("matrix:", block)
        self.assertIn("test-results/pytest-3.15.xml", block)
        self.assertFalse((ROOT / ".github/workflows/python-result-parity.yml").exists())
        parity = job("ci.yml", "python-result-parity")
        self.assertEqual(parity.count('candidate-versions: "3.12"'), 1)
        self.assertIn("Compare parser and CLI renderer together against Python 3.15", parity)
        script = (ROOT / "scripts/runtime_parity.py").read_text(encoding="utf-8")
        self.assertIn('cli_args.run_cli(cli_args.__file__, "render", "--format", "json"', script)
        self.assertIn('"rendered_stdout": rendered.stdout', script)
        match = re.search(r"expected-reports: \$\{\{ github\.event_name == 'pull_request' && '([^']+)' \|\| '([^']+)' \}\}",
                          job("ci.yml", "failure-identity"))
        self.assertIsNotNone(match)
        self.assertEqual(json.loads(match.group(2)), EXPECTED_REPORTS)
        pr_reports = json.loads(match.group(1))
        self.assertEqual(pr_reports[0], "junit-py3.15/pytest-3.15.xml")
        main_non_python_reports = {report for report in EXPECTED_REPORTS if not report.startswith("junit-py")}
        self.assertLess(set(pr_reports[1:]), main_non_python_reports)

    def test_frozen_container_baseline_and_locked_commands_are_preserved(self):
        dockerfile = (ROOT / "tests/docker/Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(dockerfile.splitlines()[0], "FROM python:3.14.0-slim-bookworm")
        self.assertIn('CMD ["uv", "run", "--locked", "pytest"', dockerfile)
        self.assertIn("uv sync --locked", dockerfile)
        # uv comes from its own image, not from pip, and the lock decides every package.
        self.assertIn("COPY --from=ghcr.io/astral-sh/uv:", dockerfile)
        self.assertNotIn("pip install", dockerfile)
        self.assertIn("python:3.14.0-slim-bookworm", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn("python -S scripts/ci_checks.py run-tests", job("ci.yml", "test"))
        ci_checks = (ROOT / "scripts/ci_checks.py").read_text(encoding="utf-8")
        self.assertIn('"uv", "run", "--locked", "pytest"', ci_checks)
        lint = job("ci.yml", "actionlint")
        self.assertIn("enforce-rfp: true", lint)
        mod = load_vendored("cli_args_ci_checks", ROOT / "scripts/ci_checks.py")
        self.assertEqual(mod.select_targets(ROOT, "true", '["test_cli_args"]'), [])
        self.assertEqual(mod.select_targets(ROOT, "false", '["test_cli_args"]'), ["tests/test_cli_args.py"])
        self.assertEqual(mod.select_targets(ROOT, "false", '["../escape"]'), [])
        self.assertEqual(mod.select_targets(ROOT, "false", '["test_missing"]'), [])
        self.assertEqual(mod.select_targets(ROOT, "false", "bad-json"), [])





class SharedFailureHandoffTests(unittest.TestCase):
    def test_all_ci_prerequisites_reach_parent_collector(self):
        with self.subTest(collector="negative-failure-identity"):
            collector = fleet.workflow_job(ROOT, "negative-failure-identity", "ci.yml")
            self.assertIn("needs: [changes, negative-evidence]", collector)
            self.assertIn("if: ${{ !cancelled() && (needs.changes.outputs.product_changed == 'true' || contains(needs.*.result, 'failure')) }}", collector)
            self.assertIn("producer-failed: ${{ contains(needs.*.result, 'failure') }}", collector)
            self.assertIn("reusable-junit-identity.yml@main", collector)
            self.assertIn("contents: read", collector)
            self.assertIn("actions: read", collector)
            self.assertNotIn(": write", collector)
        with self.subTest(collector="failure-identity"):
            collector = fleet.workflow_job(ROOT, "failure-identity", "ci.yml")
            self.assertIn("needs: [changes, vendor-locked, test, node-runtime, docker-integration, portability, actionlint]", collector)
            self.assertIn("if: ${{ !cancelled() && (needs.changes.outputs.product_changed == 'true' || contains(needs.*.result, 'failure')) }}", collector)
            self.assertIn("producer-failed: ${{ contains(needs.*.result, 'failure') }}", collector)
            self.assertIn("reusable-junit-identity.yml@main", collector)
            self.assertIn("contents: read", collector)
            self.assertIn("actions: read", collector)
            self.assertNotIn(": write", collector)


if __name__ == "__main__":
    unittest.main()


# 🧰 Scripts: 📝 each one describes itself and ⌨️ one that reads sys.argv declares its arguments (argparse /
# cli_args). Read with ast, never run; the portfolio's script catalog reads the same facts.

class ScriptsDescribeThemselves(unittest.TestCase):
    def test_every_script_has_a_description_and_declared_arguments(self):
        fleet.check_scripts(fleet.repo_root(__file__))

    def test_pull_request_ci_stays_quick(self):
        # ⏱ push limited to branches, superseded PR runs cancelled, every job timed (fleet_check.check_ci)
        fleet.check_ci(fleet.repo_root(__file__))

    def test_root_scripts_import_only_the_standard_library(self):
        root = fleet.repo_root(__file__)
        for path in sorted(root.glob("*.py")):
            if path.name != "conftest.py":
                fleet.check_imports(root, path.name)

    def test_no_top_level_vendor_package_imports(self):
        # 📦 vendored modules load by path under a repo-unique name (cli_args README: Loading a vendored copy)
        self.assertEqual(fleet.check_no_vendor_package_imports(ROOT), [])
