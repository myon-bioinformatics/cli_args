# Standard-library command surface

`cli_args.py` is intentionally standard-library-only. The same preference should apply one level above it: before installing another CLI or Python package, check whether the Python runtime already provides the operation.

For AI coding and CI, use this order as a default:

1. **Python standard library / `python -m` / small `python -c`** when it already expresses the task.
2. **Existing host CLI** such as Git, curl, Node/npm, Docker, FFmpeg when that tool owns the capability.
3. **Pinned Docker/test environment or an added dependency** when the operation genuinely needs one.

This is a preference, not a ban on external tools. Do not contort a stdlib command into a job it does not model well.

## Why this belongs in the initial contract

AI coding makes one-off shell commands much more frequent. Reinstalling tools for capabilities that ship with Python increases bootstrap time, platform drift, network dependence, and the number of things an agent can accidentally mutate.

The standard library is therefore a third command surface alongside the OS CLI and project-specific tools.

`cli_args.py` does **not** wrap or rename these modules. Use their real module names so provenance, Python-version behavior, and upstream documentation stay visible.

When a non-Python host (for example Node) must drive `run_command` / `render_output` without importing the module, call `python -S /path/to/cli_args.py run` or `render` with a JSON payload on stdin. That path uses the same contracts as the library API and stays stdlib-only under `python -S`.

## Python 3.12+ baseline

These examples are useful building blocks for this repository's supported Python floor.

| Need | Standard-library command |
| --- | --- |
| validate / pretty-print JSON | `python -m json.tool --sort-keys input.json` |
| create / list / extract / test ZIP | `python -m zipfile -c out.zip a.txt b.txt` |
| create / list / extract TAR | `python -m tarfile -c out.tar a.txt b.txt` |
| serve a directory locally | `python -m http.server 8000 --bind 127.0.0.1 --directory DIR` |
| show platform information | `python -m platform` |
| syntax-check a tree | `python -m compileall -q src/` |
| run unittest discovery | `python -m unittest discover -v` |
| run doctests | `python -m doctest module.py -v` |
| benchmark a snippet | `python -m timeit "sum(range(100))"` |
| profile a script | `python -m cProfile -s cumtime script.py` |
| create a virtual environment | `python -m venv .venv` |
| package a runnable directory | `python -m zipapp app_dir -o app.pyz` |

Some standard-library CLIs are version-specific. For example, the `sqlite3` CLI and useful `uuid` command surface are available only on newer Python versions. Do not advertise a module command at the repository's Python 3.11 floor unless CI has measured it there.

## Standard-library operations without a dedicated `-m` CLI

The library surface is equally valuable even when the module is not a useful standalone CLI.

Examples:

```sh
# fresh scratch directory outside the checkout
python -c "import tempfile; print(tempfile.mkdtemp())"

# SHA-256 without installing a checksum package
python -c "import hashlib,sys; [print(hashlib.sha256(open(f,'rb').read()).hexdigest(), f) for f in sys.argv[1:]]" FILE

# inspect JSON with pprint
python -c "import json,pprint,sys; pprint.pp(json.load(open(sys.argv[1])))" FILE

# check whether localhost:8000 can be bound
python -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',8000)); print(True)"
```

For longer or reused logic, import the module normally instead of growing an opaque shell one-liner.

## Evidence in PR #1

`tests/test_stdlib_surfaces.py` (python -m commands) executes a representative subset rather than only documenting it:

- `json.tool` performs a real JSON transformation.
- `zipfile` creates and lists a real archive.
- `tarfile` creates and lists a real archive.
- `http.server` starts a real localhost-only server and serves a temporary file.
- `platform` runs as a real module CLI.
- `compileall` compiles a temporary Python source tree.
- `tempfile` is exercised through the standard Python API / `python -c` style boundary.

The Windows and macOS portability lanes also run this stdlib-command suite so these examples are not Linux-only documentation.

## Relationship to the wider repository set

The fuller cross-repository cookbook originated in `browser-test-kit/docs/python-m.md`. This repository keeps a smaller, contract-focused subset because its purpose is argv/execution infrastructure rather than a general Python cheat sheet.

When a downstream repository repeatedly installs a tool for something already covered by a measured stdlib command, prefer documenting or reusing the stdlib route before creating another wrapper.

When an external tool has the stronger domain contract—Git, Docker, Playwright, FFmpeg, Flutter, gh, etc.—use that real tool instead of imitating it with Python.


## Windows text/console note

The stdlib command itself may be portable while its terminal encoding is not. On the GitHub Windows runner, `python -m zipfile -l` with a Japanese filename failed under the default cp1252 stdout encoding, and `tarfile -l` escaped the same name. The command works when Python stdout is explicitly UTF-8:

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -m zipfile -l bundle.zip
python -m tarfile -l bundle.tar
```

The repository's tests set `PYTHONIOENCODING=utf-8` only for these subprocesses while preserving the rest of the environment. This is an evidence-layer portability setting, not a dependency and not a change to `cli_args.py`.

Likewise, text files created with platform-default newline translation can differ before `http.server` ever sees them. The HTTP server fixture writes explicit bytes so the test measures the server rather than `Path.write_text` newline policy.


## Localhost HTTP note

The macOS GitHub runner exposed an important evidence boundary: a spawned `python -m http.server --bind 127.0.0.1` process remained alive, but a second process could not reliably complete a localhost client connection. Replacing one client library with another did not change that result.

The cross-platform contract therefore measures that the real `http.server` CLI starts with an ephemeral port, binds to `127.0.0.1`, and enters its serving loop without exiting. It does **not** make runner-local networking a requirement of the stdlib command itself. Linux host tests elsewhere in the repository already exercise real local HTTP request/response behavior.

External HTTP/network access is not required.

## Standard-library function surface

The standard library is not only a set of importable modules and `python -m` commands. Many small helpers that are often reimplemented in project code already exist as stable functions, classes, and protocols.

For AI coding, use this question before creating a new helper or adding a dependency:

> Is this already a small standard-library operation with a clearer contract?

Do not wrap these APIs merely to rename them. Prefer the original function/type unless the project has a real domain contract to add.

### High-leverage surfaces

| Need that is often reimplemented | Prefer |
| --- | --- |
| human-readable stdout, separators, terminators, alternate stream | built-in `print(..., sep=, end=, file=, flush=)` |
| readable nested Python values | `pprint.pprint` / `pprint.pformat(indent=, width=, compact=, sort_dicts=)` |
| machine-readable structured text | `json.dumps` / `json.dump` |
| dedent / wrap / indent prose | `textwrap.dedent`, `fill`, `indent` |
| shell-like token parsing / diagnostic argv rendering | `shlex.split` / `shlex.join` |
| path composition / traversal / suffix handling | `pathlib.Path` |
| scratch files and directories | `tempfile.TemporaryDirectory`, `NamedTemporaryFile` |
| copy / move / remove trees and executable lookup | `shutil` |
| counting / queues / grouped defaults | `collections.Counter`, `deque`, `defaultdict` |
| lazy iteration / slicing / chaining | `itertools` |
| function adaptation / caching | `functools.partial`, `lru_cache` |
| context/resource composition | `contextlib.contextmanager`, `ExitStack`, `redirect_stdout` |
| text diffs | `difflib.unified_diff` |
| CSV | `csv.reader` / `csv.writer` / Dict variants |
| INI-style configuration | `configparser.ConfigParser` |
| hashes / digests | `hashlib` |
| URL quoting/parsing/joining | `urllib.parse` |
| simple records / state values | `dataclasses.dataclass`, `enum.Enum` |
| standard diagnostics | `logging` |
| CLI parsing / process execution | `argparse` / `subprocess` |
| bounded thread/process work | `concurrent.futures` |

The list is a discovery index, not a mandate. A domain-specific abstraction is still appropriate when it adds validation, provenance, bounds, evidence, or a stable project contract.

### Output is a particularly strong example

Python's built-in `print` already supports behavior that frequently grows custom helpers elsewhere:

```python
print("a", "b", sep=" | ", end="\n")
print(value, file=sys.stderr, flush=True)
```

For nested values, use `pprint` before inventing a formatter:

```python
from pprint import pformat

text = pformat(
    value,
    indent=2,
    width=80,  # characters
    compact=True,
    sort_dicts=False,
)
```

For a machine contract, use JSON rather than parsing pretty output.

The three surfaces are intentionally different:

- `print`: direct human/output-stream behavior.
- `pprint`: readable representation of Python values.
- `json`: interoperable machine-readable data.

Do not silently substitute one for another.

### Paths and temporary state

Prefer a temporary context rather than ad-hoc names under the checkout:

```python
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory() as raw:
    root = Path(raw)
    (root / "result.txt").write_text("ok\n", encoding="utf-8", newline="\n")
```

This is especially useful for AI-generated diagnostics and experiments: the repository stays clean, cleanup is automatic, and tests can be isolated.

### Exact argv and shell diagnostics

`cli_args.Command` intentionally owns an **argv tuple**, not a shell command string. When a human-readable shell-like representation is needed for logs, use `shlex.join` as a diagnostic representation; do not execute it through a shell.

```python
from shlex import join

display = join(["git", "status", "--short"])
```

Conversely, `shlex.split` is for deliberately parsing shell-like text. Do not use it to split an argv token that is already structured.

### Implementation use: typo-aware one-liner options (on by default)

The same `difflib` that can display a test diff can also improve a **runtime CLI**.
`cli_args.make_parser()` points at the closest match for three kinds of typo,
without changing the parser's semantics or accepting an approximate match:

| typo | hint (exit stays 2) |
|---|---|
| long option, also inside a subcommand | `unrecognized arguments: --max-outpt-bytes=12 (did you mean '--max-output-bytes'?)` |
| choice value | `argument --format: invalid choice: 'jsno', maybe you meant 'json'? (choose from ...)` |
| subcommand name | `argument cmd: invalid choice: 'instal', maybe you meant 'install'? (choose from ...)` |

Choice and subcommand hints use Python 3.15's own argparse wording (`suggest_on_error`,
default `True` since 3.15) and are backported to 3.11-3.13; the `(choose from ...)` tail
stays whatever the running Python prints. When a typo'd option surfaces as another error
first (its value read as a subcommand, say), that error also carries the option hint.

```python
from cli_args import make_parser

parser = make_parser()
parser.add_argument("--max-output-bytes", type=int)
parser.parse_args(["--max-outpt-bytes=12"])
# exit 2: unrecognized arguments: --max-outpt-bytes=12
#          (did you mean '--max-output-bytes'?)
```

`make_parser(suggest_unknown=False)` restores plain argparse diagnostics (also silencing
3.15's built-in choice hints); `suggest_on_error=False` turns off only the choice and
subcommand hints.
Only whole *unknown long-option tokens* before the first `--` are candidates;
positional data, hidden options and child-command argv after the mandatory
`--` boundary are not guessed or rewritten. Hints use structured argv and the
actual unrecognized tokens, never reparse diagnostic text. The ASCII option-name filter is intentionally conservative.
Options expanded from argument files are not guessed. `parse_known_args`
retains its ordinary behavior. Python 3.12+ and `python -S` are supported.
Tests exercise the default parser, the opt-out, every supported Python and a real subprocess one-liner.

Try it:

```bash
python -S examples/run_cli.py --max-outpt-bytes=12 -- python -c 'print("hello")'
python -S examples/run_cli.py --max-output-bytes=12 -- python -c 'print("hello")'
```

Use `difflib` for convenience or edit alignment, not as an authority for
syntax, identity, security decisions, or machine-contract equivalence. In
tests, continue using pytest for assertions; a stdlib algorithm can belong
in production code while pytest checks its behavioral boundaries.

### Representative measured behavior in PR #1

`tests/test_stdlib_surfaces.py` (functions and types) keeps representative behaviors executable on the supported Python floor:

- `print` separator/end/file behavior;
- `pprint.pformat` indentation, width and insertion-order preservation;
- `textwrap` dedent/indent/fill;
- `shlex` split/join roundtrip for spaces and Unicode;
- `pathlib` + `TemporaryDirectory`;
- `Counter` / `deque`;
- `itertools.chain` / `islice`;
- `functools.partial` / `lru_cache`;
- `contextlib.redirect_stdout` / `ExitStack`;
- `difflib.unified_diff`;
- CSV and ConfigParser roundtrips;
- SHA-256 and URL quote/unquote behavior.

These tests are not here because the Python standard library itself needs retesting. They are evidence for **the repository's recommended usage contract and Python 3.12+ floor**, and they prevent documentation examples from drifting into newer-only APIs.

### What not to do

Avoid creating local helpers whose only behavior is one of these:

- `pretty(value)` that only calls `pprint.pformat`;
- `tmpdir()` that only wraps `TemporaryDirectory`;
- `safe_join_argv()` that only wraps `shlex.join`;
- `sha256_file()` with no project-specific bounds/streaming/provenance contract;
- `read_csv()` that only forwards to `csv.DictReader`.

A wrapper becomes worthwhile when it adds a real contract: bounds, encoding policy, domain validation, error taxonomy, provenance, evidence identity, or compatibility behavior used by several consumers.

## Standard-library orchestration surface

AI coding often produces shell relay code like this:

```sh
STEP=one
command_one
rc=$?
echo "$STEP -> $rc"
if [ "$rc" -ne 0 ]; then
  exit "$rc"
fi
command_two
```

That pattern is useful, but once Python is already available it usually becomes clearer and safer as ordinary Python control flow.

The default rule in this repository is:

- keep each external command as structured argv;
- execute with `shell=False`;
- inspect `returncode`, `timed_out`, stdout and stderr as data;
- use normal `if`, `for`, `break`, variables and exceptions for control flow;
- use `os.environ` or an explicit environment mapping for inherited configuration;
- use `print` / logging for diagnostics;
- use `sys.exit(code)` only at the outer CLI boundary.

Do not build a workflow engine just to replace Python syntax.

### Stop-on-failure

For a fixed series of commands:

```python
steps = [
    ("check", Command(("tool", "check"))),
    ("build", Command(("tool", "build"))),
    ("publish", Command(("tool", "publish"))),
]

for name, command in steps:
    result = run_command(command)
    print(name, result.returncode)
    if result.returncode != 0:
        break
```

This is the Python equivalent of a shell `cmd1 && cmd2 && cmd3`, except each result remains structured and testable.

If a later step must never run after failure, test the absence of its side effect.

### Exit-code contracts

Exit codes are useful machine signals, but their meanings belong to the calling tool's contract.

Common local conventions include:

- `0`: requested condition/action succeeded;
- `1`: ordinary negative result / condition not met;
- `2`: usage, invalid input, or a distinct operational state.

Do not assume every third-party CLI uses those meanings. Preserve the original `returncode` unless the wrapper intentionally defines its own public exit taxonomy.

`argparse` already uses exit 2 for usage errors, which is another reason not to invent a parallel parser.

### Environment handoff

A child process cannot modify the parent Python process environment.

This shell idea:

```sh
export VALUE=before
command
echo "$VALUE"
```

maps to an explicit environment input:

```python
env = {**os.environ, "VALUE": "before"}
result = run_command(command, env=env)
```

If one step produces state for another, carry it explicitly as:

- a Python value parsed from stdout;
- a file in a temporary directory;
- a deliberate environment mapping built by the parent;
- or another structured artifact.

Do not rely on `export` performed inside one subprocess affecting the next.

### Diagnostics without echo relays

Prefer:

```python
print(step_name, result.returncode, file=sys.stderr)
```

or a structured JSON/JUnit/evidence record over a chain of `echo` statements.

For human-readable argv diagnostics, `shlex.join(command.argv)` is appropriate. It is a display representation only; do not feed the joined string back through a shell.

### Boolean composition

Simple shell operators have direct Python equivalents:

| Shell idea | Python |
| --- | --- |
| `a && b` | run `b` only if `a.returncode == 0` |
| `a \|\| b` | run `b` only if `a.returncode != 0` |
| `$?` | `result.returncode` |
| `export X=v` for a child | `env={**os.environ, "X": "v"}` |
| `echo ...` | `print(...)` |
| `exit N` | `raise SystemExit(N)` / `sys.exit(N)` |
| temporary state | `TemporaryDirectory`, Python variables, explicit files |
| shell command string | structured `Command.argv` |

### What stays outside #1

The repository does not add:

- a DAG/workflow engine;
- retries/backoff orchestration;
- parallel job scheduling;
- stdin pipelines between processes;
- process-tree supervision;
- shell syntax parsing.

Those should be added only when a real consumer needs a contract stronger than ordinary Python control flow.

### Measured behavior

`tests/test_stdlib_surfaces.py` (staged execution) verifies:

- ordered steps stop after the first non-zero result;
- later side effects are absent after failure;
- `0 / 1 / 2` can be propagated distinctly without parsing prose;
- environment mappings are explicit and child mutations do not leak to the parent;
- stdout can be parsed into a Python value and carried to the next step;
- temporary files can act as bounded handoff artifacts;
- shell execution is unnecessary for conditional sequencing.

The same tests run on Windows and macOS portability lanes.

## Minimal transport and observation surface

Do not begin with a custom API or MCP server when a simpler observable surface already exposes the needed information.

For read-only retrieval, prefer the least expensive interface that preserves the information and failure state you need.

### Escalation ladder

1. **Python value / local file / static artifact**
   - Read it directly with `pathlib`, `json`, `csv`, `zipfile`, etc.
2. **Raw document over HTTP**
   - Use `urllib.request` from the standard library or an existing `curl`.
   - If the whole HTML/text document is the useful payload, keep it whole.
3. **Generic local parsing**
   - Use `html.parser`, `json`, `csv`, `xml.etree.ElementTree`, regular expressions only where appropriate, or an existing repository parser.
   - Extract only when a consumer actually benefits from structure.
4. **Official HTTP API**
   - Escalate when authentication, stable field schemas, pagination, rate-limit semantics, server-side filtering/search, mutation, or expensive server-side computation are real requirements.
5. **MCP / richer tool protocol**
   - Escalate when tool discovery, typed tool invocation, sessions/resources/prompts, capability negotiation, or agent integration is itself part of the contract.

An API or MCP endpoint is valuable when it adds a contract. It is unnecessary overhead when it merely re-publishes the same complete document without adding auth, mutation, filtering, stability, or computation.

### Full documents are legitimate machine interfaces

A static HTML page is already structured data.

For a small/read-only site, this can be enough:

```python
from urllib.request import urlopen

with urlopen(url, timeout=10) as response:  # seconds
    html = response.read().decode("utf-8")
```

A human can read it. An AI can read it. A parser can inspect it later if needed.

Do not create a JSON API solely because JSON feels more machine-oriented if the existing HTML already contains all required information and its layout is sufficiently stable for the use case.

### Parse only as far as needed

If a consumer only needs headings, a tiny `html.parser.HTMLParser` subclass can extract headings without introducing a web framework, browser, DOM package, or server API.

If the repository already has a canonical parser—such as the shared markdown/HTML helpers—reuse it instead of duplicating parsing logic.

The escalation is therefore:

`raw bytes/text -> generic parser -> domain parser -> API/MCP only when the contract requires it`.

### Failure is also information

“No result” and “request failed” should remain observable states.

Examples:

- HTTP 404: resource does not exist at that path.
- HTTP 401/403: authentication/authorization is required or denied.
- HTTP 429: rate policy is active.
- HTTP 5xx: upstream/server failure.
- curl non-zero: transport/tool-level failure.
- subprocess launch failure: local executable/environment problem.

Do not turn every failure into an empty successful payload.

For a read-only probe, returning/recording the original status may be more useful than inventing a retrying abstraction.

### Logging before shell echo conventions

Do not build shell-specific timestamp/level prefixes when Python is already the orchestration layer.

Use `logging`:

```python
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("probe")
logger.info("fetch_complete")
```

This gives timestamp, level, logger identity and message without a chain of `date`, `echo`, environment variables and exit-code relays.

For machine evidence, prefer JSON/JSONL/JUnit or another already-defined structured record rather than parsing human log text.

### Cost model

Each extra interface has two costs:

- **producer cost**: implementation, schema/versioning, auth, hosting, logs, compatibility, tests;
- **consumer cost**: client code, protocol knowledge, auth/session setup, retries, parsing and failure handling.

Choose API/MCP when those costs buy an actual contract.

For a public static technical report, documentation site, fixture, or small index, direct document retrieval may be the more maintainable interface.

### Boundaries

This is not an argument against APIs or MCP.

Use an API when:
- callers need stable structured fields independent of presentation;
- only a subset of a large dataset should cross the network;
- server-side search/filtering/aggregation materially reduces work;
- authentication/authorization or mutation is required;
- rate limits, cursors, transactions, or consistency semantics matter.

Use MCP when:
- the agent-facing tool protocol itself is valuable;
- multiple typed operations need discovery and consistent invocation;
- resources/prompts/tool schemas or session state are part of the product contract.

Otherwise, do not manufacture protocol layers before the simpler surface fails a real requirement.

### Evidence in PR #1

`tests/test_stdlib_surfaces.py` (observation path) verifies with only the standard library:

- a static HTML document can be fetched in full over real localhost HTTP;
- the same document can be minimally inspected with `html.parser`;
- a missing path remains a real HTTP 404 rather than an empty success;
- stdlib logging emits level/logger/message metadata without shell echo plumbing.

These tests demonstrate the decision boundary; `cli_args.py` itself gains no HTTP or HTML-specific API.
