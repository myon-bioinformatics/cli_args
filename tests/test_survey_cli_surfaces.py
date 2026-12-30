"""Executable contract for scripts/survey_cli_surfaces.py (the cross-repo CLI survey)."""
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "survey_cli_surfaces.py"
survey_module = runpy.run_path(str(SCRIPT), run_name="survey_cli_surfaces")

CLI_WITH_FORMAT = '''
import argparse
parser = argparse.ArgumentParser()
parser.add_argument("--format", choices=("text", "json"), default="text", help="output")
parser.add_argument("--output", help="file")
parser.add_argument("--timeout", type=float)
sub = parser.add_subparsers(dest="cmd")
sub.add_parser("status")
args = parser.parse_args()
raise SystemExit(2)
'''
CLI_WITH_JSON = '''
from argparse import ArgumentParser
p = ArgumentParser()
p.add_argument("--json", action="store_true")
p.add_argument("--out", "-o")
p.add_argument("--root", help="repository root")
def main():
    return 0
sys_exit = main
'''
NOT_A_CLI = "import json\nprint(json.dumps({}))\n"
WORKFLOW = """
jobs:
  test:
    steps:
      - run: uv run --locked pytest -q
      - run: node --test tests/x.test.cjs
      - run: echo not a test command
"""


def _make_clones(tmp_path: Path) -> Path:
    clones = tmp_path / "clones"
    alpha = clones / "alpha"
    (alpha / ".git").mkdir(parents=True)
    (alpha / "alpha.py").write_text(CLI_WITH_FORMAT, encoding="utf-8")
    (alpha / "lib.py").write_text(NOT_A_CLI, encoding="utf-8")
    (alpha / "vendor").mkdir()
    (alpha / "vendor" / "copied.py").write_text(CLI_WITH_JSON, encoding="utf-8")
    (alpha / ".github" / "workflows").mkdir(parents=True)
    (alpha / ".github" / "workflows" / "ci.yml").write_text(WORKFLOW, encoding="utf-8")
    beta = clones / "beta"
    (beta / ".git").mkdir(parents=True)
    (beta / "scripts").mkdir()
    (beta / "scripts" / "tool.py").write_text(CLI_WITH_JSON, encoding="utf-8")
    (beta / "broken.py").write_text("def (:\n", encoding="utf-8")
    (clones / "not-a-repo").mkdir()
    (clones / "not-a-repo" / "x.py").write_text(CLI_WITH_JSON, encoding="utf-8")
    return clones


def test_survey_counts_options_help_and_ci_commands(tmp_path):
    report = survey_module["survey"](_make_clones(tmp_path))
    assert report["schema"] == "cli-surface-survey/1"
    assert sorted(report["repos"]) == ["alpha", "beta"]  # vendor/ and non-repos are skipped
    alpha = report["repos"]["alpha"]
    assert [c["file"] for c in alpha["clis"]] == ["alpha.py"]
    cli = alpha["clis"][0]
    assert cli["long_options"] == ["--format", "--output", "--timeout"]
    assert cli["options_without_help"] == ["--timeout"]
    assert cli["format_choices"] == ["text", "json"]
    assert cli["subcommands"] == ["status"] and cli["exit_codes"] == [2]
    assert alpha["ci_test_commands"] == ["ci.yml: node --test tests/x.test.cjs", "ci.yml: uv run --locked pytest -q"]
    beta = report["repos"]["beta"]["clis"]
    assert [c["file"] for c in beta] == ["scripts/tool.py"]
    assert beta[0]["options_without_help"] == ["--json", "--out"]
    assert beta[0]["exit_codes"] == [0]
    summary = report["summary"]
    assert (summary["repositories"], summary["cli_files"]) == (2, 2)
    assert summary["shared_options"] == {"--format": 1, "--json": 1, "--output": 1, "--out": 1,
                                         "--timeout": 1, "--dry-run": 0, "--root": 1}
    assert summary["format_choices"] == {"text|json": 1}
    assert summary["exit_codes"] == {"0": 1, "2": 1}
    assert summary["vocabulary"][0] == {"option": "--format", "files": 1, "repos": 1, "files_without_help": 0}
    text = survey_module["render_text"](report, top=3)
    assert "repositories: 2  cli files: 2" in text and text.count("\n") > 8


def test_survey_counts_parser_subclasses_and_the_shared_helper(tmp_path):
    repo = tmp_path / "clones" / "gamma"
    (repo / ".git").mkdir(parents=True)
    (repo / "subclass.py").write_text(
        "import argparse\nclass _AgentArgumentParser(argparse.ArgumentParser):\n    pass\n"
        "parser = _AgentArgumentParser()\nparser.add_argument('--strict', help='fail on findings')\n",
        encoding="utf-8")
    (repo / "shared.py").write_text(
        "from cli_args import make_parser\nparser = make_parser(description='x')\nparser.add_argument('--limit')\n",
        encoding="utf-8")
    clis = {c["file"]: c for c in survey_module["survey"](tmp_path / "clones")["repos"]["gamma"]["clis"]}
    assert sorted(clis) == ["shared.py", "subclass.py"]
    assert clis["subclass.py"]["parsers"] == 1 and clis["subclass.py"]["options_without_help"] == []
    assert clis["shared.py"]["parsers"] == 1 and clis["shared.py"]["options_without_help"] == ["--limit"]


@pytest.mark.parametrize("first_format,expected", [
    ("choices=get_choices()", None),
    ("choices=('json', 'text')", ["json", "text"]),
    ("choices=[]", []),
])
def test_option_aggregation_preserves_first_format_and_help_union(tmp_path, first_format, expected):
    path = tmp_path / "tool.py"
    path.write_text(
        "import argparse\np = argparse.ArgumentParser()\n"
        "p.add_argument('--format', " + first_format + ", help='first')\n"
        "p.add_argument('--format', choices=['ignored'])\n"
        "p.add_argument('--alias', '-a', help='yes')\n"
        "p.add_argument('--alias', '--second')\n"
        "p.add_argument('positional', choices=('unused',))\n"
        "p.add_argument('--helped', help=None)\n",
        encoding="utf-8",
    )
    report = survey_module["scan_cli_file"](path, tmp_path)
    assert report["long_options"] == ["--alias", "--format", "--helped", "--second"]
    assert report["options_without_help"] == ["--alias", "--format", "--second"]
    assert report["format_choices"] == expected


def test_cli_uses_the_shared_contract(tmp_path):
    clones = _make_clones(tmp_path)
    out = tmp_path / "survey.json"
    run = subprocess.run([sys.executable, "-S", str(SCRIPT), str(clones), "--json", "--output", str(out)],
                         cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, "", "")
    assert json.loads(out.read_text(encoding="utf-8"))["summary"]["cli_files"] == 2
    usage = subprocess.run([sys.executable, "-S", str(SCRIPT), str(clones), "--format=json", "--top", "x"],
                           cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert usage.returncode == 2 and usage.stdout == ""
    assert json.loads(usage.stderr) == {"ok": False, "error": "usage", "exit_code": 2,
                                        "message": "argument --top: invalid int value: 'x'"}
    missing = subprocess.run([sys.executable, "-S", str(SCRIPT), str(tmp_path / "nope"), "--json"],
                             cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert missing.returncode == 1 and json.loads(missing.stderr)["error"] == "io_error"
    text_usage = subprocess.run([sys.executable, "-S", str(SCRIPT), str(clones), "--top", "-1"],
                                cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert text_usage.returncode == 2 and text_usage.stderr.startswith("usage: survey_cli_surfaces.py")


@pytest.mark.parametrize("flag", ["--format", "--json", "--output", "--top"])
def test_every_flag_has_help(flag):
    run = subprocess.run([sys.executable, "-S", str(SCRIPT), "--help"], cwd=ROOT,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and flag in run.stdout and "exit 0: report written" in run.stdout

def test_discovery_uses_xprobe_and_skips_non_regular_files(tmp_path):
    clones = _make_clones(tmp_path)
    repo = clones / "alpha"
    (repo / ".hidden").mkdir()
    (repo / ".hidden" / "tool.py").write_text(CLI_WITH_FORMAT, encoding="utf-8")
    (repo / ".hidden.py").write_text(CLI_WITH_FORMAT, encoding="utf-8")
    paths = [p.relative_to(repo).as_posix() for p in survey_module["_python_files"](repo)]
    assert paths == [".hidden.py", "alpha.py", "lib.py"]
    try:
        (repo / "alias.py").symlink_to(repo / "alpha.py")
    except OSError:
        pass  # Windows may deny symlink creation.
    else:
        assert "alias.py" not in [p.name for p in survey_module["_python_files"](repo)]
    assert "cli_args_survey_xprobe" in sys.modules


def test_incomplete_discovery_is_not_reported_as_complete(tmp_path, monkeypatch):
    repo = _make_clones(tmp_path) / "alpha"
    list(survey_module["_python_files"](repo))
    module = sys.modules["cli_args_survey_xprobe"]
    for report in (
        {"files": [], "truncated": True, "errors": []},
        {"files": [], "truncated": False, "errors": [{"path": "blocked", "reason": "PermissionError"}]},
    ):
        monkeypatch.setattr(module, "discover_files", lambda *a, **k: report)
        with pytest.raises(OSError, match="incomplete Python file discovery"):
            list(survey_module["_python_files"](repo))


@pytest.mark.parametrize("pattern", ["{}({})", "{} ({})", "{}\\\n({})", "({})({})"])
@pytest.mark.parametrize("callee,arguments,parsers,subcommands", [
    ("make_parser", "description='x'", 1, []),
    ("sub.add_parser", "'status'", 0, ["status"]),
])
def test_parser_call_spacing_preserves_surface(tmp_path, pattern, callee, arguments, parsers, subcommands):
    path = tmp_path / "tool.py"
    path.write_text(pattern.format(callee, arguments) + "\n", encoding="utf-8")
    report = survey_module["scan_cli_file"](path, tmp_path)
    assert report is not None
    assert report["parsers"] == parsers
    assert report["subcommands"] == subcommands


def test_parser_name_prefilter_is_not_evidence_of_a_call(tmp_path):
    path = tmp_path / "tool.py"
    path.write_text("# add_parser make_parser ArgumentParser\nname = 'make_parser'\n", encoding="utf-8")
    assert survey_module["scan_cli_file"](path, tmp_path) is None


@pytest.mark.parametrize("callee,expected_parsers,expected_subcommands", [
    ("ArgumentParser", 1, []),
    ("make_parser", 1, []),
    ("add_parser", 0, ["status"]),
])
@pytest.mark.parametrize("encoding,wide", [
    ("utf-8", False), ("utf-8", True),
    ("utf-8-sig", False), ("utf-8-sig", True),
    ("latin-1", False),
])
def test_parser_source_encoding_and_identifier_normalization(
        tmp_path, callee, expected_parsers, expected_subcommands, encoding, wide):
    path = tmp_path / "tool.py"
    name = "".join(chr(ord(c) + 0xFEE0) if c.isascii() and c.isalnum() else c
                   for c in callee) if wide else callee
    cookie = "# coding: latin-1\n" if encoding == "latin-1" else ""
    source = cookie + f"# café\n{name}('status')\n"
    raw = source.encode(encoding)
    compile(raw, str(path), "exec")  # Valid Python, independent of the survey.
    path.write_bytes(raw)
    report = survey_module["scan_cli_file"](path, tmp_path)
    assert report is not None
    assert report["parsers"] == expected_parsers
    assert report["subcommands"] == expected_subcommands
    assert path.read_bytes() == raw


@pytest.mark.parametrize("raw", [
    b"# coding: nonexistent\nmake_parser()\n",
    b"\xef\xbb\xbf# coding: latin-1\nmake_parser()\n",
    b"# coding: utf-8\n\xff\n",
])
def test_invalid_source_encoding_is_not_a_cli_surface(tmp_path, raw):
    path = tmp_path / "bad.py"
    path.write_bytes(raw)
    assert survey_module["scan_cli_file"](path, tmp_path) is None
    assert path.read_bytes() == raw


def test_unicode_prefilter_does_not_change_literals_or_invent_calls(tmp_path):
    path = tmp_path / "tool.py"
    path.write_text("name = 'ｍａｋｅ＿ｐａｒｓｅｒ'\n", encoding="utf-8")
    assert survey_module["scan_cli_file"](path, tmp_path) is None
    path.write_text("ｍａｋｅ_ｐａｒｓｅｒ()\np.add_argument('--ｏｕｔ')\n", encoding="utf-8")
    report = survey_module["scan_cli_file"](path, tmp_path)
    assert report["long_options"] == ["--ｏｕｔ"]
