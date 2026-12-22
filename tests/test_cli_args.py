import argparse, io, json, subprocess, sys
from pathlib import Path

import pytest

from cli_args import (EXIT_FAILURE, EXIT_OK, EXIT_PARTIAL, EXIT_USAGE, Argument, Command,
                      CommandResult, add_execution_arguments, add_nudge_arguments, add_output_arguments,
                      add_selection_arguments, build_env, int_range, make_parser, named_path, parse_args, pytest_command,
                      render_output, require_when, requested_format, run_command, select_keys,
                      write_error, write_output)

ROOT = Path(__file__).resolve().parents[1]


def test_public_collection_boundaries_reject_scalar_or_unordered_inputs():
    with pytest.raises(TypeError):
        Argument("--mode")
    with pytest.raises(ValueError):
        Argument(())
    with pytest.raises(TypeError):
        parse_args([], "--mode a")
    with pytest.raises(TypeError):
        parse_args([], {"--mode", "a"})
    parser = make_parser()
    with pytest.raises(TypeError):
        require_when(parser, argparse.Namespace(output=None), when=True, required="output")
    with pytest.raises(TypeError):
        require_when(parser, argparse.Namespace(output=None), when=True,
                     required=(name for name in ["output"]))


def test_native_arguments_and_boolean():
    specs = [Argument(("--mode",), {"choices": ("a", "b"), "required": True}),
             Argument(("--enabled",), {"action": argparse.BooleanOptionalAction}),
             Argument(("paths",), {"nargs": "+"})]
    args = parse_args(specs, ["--mode", "a", "--no-enabled", "a.py", "日本 語.py"])
    assert (args.mode, args.enabled, args.paths) == ("a", False, ["a.py", "日本 語.py"])


@pytest.mark.parametrize("argv", [[], ["--mode", "bad"], ["--mo", "a"]])
def test_native_errors(argv, capsys):
    with pytest.raises(SystemExit) as exc:
        parse_args([Argument(("--mode",), {"required": True, "choices": ("a", "b")})], argv)
    assert exc.value.code == 2
    assert "error:" in capsys.readouterr().err


def test_conditional_required_and_exclusive():
    parser = make_parser()
    parser.add_argument("--output")
    args = parser.parse_args([])
    require_when(parser, args, when=False, required=["output"])
    with pytest.raises(SystemExit):
        require_when(parser, args, when=True, required=["output"])
    require_when(parser, argparse.Namespace(enabled=False, count=0),
                 when=True, required=["enabled", "count"])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--quiet", action="store_true")
    group.add_argument("--verbose", action="store_true")
    with pytest.raises(SystemExit):
        parser.parse_args(["--quiet", "--verbose"])


def test_named_path_preserves_repeated_names_order_and_path_contents():
    args = parse_args([Argument(("--graph",), {"type": named_path, "action": "append"})],
                      ["--graph", " audit = 入力 資料/a=b.json ", "--graph=audit=-"])
    assert args.graph == [("audit", Path("入力 資料/a=b.json")), ("audit", Path("-"))]


@pytest.mark.parametrize("value", ["graph.json", " =file", "audit=  ", ""])
def test_named_path_reports_option_and_expected_form(value, capsys):
    parser = make_parser()
    parser.add_argument("--snapshot", type=named_path)
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["--snapshot", value])
    assert exc.value.code == EXIT_USAGE
    error = capsys.readouterr().err
    assert "--snapshot" in error and "NAME=PATH" in error


def test_integer_bounds_are_optional_and_inclusive():
    parse = int_range(minimum=-2, maximum=0)
    assert [parse("-2"), parse("-1"), parse("0")] == [-2, -1, 0]
    assert int_range(minimum=1)("100") == 100
    assert int_range(maximum=0)("-100") == -100
    assert int_range(minimum=0, maximum=0)("0") == 0


@pytest.mark.parametrize(("value", "message"), [
    ("-3", "at least -2"), ("1", "at most 0"), ("1.5", "expected an integer"),
])
def test_integer_range_reports_usage_errors(value, message, capsys):
    with pytest.raises(SystemExit) as exc:
        parse_args([Argument(("--count",), {"type": int_range(minimum=-2, maximum=0)})],
                   ["--count", value])
    assert exc.value.code == EXIT_USAGE
    assert message in capsys.readouterr().err


def test_integer_range_rejects_invalid_bounds_at_definition_time():
    with pytest.raises(ValueError):
        int_range(minimum=1, maximum=0)
    with pytest.raises(TypeError):
        int_range(minimum=False)
    with pytest.raises(TypeError):
        int_range(maximum=1.5)


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "bad"])
def test_timeout_parse_rejects(value):
    parser = make_parser()
    add_execution_arguments(parser)
    with pytest.raises(SystemExit):
        parser.parse_args(["--timeout", value])


def test_shared_options(tmp_path):
    parser = make_parser()
    add_execution_arguments(parser)
    add_output_arguments(parser)
    args = parser.parse_args(["--format", "json", "--output", str(tmp_path / "a.json"),
                              "--cwd", str(tmp_path), "--timeout", "1.5", "--dry-run"])
    assert (args.format, args.cwd, args.timeout, args.dry_run) == ("json", tmp_path, 1.5, True)


def test_json_flag_is_sugar_for_format_json():
    parser = make_parser()
    add_output_arguments(parser, json_flag=True)
    assert parser.parse_args([]).format == "text"
    assert parser.parse_args(["--json"]).format == "json"
    assert parser.parse_args(["--json", "--format", "text"]).format == "text"
    assert "--json" in parser.format_help() and "shorthand for --format json" in parser.format_help()
    plain = make_parser()
    add_output_arguments(plain)
    with pytest.raises(SystemExit):
        plain.parse_args(["--json"])
    with pytest.raises(TypeError, match="json_flag must be bool"):
        add_output_arguments(make_parser(), json_flag=1)


def test_selection_arguments_parse_and_select():
    parser = make_parser()
    add_selection_arguments(parser)
    args = parser.parse_args(["--case", "html:basic*", "--case", "html:table",
                              "--exclude", "table", "--list"])
    assert args.case == ["html:basic*", "html:table"] and args.exclude == ["table"]
    assert args.list is True
    keys = ["html:basic_blocks", "html:table", "md:basic_notes"]
    assert select_keys(keys, args.case or ("*",), args.exclude or ()) == ["html:basic_blocks"]
    unfiltered = parser.parse_args([])
    assert unfiltered.case is None and unfiltered.list is False
    assert select_keys(keys, unfiltered.case or ("*",)) == keys


def test_selection_arguments_can_be_renamed_or_unlisted():
    parser = make_parser()
    add_selection_arguments(parser, option="--target", list_option=None)
    args = parser.parse_args(["--target", "a*"])
    assert args.target == ["a*"]
    with pytest.raises(SystemExit):
        parser.parse_args(["--list"])


def test_select_keys_matches_whole_key_or_id_suffix():
    keys = ["html:basic_blocks", "html:table", "md:table"]
    assert select_keys(keys) == keys
    assert select_keys(keys, ("basic*",)) == ["html:basic_blocks"]
    assert select_keys(keys, ("html:*",), ("html:table",)) == ["html:basic_blocks"]
    assert select_keys(keys, ("table",)) == ["html:table", "md:table"]


def test_select_keys_rejects_duplicates_empty_results_and_scalar_rules():
    with pytest.raises(ValueError, match="duplicate"):
        select_keys(["a", "a"])
    with pytest.raises(ValueError, match="no keys selected"):
        select_keys(["a"], ("missing*",))
    with pytest.raises(ValueError, match="nonempty"):
        select_keys(["a"], ("",))
    with pytest.raises(TypeError):
        select_keys(["a"], "a*")
    with pytest.raises(TypeError):
        select_keys(["a"], {"a*"})


def test_exit_vocabulary_is_fixed():
    assert (EXIT_OK, EXIT_FAILURE, EXIT_USAGE, EXIT_PARTIAL) == (0, 1, 2, 3)


@pytest.mark.parametrize("argv, expected", [
    ([], "text"),
    (["--format", "json"], "json"),
    (["--format=json"], "json"),
    (["--format", "json", "--format", "text"], "text"),
    (["--format=json", "--format"], "text"),
    (["--", "--format", "json"], "text"),
    (["--format", "yaml"], "text"),
    (["--format", "json", "--", "--format", "text"], "json"),
])
def test_requested_format_scans_raw_argv(argv, expected):
    assert requested_format(argv) == expected
    # A value outside ``choices`` falls back to ``default`` (argparse still rejects it later).
    assert requested_format(argv, default="markdown", choices=("markdown", "json")) == (
        "json" if expected == "json" else "markdown")


def test_requested_format_defaults_to_sys_argv_and_rejects_scalars(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["tool", "--format=json"])
    assert requested_format() == "json"
    with pytest.raises(TypeError):
        requested_format("--format json")


def test_write_error_text_and_json_records():
    text = io.StringIO()
    assert write_error("bad value", stream=text) == EXIT_USAGE
    assert text.getvalue() == "error: usage: bad value\n"
    out = io.StringIO()
    code = write_error("boom\nsecond line", error="io_error", exit_code=EXIT_FAILURE, format="json",
                       stream=out, extra={"path": "日本語.txt", "error": "shadowed", "schema": 1})
    assert code == EXIT_FAILURE
    lines = out.getvalue().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {"error": "io_error", "exit_code": 1, "message": "boom second line",
                                    "ok": False, "path": "日本語.txt", "schema": 1}
    assert lines[0].startswith('{"error":')  # sorted keys: stable for log diffing
    partial = io.StringIO()
    assert write_error("3 of 5 observed", error="partial", exit_code=EXIT_PARTIAL, format="json",
                       stream=partial) == EXIT_PARTIAL


@pytest.mark.parametrize("kwargs, error", [
    ({"format": "yaml"}, ValueError),
    ({"exit_code": "2"}, TypeError),
    ({"exit_code": True}, TypeError),
    ({"error": "Usage Error"}, ValueError),
    ({"error": ""}, ValueError),
])
def test_write_error_rejections(kwargs, error):
    with pytest.raises(error):
        write_error("x", stream=io.StringIO(), **kwargs)


def test_command_order_and_values():
    base = Command(("tool",))
    assert Command(["tool", "status"]).argv == ("tool", "status")
    command = (base.flag("-q").flag("-v", False).option("--empty", "")
               .option("--absent", None).option("--pattern", "-x", attached=True)
               .repeated("-H", ["A: b", "C: d"]).multiple("--files", ["a", "b"]))
    assert base.argv == ("tool",)
    assert command.argv == ("tool", "-q", "--empty", "", "--pattern=-x",
                            "-H", "A: b", "-H", "C: d", "--files", "a", "b")
    assert base.multiple("--files", []).argv == base.argv
    assert base.passthrough(["-file"]).argv == ("tool", "-file")
    assert base.passthrough(["-file"], separator=True).argv == ("tool", "--", "-file")


@pytest.mark.parametrize("argv,error", [((), ValueError), (("",), ValueError),
                                       (("tool", "a\0b"), ValueError), (("tool", 2), TypeError),
                                       ("git status", TypeError), (Path("git"), TypeError)])
def test_bad_argv(argv, error):
    with pytest.raises(error):
        Command(argv)


def test_bool_not_truthy_string():
    with pytest.raises(TypeError):
        Command(("tool",)).flag("-q", "false")


def test_sequence_apis_reject_scalar_unordered_and_streaming_inputs(tmp_path):
    command = Command(("tool",))
    with pytest.raises(TypeError):
        command.repeated("-H", "abc")
    with pytest.raises(TypeError):
        command.multiple("--files", "abc")
    with pytest.raises(TypeError):
        command.passthrough("abc")
    with pytest.raises(TypeError):
        command.multiple("--files", tmp_path / "abc")
    with pytest.raises(TypeError):
        pytest_command("tests")
    with pytest.raises(TypeError):
        pytest_command(extra="-q")
    for values in ({"b", "a"}, {"a": "b"}, (value for value in ["a", "b"])):
        with pytest.raises(TypeError):
            command.repeated("-H", values)
        with pytest.raises(TypeError):
            command.multiple("--files", values)
        with pytest.raises(TypeError):
            command.passthrough(values)
    with pytest.raises(TypeError):
        pytest_command(paths={"a", "b"})
    with pytest.raises(TypeError):
        pytest_command(extra=(value for value in ["-q"]))


def test_actual_argv_roundtrip_without_shell(tmp_path):
    sentinel = tmp_path / "should-not-exist"
    values = ["", "日本 語", "a b", "-x", "quote'\"", "$(touch " + str(sentinel) + ")", "; echo bad"]
    result = run_command(Command((sys.executable, "-S", "-c",
                                  "import json,sys; print(json.dumps(sys.argv[1:]))"))
                         .passthrough(values))
    assert result.returncode == 0
    assert json.loads(result.stdout) == values
    assert not sentinel.exists()


def test_failure_stderr_cwd_env(tmp_path):
    result = run_command(Command((sys.executable, "-S", "-c",
        "import os,sys; print(os.getcwd()); print(os.environ['CLI_TEST']); "
        "print('failure',file=sys.stderr); sys.exit(7)")), cwd=tmp_path, env={"CLI_TEST": "yes"})
    assert result.returncode == 7
    assert result.stdout.splitlines() == [str(tmp_path), "yes"]
    assert result.stderr.splitlines() == ["failure"]


def test_timeout_partial_output():
    result = run_command(Command((sys.executable, "-S", "-c",
        "import time; print('started',flush=True); time.sleep(30)")), timeout=1)
    assert result.timed_out and result.executed
    assert result.returncode is None and "started" in result.stdout


def test_run_command_rejects_non_bool_dry_run_without_executing(tmp_path):
    marker = tmp_path / "ran.txt"
    script = tmp_path / "write_marker.py"
    script.write_text(
        "import pathlib, sys\npathlib.Path(sys.argv[1]).write_text('ran', encoding='utf-8')\n",
        encoding="utf-8",
    )
    with pytest.raises(TypeError, match="dry_run must be bool"):
        run_command(Command((sys.executable, "-S", str(script), str(marker))), dry_run=1)
    assert not marker.exists()


def test_dry_run_missing_command():
    command = Command(("cli-args-nonexistent-executable",))
    result = run_command(command, dry_run=True)
    assert not result.executed and result.returncode is None
    assert json.loads(render_output(result)) == list(command.argv)
    with pytest.raises(FileNotFoundError):
        run_command(command)


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_direct_invalid_timeout(timeout):
    with pytest.raises(ValueError):
        run_command(Command((sys.executable,)), timeout=timeout, dry_run=True)


def test_invalid_utf8():
    result = run_command(Command((sys.executable, "-S", "-c", "import os; os.write(1,b'\\xff')")))
    assert result.stdout == "\ufffd"


def test_output_json_file_and_stream(tmp_path):
    result = CommandResult(("tool", "日本 語"), 3, "output", "error", True)
    target = tmp_path / "result.json"
    write_output(result, format="json", output=target)
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert target.read_bytes().endswith(b"}\n")
    assert b"\r\n" not in target.read_bytes()
    assert payload == {"argv": ["tool", "日本 語"], "returncode": 3, "stdout": "output",
                       "stderr": "error", "executed": True, "timed_out": False}
    stream = io.StringIO()
    write_output("日本語", stream=stream)
    assert stream.getvalue() == "日本語\n"
    assert render_output(result) == "output"
    target.write_text("keep", encoding="utf-8")
    with pytest.raises(TypeError):
        write_output(object(), format="json", output=target)
    assert target.read_text() == "keep"
    with pytest.raises(ValueError):
        render_output({}, format="xml")


def test_import_under_python_s_has_no_side_effects():
    result = subprocess.run([sys.executable, "-S", "-c", "import cli_args"], cwd=ROOT,
                            capture_output=True, text=True)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_example_help_states_machine_contract():
    result = subprocess.run(
        [sys.executable, "-S", str(ROOT / "examples/run_cli.py"), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    for token in ("--format", "json", "exit 124:", "exit 125:", "exit 127:", "--dry-run",
                  "--timeout", "--cwd", "positive finite seconds"):
        assert token in result.stdout
    still_required = subprocess.run(
        [sys.executable, "-S", str(ROOT / "examples/run_cli.py"), "--format", "json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert still_required.returncode == 2
    assert "use -- before" in still_required.stderr


def test_example_boundary_and_exit_codes(tmp_path):
    runner = Command((sys.executable, "-S", str(ROOT / "examples/run_cli.py")))
    result = run_command(runner.positional("--format", "json", "--", sys.executable,
                                         "-S", "-c", "import sys; sys.exit(6)"))
    assert result.returncode == 6
    assert json.loads(result.stdout)["returncode"] == 6
    assert run_command(runner.positional("--format", "json")).returncode == 2
    assert run_command(runner.positional("--")).returncode == 2
    assert run_command(runner.positional("--", "cli-args-nonexistent-executable")).returncode == 127
    missing_output = tmp_path / "missing-parent" / "result.json"
    write_failure = run_command(runner.positional(
        "--format", "json", "--output", missing_output, "--",
        sys.executable, "-S", "-c", "print('done')"))
    assert write_failure.returncode == 1
    assert "failed to write output:" in write_failure.stderr
    assert "Traceback" not in write_failure.stderr
    assert not missing_output.exists()


def test_pytest_preset():
    command = pytest_command(["a.py", "b.py"], quiet=True, tb="short", summary=True,
                             extra=["-k", "a or b"])
    assert command.argv == (sys.executable, "-m", "pytest", "-q", "--tb", "short", "-ra",
                            "-k", "a or b", "a.py", "b.py")
    with pytest.raises(ValueError):
        pytest_command(tb="unknown")


def test_stdin_text_and_binary_records_roundtrip(tmp_path):
    """Flutter-style JSON input and git-style NUL records are distinct transports."""
    command = Command((sys.executable, "-S", "-c",
                       "import sys; data=sys.stdin.buffer.read(); sys.stdout.buffer.write(data)"))
    text = '日本語・spaces and -leading\n'
    encoded = run_command(command, stdin=text)
    assert encoded.returncode == 0
    assert encoded.stdout == text
    assert encoded.stderr == ""
    raw = b"file one\0-leading file\0\xff"
    binary = run_command(command, stdin=raw)
    assert binary.returncode == 0
    assert binary.stdout == raw.decode("utf-8", errors="replace")
    assert binary.stdout.count("\0") == 2


def test_stdin_rejects_ambiguous_inputs_even_on_dry_run():
    command = Command(("absent-executable",))
    for invalid in (123, bytearray(b"x"), ["x"], Path("input.txt")):
        with pytest.raises(TypeError, match="stdin must be"):
            run_command(command, stdin=invalid, dry_run=True)
    with pytest.raises(UnicodeEncodeError):
        run_command(command, stdin="\ud800", dry_run=True)
    dry = run_command(command, stdin="not executed", dry_run=True)
    assert not dry.executed and dry.returncode is None


def test_stdin_preserves_nonzero_exit_stderr_and_empty_payload():
    """Adding stdin must not recast nonzero subprocess exits as successful."""
    command = Command((sys.executable, "-S", "-c",
                       "import sys; data=sys.stdin.buffer.read(); "
                       "sys.stdout.buffer.write(data); "
                       "print('child-error', file=sys.stderr); sys.exit(9)"))
    result = run_command(command, stdin=b"")
    assert result.executed and not result.timed_out
    assert result.returncode == 9
    assert result.stdout == ""
    assert result.stderr.strip() == "child-error"
    result = run_command(command, stdin="some input")
    assert result.returncode == 9
    assert result.stdout == "some input"


def test_stdin_timeout_keeps_partial_diagnostics():
    """A finite stdin transaction still reports timeout and captured output."""
    command = Command((sys.executable, "-S", "-c",
                       "import sys,time; sys.stdin.buffer.read(); "
                       "print('started', flush=True); "
                       "print('diagnostic', file=sys.stderr, flush=True); "
                       "time.sleep(30)"))
    result = run_command(command, stdin=b"hello\0world", timeout=1)
    assert result.executed and result.timed_out
    assert result.returncode is None
    assert "started" in result.stdout
    assert "diagnostic" in result.stderr


def test_exclusive_output_never_overwrites_existing_file_or_symlink(tmp_path):
    original = tmp_path / "original.txt"
    original.write_text("unchanged", encoding="utf-8")
    link = tmp_path / "link.txt"
    dangling = tmp_path / "dangling.txt"
    paths = [original]
    try:
        link.symlink_to(original)
        dangling.symlink_to(tmp_path / "absent.txt")
    except (OSError, NotImplementedError):
        # On Windows without symlink privilege, keep the regular-file contract.
        pass
    else:
        paths.extend((link, dangling))
    for output in paths:
        with pytest.raises(FileExistsError):
            write_output({"value": 1}, format="json", output=output, overwrite=False)
    assert original.read_text(encoding="utf-8") == "unchanged"
    if link in paths:
        assert link.is_symlink() and dangling.is_symlink()
    assert not (tmp_path / "absent.txt").exists()
    fresh = tmp_path / "new.json"
    write_output({"title": "日本語"}, format="json", output=fresh, overwrite=False)
    assert json.loads(fresh.read_text(encoding="utf-8"))["title"] == "日本語"
    assert b"\r\n" not in fresh.read_bytes()
    with pytest.raises(TypeError, match="overwrite"):
        write_output("x", output=fresh, overwrite="false")


def test_exclusive_output_renders_before_file_creation(tmp_path):
    target = tmp_path / "new.json"
    with pytest.raises(TypeError):
        write_output(object(), format="json", output=target, overwrite=False)
    assert not target.exists()


def test_bounded_command_exact_limit_and_combined_overflow():
    command = Command((sys.executable, "-S", "-c",
                       "import sys; sys.stdout.buffer.write(b'01234'); "
                       "sys.stdout.flush(); sys.stderr.buffer.write(b'67890'); "
                       "sys.stderr.flush()"))
    exact = run_command(command, max_output_bytes=10, timeout=5)
    assert exact.returncode == 0
    assert not exact.output_limited and not exact.timed_out
    assert exact.stdout == "01234" and exact.stderr == "67890"
    exceeded = run_command(command, max_output_bytes=9, timeout=5)
    assert exceeded.output_limited and exceeded.executed
    assert exceeded.returncode is None
    assert len(exceeded.stdout.encode("utf-8") + exceeded.stderr.encode("utf-8")) == 9
    payload = json.loads(render_output(exceeded, format="json"))
    assert payload["output_limited"] is True
    assert payload["returncode"] is None


def test_bounded_zero_limit_and_stdin_utf8():
    command = Command((sys.executable, "-S", "-c",
                       "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"))
    assert run_command(command, stdin=b"", max_output_bytes=0).returncode == 0
    exceeded = run_command(command, stdin="日本語", max_output_bytes=0, timeout=5)
    assert exceeded.output_limited and exceeded.returncode is None
    assert exceeded.stdout == ""
    ok = run_command(command, stdin="日本語", max_output_bytes=9, timeout=5)
    assert ok.returncode == 0 and ok.stdout == "日本語"
    for invalid in (-1, True, 1.2, "10"):
        with pytest.raises(ValueError, match="max_output_bytes"):
            run_command(command, max_output_bytes=invalid, dry_run=True)


def test_bounded_child_terminates_excessive_output():
    command = Command((sys.executable, "-S", "-c",
                       "import os; [os.write(1,b'x'*4096) for _ in range(5000)]"))
    result = run_command(command, max_output_bytes=1024, timeout=8)
    assert result.output_limited and not result.timed_out
    assert len(result.stdout) <= 1024
    assert result.returncode is None


def test_bounded_timeout_retains_partial_stdout_and_stderr():
    command = Command((sys.executable, "-S", "-c",
                       "import sys,time; print('started',flush=True); "
                       "print('warning',file=sys.stderr,flush=True); time.sleep(30)"))
    result = run_command(command, max_output_bytes=100, timeout=1)
    assert result.timed_out and not result.output_limited
    assert result.returncode is None
    assert "started" in result.stdout and "warning" in result.stderr


def test_example_no_overwrite_and_bounded_output_exit_codes(tmp_path):
    runner = Command((sys.executable, "-S", str(ROOT / "examples/run_cli.py")))
    target = tmp_path / "out.txt"
    target.write_text("keep", encoding="utf-8")
    refused = run_command(runner.positional(
        "--no-overwrite", "--output", target, "--",
        sys.executable, "-S", "-c", "print('hello')"))
    assert refused.returncode == 1
    assert target.read_text(encoding="utf-8") == "keep"
    blocked = run_command(runner.positional(
        "--max-output-bytes", "3", "--",
        sys.executable, "-S", "-c", "print('excess')"))
    assert blocked.returncode == 125
    assert "output limit exceeded" in blocked.stderr
    okay = run_command(runner.positional(
        "--no-overwrite", "--output", tmp_path / "new.txt", "--",
        sys.executable, "-S", "-c", "print('ok')"))
    assert okay.returncode == 0
    assert (tmp_path / "new.txt").read_text(encoding="utf-8") == "ok\n"



def test_exclusive_output_link_failure_keeps_destination_absent(tmp_path, monkeypatch):
    """An unsupported filesystem or publication failure must not leak a partial target."""
    import cli_args

    def deny_link(source, destination):
        assert Path(source).is_file()
        assert not Path(destination).exists()
        raise OSError("hard links not supported")

    monkeypatch.setattr(cli_args.os, "link", deny_link)
    destination = tmp_path / "result.json"
    with pytest.raises(OSError, match="hard links not supported"):
        write_output({"ok": True}, format="json", output=destination, overwrite=False)
    assert not destination.exists()
    assert list(tmp_path.iterdir()) == []


def test_bounded_small_flushed_overflow_without_waiting_for_eof():
    """cap+1 byte followed by sleep must trigger overflow, not the timeout."""
    import time

    cap = 100
    command = Command((sys.executable, "-S", "-c",
                       "import os,time; os.write(1,b'x'*101); time.sleep(30)"))
    started = time.monotonic()
    result = run_command(command, max_output_bytes=cap, timeout=5)
    assert time.monotonic() - started < 5
    assert result.output_limited and not result.timed_out
    assert result.returncode is None and result.executed
    assert result.stdout == "x" * cap
    assert result.stderr == ""


def test_bounded_small_flushed_stderr_overflow():
    """Both pipes must apply the same non-EOF-dependent limit."""
    command = Command((sys.executable, "-S", "-c",
                       "import os,time; os.write(2,b'e'*51); time.sleep(30)"))
    result = run_command(command, max_output_bytes=50, timeout=5)
    assert result.output_limited and not result.timed_out
    assert result.returncode is None
    assert result.stderr == "e" * 50


def test_build_env_mapping_and_sequence():
    base = {"A": "1", "B": "2"}
    assert build_env(base=base, inherit=True) == base
    assert build_env(base=base, inherit=False) == {}
    assert build_env({"B": "3", "C": "4"}, base=base, inherit=True) == {"A": "1", "B": "3", "C": "4"}
    assert build_env({"B": "3", "C": "4"}, base=base, inherit=False) == {"B": "3", "C": "4"}
    seq_result = build_env(["B=3", "C=4", "D=x=y"], base=base, inherit=True)
    assert seq_result == {"A": "1", "B": "3", "C": "4", "D": "x=y"}


def test_build_env_rejections():
    with pytest.raises(TypeError, match="inherit"):
        build_env(inherit="true")
    with pytest.raises(TypeError, match="base"):
        build_env(base="not_a_map")
    with pytest.raises(TypeError, match="keys and values"):
        build_env({1: "a"})
    with pytest.raises(TypeError, match="keys and values"):
        build_env({"a": 1})
    with pytest.raises(ValueError, match="NUL"):
        build_env({"a\0b": "c"})
    with pytest.raises(ValueError, match="NUL"):
        build_env({"a": "c\0d"})
    with pytest.raises(TypeError, match="ordered sequence"):
        build_env("A=1")
    with pytest.raises(TypeError, match="ordered sequence"):
        build_env(b"A=1")
    with pytest.raises(TypeError, match="ordered sequence"):
        build_env(Path("A=1"))
    with pytest.raises(TypeError, match="ordered sequence"):
        build_env({"A=1", "B=2"})
    with pytest.raises(TypeError, match="ordered sequence"):
        build_env((x for x in ["A=1"]))
    with pytest.raises(TypeError, match="entries must be strings"):
        build_env([123])
    with pytest.raises(ValueError, match="NUL"):
        build_env(["A=1\0" + "2"])
    with pytest.raises(ValueError, match="missing '='"):
        build_env(["NOEQUALS"])
    with pytest.raises(ValueError, match="empty key"):
        build_env(["=VALUE"])


def test_example_stdin_and_env_options(tmp_path):
    runner = Command((sys.executable, "-S", str(ROOT / "examples/run_cli.py")))

    # --stdin option
    stdin_res = run_command(runner.positional(
        "--stdin", "hello from stdin", "--",
        sys.executable, "-S", "-c", "import sys; sys.stdout.write(sys.stdin.read().upper())"))
    assert stdin_res.returncode == 0
    assert stdin_res.stdout == "HELLO FROM STDIN"

    # --stdin-file option
    stdin_file = tmp_path / "payload.bin"
    stdin_file.write_bytes(b"binary\0payload")
    file_res = run_command(runner.positional(
        "--stdin-file", stdin_file, "--",
        sys.executable, "-S", "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"))
    assert file_res.returncode == 0
    assert file_res.stdout == "binary\0payload"

    # Mutually exclusive --stdin and --stdin-file
    excl_res = run_command(runner.positional(
        "--stdin", "text", "--stdin-file", stdin_file, "--",
        sys.executable, "-S", "-c", "print('bad')"))
    assert excl_res.returncode == 2

    # Missing stdin-file error
    missing_file = tmp_path / "nonexistent.txt"
    missing_res = run_command(runner.positional(
        "--stdin-file", missing_file, "--",
        sys.executable, "-S", "-c", "print('bad')"))
    assert missing_res.returncode == 1
    assert "failed to read stdin file:" in missing_res.stderr

    # --env option
    env_res = run_command(runner.positional(
        "--env", "TEST_VAR_A=alpha", "--env", "TEST_VAR_B=beta=gamma", "--",
        sys.executable, "-S", "-c",
        "import os; print(os.environ.get('TEST_VAR_A'), os.environ.get('TEST_VAR_B'))"))
    assert env_res.returncode == 0
    assert env_res.stdout.strip() == "alpha beta=gamma"

    # Malformed --env option
    bad_env_res = run_command(runner.positional(
        "--env", "INVALID_NO_EQUALS", "--",
        sys.executable, "-S", "-c", "print('bad')"))
    assert bad_env_res.returncode == 2


@pytest.mark.parametrize("invalid", [
    {"BAD=KEY": "value"}, {"": "value"}, {"BAD\0KEY": "value"},
    {"KEY": "bad\0value"}, {1: "value"}, {"KEY": 1},
])
def test_build_env_validates_extra_and_inherited_base(invalid):
    error = TypeError if any(not isinstance(k, str) or not isinstance(v, str)
                             for k, v in invalid.items()) else ValueError
    with pytest.raises(error):
        build_env(invalid, inherit=False)
    with pytest.raises(error):
        build_env(base=invalid)
    assert build_env(base=invalid, inherit=False) == {}


def test_build_env_accepts_empty_and_equals_in_values():
    assert build_env({"EMPTY": "", "VALUE": "x=y"}, inherit=False) == {"EMPTY": "", "VALUE": "x=y"}


def test_github_links_are_assembled_from_owner_name_and_remotes(tmp_path):
    """🔗 remote_repository reads any remote shape, github_links builds every link offline, ls_remote asks git once."""
    from cli_args import github_links, ls_remote, remote_repository
    links = github_links("Myon-X/Pkg", ref="v1", path="docs/a b.md")
    assert links == {"repository": "https://github.com/Myon-X/Pkg", "git": "git+https://github.com/Myon-X/Pkg@v1",
                     "pages": "https://myon-x.github.io/Pkg/", "portfolio": "https://myon-x.github.io/",
                     "blob": "https://github.com/Myon-X/Pkg/blob/v1/docs/a%20b.md",
                     "raw": "https://raw.githubusercontent.com/Myon-X/Pkg/v1/docs/a%20b.md"}
    assert github_links("o/o.github.io")["pages"] == "https://o.github.io/" and github_links("o/r")["git"] == "git+https://github.com/o/r"
    for bad in ("o", "o/r/x", "o/", "-o/r", "o/r r"):
        with pytest.raises(ValueError):
            github_links(bad)
    for bad in ({"ref": "-x"}, {"path": "../x"}, {"path": "/x"}):
        with pytest.raises(ValueError):
            github_links("o/r", **bad)
    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp_path)], check=True)
    assert remote_repository(tmp_path) is None and remote_repository(tmp_path / "nowhere") is None
    for url in ("https://github.com/o/r.git", "git@github.com:o/r.git", "ssh://git@github.com/o/r", "http://proxy@127.0.0.1:9/git/o/r"):
        subprocess.run(["git", "-C", str(tmp_path), "remote", "remove", "origin"], capture_output=True)
        subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", url], check=True)
        assert remote_repository(tmp_path) == "o/r", url
    with pytest.raises(ValueError):
        remote_repository(tmp_path, "--upload-pack=x")
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    head = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    assert ls_remote(tmp_path.as_uri()) == head == ls_remote(tmp_path.as_uri(), "refs/heads/main")
    assert ls_remote(tmp_path.as_uri(), "refs/heads/nope") is None and ls_remote((tmp_path / "missing").as_uri()) is None

def test_public_http_links_preserve_resolver_order_and_encode_query_ref():
    from cli_args import github_links
    links = github_links("Octo/-demo", ref="feature/a", path="docs/あ #%.md", public_http=True)
    assert list(links) == ["repository", "api", "pages", "raw", "contents_api"]
    assert links["pages"] == "https://Octo.github.io/-demo/"
    assert links["raw"].endswith("/feature/a/docs/%E3%81%82%20%23%25.md")
    assert links["contents_api"].endswith("/docs/%E3%81%82%20%23%25.md?ref=feature%2Fa")

def test_file_urls_encode_literal_percent_and_query_slashes_once():
    from cli_args import github_file_urls
    urls = github_file_urls("octo/demo", "feature/x+y", "資料/a %2F#?.md")
    path = "%E8%B3%87%E6%96%99/a%20%252F%23%3F.md"
    assert urls["raw"] == f"https://raw.githubusercontent.com/octo/demo/feature/x%2By/{path}"
    assert urls["blob"] == f"https://github.com/octo/demo/blob/feature/x%2By/{path}"
    assert urls["contents_api"] == f"https://api.github.com/repos/octo/demo/contents/{path}?ref=feature%2Fx%2By"


def test_command_inherits_output_and_preserves_exit_status(capfd, tmp_path):
    import os
    command = Command((sys.executable, "-S", "-c",
                       "import os,sys; print(os.getcwd()); print(sys.argv[1]); "
                       "print(os.environ['CLI_ARGS_FIXTURE'], file=sys.stderr); sys.exit(7)",
                       "日本 語 ; $(not-a-shell)"))
    result = run_command(command, cwd=tmp_path, env={**os.environ, "CLI_ARGS_FIXTURE": "child-error", "PYTHONIOENCODING": "utf-8"},
                         capture=False, timeout=20)
    observed = capfd.readouterr()
    assert Path(observed.out.splitlines()[0]).resolve() == tmp_path.resolve()
    assert observed.out.splitlines()[1] == "日本 語 ; $(not-a-shell)"
    assert observed.err.strip() == "child-error"
    assert result.returncode == 7 and result.executed and not result.timed_out
    assert result.stdout == result.stderr == ""
    assert result.argv == command.argv


def test_command_inherits_stdin_and_both_streams():
    # An outer finite-input runner supplies stdin to a real attached child.
    from cli_args import run_cli
    code = (
        "import sys; from cli_args import Command, run_command; "
        "r=run_command(Command((sys.executable,'-S','-c',"
        "'import sys; data=sys.stdin.read(); print(data,end=chr(0)); "
        "print(\\\"child stderr\\\",file=sys.stderr); sys.exit(9)')),capture=False); "
        "assert r.stdout==r.stderr==''; sys.exit(r.returncode)"
    )
    result = run_cli("-c", code, python_options=("-S",), cwd=ROOT,
                     stdin="input with spaces", timeout=20)
    assert result.returncode == 9, result.stderr
    assert result.stdout == "input with spaces\x00"
    assert result.stderr.strip() == "child stderr"


def test_inherited_streams_validate_and_dry_run(tmp_path):
    marker = tmp_path / "not-run"
    command = Command((sys.executable, "-S", "-c",
                       "from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                       marker))
    result = run_command(command, capture=False, dry_run=True)
    assert result.returncode is None and not result.executed and not marker.exists()
    for options in ({"stdin": ""}, {"max_output_bytes": 0}):
        with pytest.raises(ValueError, match="inherited streams"):
            run_command(command, capture=False, **options)
    with pytest.raises(TypeError, match="capture"):
        run_command(command, capture="false")
    assert not marker.exists()


def test_inherited_stream_timeout_is_not_success():
    command = Command((sys.executable, "-S", "-c", "import time; time.sleep(10)"))
    result = run_command(command, capture=False, timeout=0.1)
    assert result.executed and result.timed_out and result.returncode is None
    assert result.stdout == result.stderr == ""

def test_vendored_module_identity_and_conflicts(tmp_path, monkeypatch):
    from cli_args import load_vendored

    name = "cli_args_test_explicit_vendor"
    monkeypatch.delitem(sys.modules, name, raising=False)
    source = tmp_path / "source.py"
    source.write_text("from dataclasses import dataclass\n@dataclass\nclass Item:\n    value: int\n", encoding="utf-8")
    try:
        before = sys.path[:]
        module = load_vendored(name, source)
        assert load_vendored(name, tmp_path / "." / "source.py") is module
        assert module.Item(3).value == 3
        assert sys.modules[name] is module and module.__name__ == name
        assert sys.path == before
        other = tmp_path / "other.py"
        other.write_text("raise RuntimeError('must not execute')", encoding="utf-8")
        with pytest.raises(ImportError, match="another source"):
            load_vendored(name, other)
        assert sys.modules[name] is module
        for invalid in ("", "not.valid", "has-hyphen", None):
            with pytest.raises(ValueError):
                load_vendored(invalid, source)
        with pytest.raises(FileNotFoundError):
            load_vendored(name, tmp_path / "missing.py")
        with pytest.raises(ValueError):
            load_vendored(name, tmp_path)
    finally:
        sys.modules.pop(name, None)


def test_readme_bootstrap_loads_cli_args_through_its_own_load_vendored(tmp_path, monkeypatch):
    import runpy
    from types import SimpleNamespace

    name = "cli_args_test_bootstrap"
    source = tmp_path / "vendor/cli_args.py"
    source.parent.mkdir()
    source.write_bytes((Path(__file__).resolve().parents[1] / "cli_args.py").read_bytes())
    monkeypatch.delitem(sys.modules, name, raising=False)

    def load_cli_args():  # the README snippet
        load = getattr(sys.modules.get(name), "load_vendored", None) or runpy.run_path(str(source))["load_vendored"]
        return load(name, source)

    module = load_cli_args()
    assert sys.modules[name] is module and Path(module.__file__) == source.resolve()
    assert load_cli_args() is module and module.Command(["a"]).argv == ("a",)
    assert "<run_path>" not in sys.modules
    for decoy in (SimpleNamespace(), SimpleNamespace(__file__=__file__)):
        monkeypatch.setitem(sys.modules, name, decoy)
        with pytest.raises(ImportError, match="another source"):
            load_cli_args()
    monkeypatch.delitem(sys.modules, name)
    source.write_text("raise RuntimeError('broken provider')\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="broken provider"):
        load_cli_args()
    assert name not in sys.modules


def test_readme_bootstrap_concurrent_first_load_sees_a_complete_module(tmp_path, monkeypatch):
    import runpy, threading
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    name = "cli_args_test_concurrent_bootstrap"
    source = tmp_path / "vendor/cli_args.py"
    source.parent.mkdir()
    started, release = threading.Event(), threading.Event()
    monkeypatch.setitem(sys.modules, "_cli_args_test_gate", SimpleNamespace(started=started, release=release))
    future = "from __future__ import annotations\n"
    gate = "from _cli_args_test_gate import started, release\nstarted.set()\nassert release.wait(5)\n"
    text = (Path(__file__).resolve().parents[1] / "cli_args.py").read_text(encoding="utf-8")
    source.write_text(text.replace(future, future + gate, 1) + "\nREADY = True\n", encoding="utf-8")
    monkeypatch.delitem(sys.modules, name, raising=False)

    lock = threading.RLock()

    def load_cli_args():  # the README snippet, with the lock for threads that make the first call together
        with lock:
            load = getattr(sys.modules.get(name), "load_vendored", None) or runpy.run_path(str(source))["load_vendored"]
            return load(name, source).READY

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(load_cli_args)
        assert started.wait(5)
        second = pool.submit(load_cli_args)
        with pytest.raises(TimeoutError):
            second.result(timeout=0.1)
        release.set()
        assert first.result(timeout=10) and second.result(timeout=10)
    assert sys.modules[name].READY
    sys.modules.pop(name, None)


def test_vendored_module_shadow_factor_cases(tmp_path):
    """Real same-name imports, including package/file and preloaded collisions."""
    from cli_args import load_vendored, run_cli

    probe = load_vendored("cli_args_shadow_xprobe", ROOT / "vendor/xprobe.py")
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    source = source_dir / "cli_args.py"
    original = (ROOT / "cli_args.py").read_bytes()
    source.write_bytes(original)
    name = "explicit_loader_fixture"
    for directory, relative, value in (
        ("canonical", name + ".py", "canonical"),
        ("file", name + ".py", "file"),
        ("package", name + "/__init__.py", "package"),
        ("cached", name + ".py", "cached"),
    ):
        path = tmp_path / directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("VALUE = " + repr(value) + "\n", encoding="utf-8")

    code = r"""
import importlib
import json
import sys
from pathlib import Path

root, fixture = map(Path, sys.argv[1:3])
factors = set(json.loads(sys.argv[3]))
sys.path.insert(0, str(root))
import cli_args
assert Path(cli_args.__file__).resolve() == root / "cli_args.py"

name = "explicit_loader_fixture"
canonical = fixture / "canonical" / (name + ".py")
paths = [str(fixture / key) for key in ("file", "package") if key in factors]
sys.path[:0] = [*paths, str(canonical.parent)]
before = sys.path[:]

# Observe actual ordinary import resolution, not just a mocked finder.
ordinary = importlib.import_module(name)
ordinary_value = ordinary.VALUE
del sys.modules[name]

rejected = False
if "cached" in factors:
    sys.path.insert(0, str(fixture / "cached"))
    cached = importlib.import_module(name)
    del sys.path[0]
    assert cached.VALUE == "cached"
    assert Path(cached.__file__).resolve() == fixture / "cached" / (name + ".py")
    try:
        cli_args.load_vendored(name, canonical)
    except ImportError as error:
        assert "another source" in str(error)
        rejected = True
    else:
        raise AssertionError("preloaded decoy was not rejected")
    assert sys.modules[name] is cached
    del sys.modules[name]

# Still use the poisoned search path after the collision has been rejected.
loaded = cli_args.load_vendored(name, canonical)
assert Path(loaded.__file__).resolve() == canonical
assert sys.modules[name] is loaded
assert cli_args.load_vendored(name, canonical) is loaded
assert sys.path == before
print(json.dumps({"ordinary": ordinary_value, "cached_rejected": rejected,
                  "selected": loaded.VALUE, "path_unchanged": sys.path == before}))
"""
    # Three factors => seven nonempty combinations and one unmodified baseline.
    plan = probe.relocation_factor_cases(
        ["file", "package", "cached"], seed=20261206,
        combination_count=4, max_order=3)
    assert plan["all_candidates_selected"] and plan["selected_count"] == 7
    cases = []
    for case in [{"id": "baseline", "factors": []}, *plan["cases"]]:
        factors = case["factors"]
        ordinary = "file" if "file" in factors else "package" if "package" in factors else "canonical"
        cases.append({"name": case["id"], "value": factors,
                      "expected": {"ordinary": ordinary, "cached_rejected": "cached" in factors,
                                   "selected": "canonical", "path_unchanged": True}})

    def observe(factors):
        result = run_cli("-c", code, source_dir, tmp_path, json.dumps(factors),
                         python_options=("-I", "-S"), cwd=tmp_path, timeout=20)
        assert result.returncode == 0 and not result.timed_out, result.stderr
        return json.loads(result.stdout)

    report = probe.run_cases(observe, cases)
    assert len(report["results"]) == 8 and report["passed"], report
    assert source.read_bytes() == original == (ROOT / "cli_args.py").read_bytes()


def test_compiler_invalid_shadow_source_is_not_observed(tmp_path):
    from cli_args import load_vendored

    probe = load_vendored("cli_args_shadow_xprobe", ROOT / "vendor/xprobe.py")
    original = (ROOT / "cli_args.py").read_bytes()
    staged = tmp_path / "cli_args.py"
    invalid = original + b"\nreturn 1\n"
    staged.write_bytes(invalid)
    calls = []

    def observe(*args):
        calls.append(args)
        return b"unexpected"

    for options, message in (
        ({"python_renames": {"cli_args.py": {"_token": "_renamed_token"}}},
         "rename source does not compile"),
        ({"python_deletions": {"cli_args.py": ["_token"]}},
         "deletion source does not compile"),
    ):
        with pytest.raises(ValueError, match=message):
            probe.relocation_probe(tmp_path, {"cli_args.py": "cli_args.py"},
                                   observe=observe, **options)
    assert calls == []
    assert staged.read_bytes() == invalid
    assert (ROOT / "cli_args.py").read_bytes() == original


def test_vendored_module_failure_removes_partial_registration(tmp_path, monkeypatch):
    from cli_args import load_vendored

    name = "cli_args_test_failed_vendor"
    monkeypatch.delitem(sys.modules, name, raising=False)
    source = tmp_path / "bad.py"
    for code, error in (("raise RuntimeError('broken')", RuntimeError),
                        ("def invalid(", SyntaxError),
                        ("raise SystemExit(7)", SystemExit),
                        ("import sys\nsys.modules[__name__] = None", ImportError)):
        source.write_text(code + "\n", encoding="utf-8")
        with pytest.raises(error):
            load_vendored(name, source)
        assert name not in sys.modules
    source.write_text("VALUE = 17\n", encoding="utf-8")
    try:
        assert load_vendored(name, source).VALUE == 17
    finally:
        sys.modules.pop(name, None)


def test_ls_remote_exact_ref_rejects_duplicate_unexpected_and_malformed_rows(monkeypatch):
    import cli_args
    from types import SimpleNamespace

    ref = "refs/heads/main"
    sha = "a" * 40
    good = f"{sha}\t{ref}\n"
    for output in ("", good + good, good + f"{sha}\trefs/heads/other\n",
                   f"{sha}\trefs/heads/other\n", good + "invalid\n", "bad\t" + ref):
        monkeypatch.setattr(cli_args, "run_command", lambda *a, **k: SimpleNamespace(returncode=0, stdout=output))
        assert cli_args.ls_remote("owner/repo", ref) is None
    monkeypatch.setattr(cli_args, "run_command", lambda *a, **k: SimpleNamespace(returncode=0, stdout=good))
    assert cli_args.ls_remote("owner/repo", ref) == sha
    monkeypatch.setattr(cli_args, "run_command", lambda *a, **k: SimpleNamespace(returncode=None, stdout=good))
    assert cli_args.ls_remote("owner/repo", ref) is None


@pytest.mark.parametrize("exit_code", [0, 7, None])
def test_ci_runner_requires_observed_success(monkeypatch, tmp_path, exit_code):
    import cli_args
    calls = []

    def observe(command, **kwargs):
        calls.append(command.argv)
        assert kwargs["cwd"] == tmp_path
        assert not kwargs["capture"]
        result = CommandResult(command.argv, exit_code, "", "", exit_code is not None)
        return result, b"", b""

    monkeypatch.setattr(cli_args, "_run_command_with_bytes", observe)
    command = cli_args.pytest_command(quiet=True, extra=["--junitxml=reports/junit.xml"])
    def runner():
        return cli_args.run_command(command, cwd=tmp_path, check=True, capture=False).returncode
    if exit_code is None:
        with pytest.raises(subprocess.SubprocessError, match="no observed exit status"):
            runner()
    elif exit_code:
        with pytest.raises(subprocess.CalledProcessError) as exc:
            runner()
        assert exc.value.returncode == exit_code
    else:
        assert runner() == 0
    assert len(calls) == 1
    assert "--junitxml=reports/junit.xml" in calls[0]


def test_checked_command_preserves_real_exit_and_diagnostics():
    good = Command([sys.executable, "-c", "print('ok')"])
    assert run_command(good, check=True).stdout.strip() == "ok"
    bad = Command([sys.executable, "-c", "import sys; print('failure', file=sys.stderr); sys.exit(7)"])
    assert run_command(bad).returncode == 7
    with pytest.raises(subprocess.CalledProcessError) as error:
        run_command(bad, check=True)
    assert error.value.returncode == 7
    assert error.value.cmd == bad.argv
    assert error.value.stderr.strip() == "failure"
    with pytest.raises(subprocess.CalledProcessError) as inherited:
        run_command(bad, check=True, capture=False)
    assert inherited.value.returncode == 7


def test_checked_command_rejects_unobserved_or_incomplete_success(tmp_path):
    marker = tmp_path / "must-not-exist"
    cmd = Command([sys.executable, "-c", f"open({str(marker)!r}, 'w').close()"])
    with pytest.raises(TypeError, match="check must be bool"):
        run_command(cmd, check=1)
    with pytest.raises(ValueError, match="dry run"):
        run_command(cmd, check=True, dry_run=True)
    assert not marker.exists()
    slow = Command([sys.executable, "-c", "import time; time.sleep(5)"])
    with pytest.raises(subprocess.TimeoutExpired):
        run_command(slow, check=True, timeout=0.05)
    noisy = Command([sys.executable, "-c", "print('x' * 10000)"])
    with pytest.raises(subprocess.SubprocessError, match="output byte limit"):
        run_command(noisy, check=True, max_output_bytes=16)


def test_checked_binary_command_preserves_exact_streams_and_allowed_exit():
    from cli_args import run_command_bytes
    payload = b"\x00\xff\r\n"
    command = Command((sys.executable, "-c",
                       "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); "
                       "sys.stderr.buffer.write(b'\\xff\\r\\n'); raise SystemExit(2)"))
    result = run_command_bytes(command, stdin=payload, allowed_codes=(0, 2))
    assert (result.returncode, result.stdout, result.stderr) == (2, payload, b"\xff\r\n")
    with pytest.raises(subprocess.CalledProcessError) as failure:
        run_command_bytes(command, stdin=payload)
    assert failure.value.returncode == 2
    assert failure.value.output == payload
    assert failure.value.stderr == b"\xff\r\n"


def test_checked_binary_command_fails_before_execution_on_invalid_policy(tmp_path):
    from cli_args import run_command_bytes
    marker = tmp_path / "ran"
    command = Command((sys.executable, "-c",
                       "from pathlib import Path; import sys; Path(sys.argv[1]).touch()", str(marker)))
    for codes in ((), (True,), [0], (None,)):
        with pytest.raises(ValueError, match="allowed_codes"):
            run_command_bytes(command, allowed_codes=codes)
    with pytest.raises(TypeError, match="binary stdin"):
        run_command_bytes(command, stdin="text")
    assert not marker.exists()


def test_checked_binary_command_rejects_incomplete_output():
    from cli_args import run_command_bytes
    slow = Command((sys.executable, "-c", "import time; time.sleep(10)"))
    with pytest.raises(subprocess.TimeoutExpired):
        run_command_bytes(slow, timeout=0.1, allowed_codes=(0, 2))
    noisy = Command((sys.executable, "-c", "print('x' * 10000)"))
    with pytest.raises(subprocess.SubprocessError, match="output byte limit"):
        run_command_bytes(noisy, max_output_bytes=16, allowed_codes=(0, 2))


def test_bounded_thread_start_failure_reaps_child(monkeypatch):
    """Exercise the Windows pipe path even on POSIX with a failed second reader."""
    import cli_args

    started = []
    original_start = cli_args.Thread.start

    def start(worker):
        if started:
            raise RuntimeError("reader unavailable")
        original_start(worker)
        started.append(worker)

    monkeypatch.setattr(cli_args.Thread, "start", start)
    with subprocess.Popen([sys.executable, "-S", "-c", "import time; time.sleep(10)"],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        with pytest.raises(RuntimeError, match="reader unavailable"):
            cli_args._drain_threaded(child, None, [bytearray(), bytearray()], 10, 2)
        assert child.returncode is not None
        assert not started[0].is_alive()


def _random_seconds(count=3):
    import random
    rng = random.Random()
    return [rng.randint(1, 9) * 10 ** -rng.randint(0, 3) for _ in range(count)]


@pytest.mark.parametrize("value", _random_seconds())
def test_nudge_parses_paces_and_zero_turns_it_off(value):
    parser = make_parser()
    add_nudge_arguments(parser)
    assert parser.parse_args([]).nudge == 60.0
    assert parser.parse_args(["--nudge", repr(value)]).nudge == value
    assert parser.parse_args(["--nudge", "0"]).nudge == 0.0
    custom = make_parser()
    add_nudge_arguments(custom, default=value)
    assert custom.parse_args([]).nudge == value


@pytest.mark.parametrize("value", ["-1", "nan", "inf", "bad"])
def test_nudge_parse_rejects(value):
    parser = make_parser()
    add_nudge_arguments(parser)
    with pytest.raises(SystemExit):
        parser.parse_args(["--nudge", value])
