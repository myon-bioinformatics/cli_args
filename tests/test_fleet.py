"""Fleet contracts through the parent's shared checks (vendor/fleet_check.py): locks, pins, CI setup, benchmark."""
import json, re, tomllib, unittest

import sys
from pathlib import Path


from cli_args import load_vendored, suite_paths


REPO_ROOT = Path(__file__).resolve().parents[1]


fleet = load_vendored("cli_args_fleet_check", REPO_ROOT / "vendor/fleet_check.py")

ROOT = fleet.repo_root(__file__)
PARENT_WORKFLOW_PIN = "main"  # 🔁 own sources follow main (2026-11-28)
ACCEPTED = {
    "vendor/fleet_check.py",
    "vendor/py_launch.cjs"
}  # 🔁 locked destinations; they follow main
SETUP_UV = "astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951"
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
    "junit-docker-integration/docker-integration.xml",
    "junit-container-real/container-real.xml",
    "junit-core-windows/core-windows.xml"
]
DAILY_MAC_REPORTS = [
    "junit-node-macos-latest-26/node-macos-latest-26.xml",
    "junit-node-macos-latest-latest/node-macos-latest-latest.xml",
    "junit-core-macos/core-macos.xml"
]
PR_REPORTS = [
    "junit-py3.15/pytest-3.15.xml",
    "junit-node-ubuntu-latest-26/node-ubuntu-latest-26.xml",
    "junit-core-windows/core-windows.xml"
]



def job(workflow, name):
    return fleet.workflow_job(ROOT, name, workflow)


def test_vendor_lock_matches_checked_in_bytes():
    # Every parent row is listed, so a new or renamed vendored file has to be reviewed here.
    sources = {where: (fleet.PARENT, "tools/" + where.rpartition("/")[2]) for where in ACCEPTED}
    sources["vendor/myon-bioinformatics-LICENSE"] = (fleet.PARENT, "LICENSE")
    sources["AGENTS.md"] = (fleet.PARENT, "templates/agents/cli_args.md")  # 📜 the parent's canonical template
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
    assert "parent_vendor_tools_resolve.py" not in text
    assert "GITHUB_TOKEN" in text
    assert "steps.parent-vendor-tools.outputs.sha" in text
    locked = job("ci.yml", "vendor-locked")
    assert "repository: myon-bioinformatics/gh_identity" in locked
    assert "ref: main" in locked
    assert "path: .ci-tools/gh_identity" in locked
    assert ".ci-tools/gh_identity/gh_identity.py repo-identity myon-bioinformatics/myon-bioinformatics" in locked
    assert "--expected-id 638801160 --expected-branch main --head-only --transport urllib --github-output" in locked
    # The shared recreate operation checks locked bytes before and after materialization.
    assert locked.count("vendor_sync.py recreate --manifest vendor.lock.json") == 1
    assert "vendor_sync.py check" not in locked


def test_pytest_jobs_run_through_uv_and_node_tests_stay():
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "python -m pytest" not in text
    assert text.count("uv run --locked pytest") >= 5
    assert "node --test tests/cli_args.test.cjs" in text
    dockerfile = (ROOT / "tests/docker/Dockerfile").read_text(encoding="utf-8")
    assert 'CMD ["uv", "run", "--locked", "pytest"' in dockerfile
    assert "python -m pytest" not in dockerfile


def test_no_per_tool_wrapper_and_readme_documents_the_direct_command():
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
    def test_project_and_lock_declare_python312_without_runtime_dependencies(self):
        # The runtime support floor is separate from the primary CI version.
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
        self.assertEqual(project["project"]["requires-python"], ">=3.12")
        self.assertEqual(lock["requires-python"], project["project"]["requires-python"])
        self.assertEqual(project["project"]["dependencies"], [])

    def test_supported_runtime_versions_keep_existing_os_coverage(self):
        block = job("ci.yml", "runtime")
        matrix = re.search(r"(?ms)^      matrix:\n(.*?)(?=^    steps:)", block)
        self.assertIsNotNone(matrix)
        self.assertIn("os: ${{ github.event_name == 'pull_request' && fromJSON('[\"ubuntu-latest\"]') || (github.event_name == 'schedule' && github.event.schedule == '35 19 * * *') && fromJSON('[\"ubuntu-latest\", \"windows-latest\", \"macos-latest\"]') || fromJSON('[\"ubuntu-latest\", \"windows-latest\"]') }}", matrix.group(1))
        self.assertIn("runs-on: ${{ matrix.os }}", block)
        self.assertIn("fail-fast: false", block)
        self.assertNotIn("python:", matrix.group(1))
        self.assertIn('python-version: "3.15"', block)
        self.assertIn("python -B -S -m scripts.runtime_parity --verify-runtime", block)
        from scripts.runtime_parity import RUNTIME_TEST_VERSIONS
        self.assertEqual(RUNTIME_TEST_VERSIONS, ("3.12", "3.13", "3.14", "3.15"))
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

    def test_portability_runs_bridge_only_when_the_node_matrix_omits_its_runners(self):
        core = job("ci.yml", "portability")
        node = job("ci.yml", "node-runtime")
        for block in (core, node):
            self.assertIn("needs: changes", block)
            self.assertIn("if: ${{ !cancelled() && (needs.changes.outputs.product_changed == 'true' || (github.event_name == 'schedule' && github.event.schedule == '35 19 * * *')) }}", block)
            self.assertEqual(block.count("tests/test_node_bridge.py"), 1)
            self.assertEqual(block.count("node --test tests/cli_args.test.cjs"), 1)
        self.assertIn("os: ${{ github.event_name == 'pull_request' && fromJSON('[\"ubuntu-latest\"]') || (github.event_name == 'schedule' && github.event.schedule == '35 19 * * *') && fromJSON('[\"macos-latest\"]') || fromJSON('[\"ubuntu-latest\", \"windows-latest\"]') }}", node)
        self.assertIn("include: ${{ (github.event_name == 'schedule' && github.event.schedule == '35 19 * * *') && fromJSON('[{\"os\":\"macos\",\"runner\":\"macos-latest\"}]') || fromJSON('[{\"os\":\"windows\",\"runner\":\"windows-latest\"}]') }}", core)
        self.assertIn("""node: ${{ github.event_name == 'pull_request' && fromJSON('["26"]') || fromJSON('["26", "latest"]') }}""", node)
        self.assertIn("${{ github.event_name == 'pull_request' && 'tests/test_node_bridge.py' || '' }}", core)
        self.assertRegex(core, r"actions/setup-node@[^\n]+\n +if: github.event_name == 'pull_request'")
        self.assertIn("node --test tests/cli_args.test.cjs\n        if: github.event_name == 'pull_request'", core)
        self.assertIn("tests/test_cli_args.py tests/test_cli_args_main.py tests/test_stdlib_surfaces.py tests/test_option_suggestions.py", core)
        self.assertIn("--junitxml=test-results/core-${{ matrix.os }}.xml", core)

    def test_compatibility_matrix_and_required_report_identities_are_preserved(self):
        block = job("ci.yml", "test")
        self.assertIn('python-version: "3.15"', block)
        self.assertNotIn("matrix:", block)
        self.assertIn("test-results/pytest-3.15.xml", block)
        parity = job("ci.yml", "python-result-parity")
        self.assertEqual(parity.count('candidate-versions: "3.12"'), 1)
        self.assertIn("Compare parser and CLI renderer together against Python 3.15", parity)
        script = (ROOT / "scripts/runtime_parity.py").read_text(encoding="utf-8")
        self.assertIn('cli_args.run_cli(cli_args.__file__, "render", "--format", "json"', script)
        self.assertIn('"rendered_stdout": rendered.stdout', script)
        collector = job("ci.yml", "failure-identity")
        self.assertIn("github.event.schedule == '35 19 * * *'", collector)
        reports = re.search(r"(?m)^      expected-reports: (.+)$", collector)
        self.assertIsNotNone(reports)
        values = [json.loads(value) for value in re.findall(r"'(\[[^']+\])'", reports.group(1))]
        self.assertEqual(values, [PR_REPORTS, DAILY_MAC_REPORTS, EXPECTED_REPORTS])
        self.assertFalse(set(DAILY_MAC_REPORTS) & set(EXPECTED_REPORTS))
        self.assertLess(set(PR_REPORTS), set(EXPECTED_REPORTS))
        self.assertIn("producer-failed: ${{ contains(needs.*.result, 'failure') }}", collector)

    def test_frozen_container_baseline_and_locked_commands_are_preserved(self):
        dockerfile = (ROOT / "tests/docker/Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(dockerfile.splitlines()[0], "FROM python:3.14.0-slim-bookworm")
        self.assertIn('CMD ["uv", "run", "--locked", "pytest"', dockerfile)
        self.assertIn("uv sync --locked", dockerfile)
        # uv comes from its own image, not from pip, and the lock decides every package.
        self.assertIn("COPY --from=ghcr.io/astral-sh/uv:", dockerfile)
        self.assertNotIn("pip install", dockerfile)
        self.assertIn("python:3.14.0-slim-bookworm", (ROOT / "README.md").read_text(encoding="utf-8"))
        lane = job("ci.yml", "test")
        self.assertIn("uv run --locked --python 3.15 python -S build/nagoyaction/nagoyaction.py localci pytest --lane main --junitxml test-results/pytest-3.15.xml", lane)
        self.assertIn('UV_PYTHON: "3.15"', lane)
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["nagoyaction"]["pytest"]
        self.assertEqual(config, {"pattern": "tests/{}.py", "marker": "not network", "summary": True, "tb": "short"})
        lint = job("ci.yml", "actionlint")
        self.assertIn("enforce-rfp: true", lint)
        self.assertEqual(suite_paths(ROOT, "true", '["test_cli_args"]'), [])
        self.assertEqual(suite_paths(ROOT, "false", '["test_cli_args"]'), ["tests/test_cli_args.py"])
        self.assertEqual(suite_paths(ROOT, "false", '["cli_args", "fleet"]', "tests/test_{}.py"),
                         ["tests/test_cli_args.py", "tests/test_fleet.py"])
        for bad in ('["../escape"]', '["test_missing"]', '[]', '"test_cli_args"', "bad-json", None):
            self.assertEqual(suite_paths(ROOT, "false", bad), [])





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
            self.assertIn("if: ${{ !cancelled() && (needs.changes.outputs.product_changed == 'true' || (github.event_name == 'schedule' && github.event.schedule == '35 19 * * *') || contains(needs.*.result, 'failure')) }}", collector)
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
