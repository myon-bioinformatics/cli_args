# CLI argument patterns worth preserving

This repository treats command-line options as reusable **behavior contracts**, not as trivia.
The goal is to prefer options that improve readability, determinism, failure handling, machine parsing,
or safe filename/value transport.

Use four evidence labels consistently:

- **Host-real**: executed on the CI host.
- **Container-real**: executed inside the pinned test image.
- **System-service-real**: executed against the real backing service/state.
- **Construct-only**: exact argv is fixed, but the tool/service is not claimed as exercised.

## Selection: ask the CLI to select exactly what you mean

| Tool | Pattern | Why it is useful |
|---|---|---|
| `sed` | `-n '4,6p'` | Print only a numeric line range instead of post-filtering output. |
| `sed` (GNU) | `-n '4,+2p'` | Express "this line and the next N lines" directly. |
| `grep` | `-F -x -m 1 -- PATTERN FILE` | Literal match + whole-line match + bounded work + explicit option boundary. |
| pytest | `-k "expr"`, `--tb=short`, `--maxfail=1` | Select relevant tests, shorten diagnostics, and stop early when appropriate. |
| Playwright | `--grep`, `--project=chromium`, `--list`, `--last-failed` | Select tests/projects or collect/rerun without broad execution. |
| markdown converter tools | `--case GLOB` (repeat for OR), `--exclude GLOB`, `--list` | Select evaluation cases by key/id glob before any conversion runs; duplicates and an empty selection are errors. Now shared as `add_selection_arguments` / `select_keys` in this repository. |

Official references:
- GNU sed: https://www.gnu.org/software/sed/manual/sed.html
- GNU grep: https://www.gnu.org/software/grep/manual/grep.html
- pytest: https://docs.pytest.org/
- Playwright Test CLI: https://playwright.dev/docs/test-cli

## Machine-readable output: do not scrape human presentation when a contract exists

| Tool | Pattern | Why it is useful |
|---|---|---|
| Git | `status --porcelain=v2 -z --branch` | Stable status format with NUL-safe paths and branch metadata. |
| Git | `for-each-ref --format=... --sort=...` | Ask Git to format refs directly; `%00` can emit NUL. |
| Git | `ls-files -z` | NUL-safe tracked path output. |
| curl | `--write-out '%{http_code}'` | Emit request metadata explicitly instead of parsing verbose text. |
| gh | `api --jq ...` | Filter structured API output at the CLI boundary. |

Official references:
- Git status: https://git-scm.com/docs/git-status
- Git for-each-ref: https://git-scm.com/docs/git-for-each-ref
- curl: https://curl.se/docs/manpage.html
- GitHub CLI API: https://cli.github.com/manual/gh_api

## Safe filename/value transport: prefer NUL when newline or spaces are data

| Tool | Pattern | Why it is useful |
|---|---|---|
| `find` | `-print0` | Filename records are terminated by NUL, not whitespace/newline. |
| `xargs` | `-0` / `--null` | Consume NUL records without interpreting quotes/backslashes specially. |
| `xargs` | `-a FILE` / `--arg-file=FILE` | Read arguments from a file while leaving child stdin independent. |
| `sort` | `-z` | Sort NUL-terminated records. |
| `grep` | `-Z` | NUL-terminate printed filenames. |

The safe pipeline idea is:

`find ... -print0` -> NUL-aware consumer such as `xargs -0`, `sort -z`, or another parser.

Official references:
- GNU findutils safe filenames: https://www.gnu.org/software/findutils/manual/html_node/find_html/Safe-File-Name-Handling.html
- GNU xargs options: https://www.gnu.org/software/findutils/manual/html_node/find_html/xargs-options.html

## Failure behavior: make failure intentional and machine-visible

| Tool | Pattern | Why it is useful |
|---|---|---|
| curl | `--fail-with-body` | Keep an HTTP error body while still returning a failing exit status. |
| curl | `--fail-early` | Stop a multi-transfer invocation at the first transfer failure. |
| pytest | `--maxfail=1` | Bound follow-on noise after a meaningful failure. |
| Playwright | `--forbid-only` | Turn accidental `test.only` into a CI failure. |
| Playwright | `--last-failed` | Rerun the failure set instead of rediscovering it manually. |

A good automation option usually does one of these:
1. makes success/failure explicit;
2. bounds work;
3. produces stable machine output;
4. preserves data characters exactly;
5. avoids shell quoting/splitting;
6. exposes provenance or selection directly.

## Exit-code contracts: let status mean something

For automation, "nothing printed" and "nothing changed" should not be inferred from prose when the CLI already
defines an exit contract.

| Tool | Pattern | Useful contract |
|---|---|---|
| Git | `diff --quiet --no-ext-diff --no-textconv -- PATH` | exit 0 = no diff, exit 1 = diff; no human diff text needs parsing. |
| Git | `ls-files --error-unmatch -- PATH` | exit 0 = tracked/index match, exit 1 = not present in the index. |
| `grep` | `-q` | match/no-match can be used as a branch condition without output. |
| `sort` | `-C` | validate ordering without printing the sorted data. |
| `xargs` | `-r` / `--no-run-if-empty` | empty input does not invoke the child command at all. |
| pytest | `--collect-only -q` | inspect/select the test set without executing tests. |
| pytest | `--maxfail=1` | bound noisy follow-on failures while preserving a failing exit status. |

Official references:
- Git diff options: https://git-scm.com/docs/diff-options
- Git ls-files: https://git-scm.com/docs/git-ls-files
- pytest reference: https://docs.pytest.org/en/stable/reference/reference.html
- GNU grep: https://www.gnu.org/software/grep/manual/grep.html
- GNU coreutils sort: https://www.gnu.org/software/coreutils/manual/coreutils.html
- GNU xargs: https://www.gnu.org/software/findutils/manual/html_node/find_html/xargs-options.html

## Reproducibility and isolation: make policy visible in argv

Useful command options can carry operational policy directly, which is much easier to audit than hidden shell
state or environment assumptions.

| Tool | Pattern | Why it matters |
|---|---|---|
| GNU tar | `--sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner` | normalize order, timestamps and ownership for reproducible archives. |
| gzip | `-n` / `--no-name` | omit original filename/timestamp metadata from compressed output. |
| Docker | `--pull=never` | require the already-built local image; never hide a registry pull. |
| Docker | `--network=none` | make "this test does not need network" an executable policy. |
| Docker | `--read-only --tmpfs /tmp:...` | read-only root filesystem with an explicit bounded writable scratch area. |

The Docker evidence in this repository combines those flags with the locally-built test image. The test succeeds
only if the local image is sufficient, the root filesystem can stay read-only, and the declared tmpfs provides the
required scratch write.

Official references:
- Docker run: https://docs.docker.com/reference/cli/docker/container/run/
- GNU tar reproducibility: https://www.gnu.org/software/tar/manual/html_node/Reproducibility.html
- GNU gzip: https://www.gnu.org/software/gzip/manual/gzip.html

## Modern search tools: keep the same machine-oriented philosophy

Modern CLIs often expose structured output that is safer than parsing their default terminal presentation.

| Tool | Pattern | Why it is useful |
|---|---|---|
| ripgrep | `--json PATTERN PATH` | emit structured begin/match/end/summary events as JSON Lines. |
| ripgrep | `-0 -l PATTERN PATH` | emit matching filenames with NUL terminators. |

This complements classic `grep -Z` / `find -print0`: newer tools should not cause the project to abandon the
same machine-readable and NUL-safe contracts.

Reference:
- ripgrep guide/source: https://github.com/BurntSushi/ripgrep

## Batch / stdin-oriented options

Some excellent CLI features require non-interactive stdin or a batch protocol:

- Git `--pathspec-from-file=- --pathspec-file-nul`
- Git `cat-file --batch-command --buffer -Z`
- `xargs -0` from stdin

These are valuable, but `cli_args` must not claim them as real execution until its runtime contract deliberately
supports bounded stdin/batch input. **Current evidence:** real Git NUL-separated `--pathspec-from-file=- --pathspec-file-nul` and a finite `cat-file --batch-command --buffer -Z` transaction run via `run_command(stdin=bytes)`. Persistent bidirectional sessions and unlimited streaming remain **unverified**, not implied by finite batch success.

## Rule of thumb for AI coding

Prefer, in order:

1. an existing machine-oriented option from the target CLI;
2. Python stdlib when it already expresses the operation safely;
3. a thin `Command` argv wrapper;
4. only then custom parsing, shell glue, or a new abstraction.

The repository should keep adding obscure-but-useful options when they improve reliability, readability,
or reproducibility—not merely because they are uncommon.


## Testing CLIs: one invocation shape for the fleet

Tests across the repositories hand-roll `subprocess.run([sys.executable, script, ...])` plus `json.loads` on the captured streams (measured 2026-11-23: 48 test files in Aoi, 10 in markdown and 6 in gh_identity call `subprocess.run` directly). `run_cli(target, *args, python_options=...)` in cli_args is the shared shape (`python_options` is an ordered, finite `Sequence` of interpreter flags such as `("-S",)` for stdlib-only converter runs; a `str` / set / generator is rejected): argv is assembled by `Command`, nonzero exits are results, `.json()` reads the stdout payload and `.error()` reads the stderr error object. Adopt it for tests that invoke the repository's own Python CLIs; tests that drive git, docker or other external tools keep their own invocations.

## Patterns recovered from existing investigation/test commands

These entries came from commands already used in this PR or the shared Git inspector;
only the missing catalog entries and focused execution evidence are added. There is no new runtime preset.

| Existing pattern | Practical use | Evidence / scope |
|---|---|---|
| curl `--disable` as the first argument | Ignore default curlrc so local configuration does not silently inject options. | Host-real: a temporary CURL_HOME adds a header without the flag; the flag suppresses that header in a local HTTP trace. |
| curl `--noproxy '*' --max-time 5 --silent --show-error` | Keep a localhost fixture independent of inherited proxy settings; bound the transfer (5 s here) while retaining errors. | Host-real: local transfer succeeds with an intentionally unusable inherited proxy. Existing HTTP failure tests check exit 22. The outer Python timeout is separate; this does not isolate all curl environment variables. |
| curl `--trace-ascii FILE` | Retain request/response diagnostics when a transfer contract needs inspection. | Host-real: synthetic localhost request headers confirm config suppression. Traces may contain headers/body credentials; this fixture uses no credentials. Not a structured domain API. |
| pytest `--override-ini addopts=` | Clear project addopts for a deliberately controlled child test invocation. | Host-real: project `--maxfail=1` stops after one failure; the override executes both failing cases. It does not clear PYTEST_ADDOPTS, plugins or conftest. |
| Git `ls-files -z --cached --others --exclude-standard` | Include tracked and untracked-but-not-ignored files without writing a directory walker or ignore parser. | Host-real: tracked/Unicode/spaced untracked files are returned; ignored file is excluded. CLI record order is not promised as sorted; consumers sort explicitly when required. |
| Git `--no-optional-locks status --porcelain=v2 -z --untracked-files=all` | Observe individual untracked files while suppressing optional index refresh/locking. | Host-real: an existing index.lock and index bytes remain unchanged. This is not a general read-only enforcement switch for arbitrary Git subcommands. |
| Docker `inspect --format ...`, Compose repeated `-f FILE` | Select image metadata / layer configuration using existing Docker grammar. | Existing Docker-real tests assert WorkingDir/environment and real Compose config services. No general template engine is added here. |
| FFmpeg `-nostdin -hide_banner -loglevel error -f lavfi ... -f null -` | Run a bounded synthetic media probe without interactive stdin or an output artifact. | Existing container-real lavfi-to-null test; this is not evidence for all media formats/codecs. |
| `cli_args` `node_command` / `run_node` / `node_or_command` | Keep Node entrypoints on the same argv contract as other CLIs: `[node, *node_flags, script, *args]`, opt-in auto-wrap for `.js`/`.cjs`/`.mjs`, explicit `node`/`CLI_ARGS_NODE` fail closed, Node 26+ probe. | Host-real: [tests/test_node_bridge.py](../tests/test_node_bridge.py) on Node 26 and latest in CI (Ubuntu/Windows/macOS); Windows/macOS portability lane. |
| `vendor/py_launch.cjs` → `cli_args.py` | Inverse bridge: Node hosts call vendored `py_launch.cjs` (`run` / `call` / CLI `--env-var CLI_ARGS_PYTHON -- cli_args.py run`/`render`), no per-tool `.cjs` wrapper, no nested Node, exit 2 on launcher/request errors. | [tests/cli_args.test.cjs](../tests/cli_args.test.cjs) in CI `test` (Ubuntu) and `portability` (desktop); Python contract in [tests/test_cli_args_main.py](../tests/test_cli_args_main.py). |

Origins:
- [Host tests](../tests/test_host_commands.py) already use curl configuration/proxy controls and pytest addopts override.
- [Shared inspector baseline](https://github.com/myon-bioinformatics/myon-bioinformatics/blob/a06641024a782af31bdb51fb0e0d6a1ea21995d0/git_inspector.py)
  uses the tracked + untracked + ignored boundary and optional-lock suppression.
- [The same file's exit-code and config section](../tests/test_host_commands.py) exercises the config/ignore/locking behaviors above.
- [Docker evidence](../tests/test_docker_integration.py) and [FFmpeg evidence](../tests/test_container_commands.py)
  already existed; the catalog now makes those options discoverable.

Official references:
- [curl options](https://curl.se/docs/manpage.html)
- [pytest addopts / override-ini](https://docs.pytest.org/en/stable/reference/reference.html)
- [Git global options](https://git-scm.com/docs/git)
- [Git ls-files](https://git-scm.com/docs/git-ls-files)
- [Git status](https://git-scm.com/docs/git-status)
- [Docker inspect](https://docs.docker.com/reference/cli/docker/inspect/)
- [Docker Compose](https://docs.docker.com/reference/cli/docker/compose/)
- [FFmpeg options](https://ffmpeg.org/ffmpeg.html)

Do not add every useful flag as a cli_args method. Keep argv construction generic and keep
new tests tied to a real ambiguity, environment dependency or observable result.

## Org-wide option vocabulary (measured 2026-11-22)

`python -S scripts/survey_cli_surfaces.py CLONES_DIR` re-measures this section from one checkout per
repository (`--json --output survey.json` keeps the per-file facts). The 2026-11-22 run covered the 29
public, non-archived `myon-bioinformatics` repositories: **376 Python files build a parser**, and every
repository has at least one. The 2026-11-07 run found 469 files in 24 repositories; files were merged
and removed in between, so the two totals do not compare one to one.

The survey now also counts a parser built from an `ArgumentParser` subclass or from
`cli_args.make_parser`. Before that change it missed 7 of the 376 files, among them
`nvd_nist_known_vulns.py` and `xprobe/scripts/xprobe_cli.py`, the CLIs that had adopted the shared contract.

| Measured fact | Files | Repos | Without `help=` | What cli_args offers |
|---|---:|---:|---:|---|
| `--out` | 74 | 14 | 55 | `add_output_arguments` keeps `--output`; `--out` is the older spelling |
| `--output` | 63 | 17 | 49 | `add_output_arguments(parser)` |
| boolean `--json` | 46 | 18 | 10 | `add_output_arguments(parser, json_flag=True)` adds `--json` as sugar for `--format json` |
| `--root` | 37 | 10 | 27 | caller-defined; pass a `Path` type and a help line |
| `--timeout` | 15 | 11 | 4 | `add_execution_arguments` (`positive_seconds`) |
| `--format` | 27 | 17 | 16 | 18 different `choices` sets; three files use exactly `text\|json` (OnTautoLogy, TaxOntOy, nvd_nist_known_vulns) |
| `--dry-run` | 6 | 6 | 0 | `add_execution_arguments` |

Exit codes written as literals: `0` in 244 files, `1` in 105, `2` in 85, `3` in 8, then a long tail
(`4` to `9`, `17`, sysexits `65`/`66`/`70`). Three CLIs reached the same shape independently after
[cli_args #29](https://github.com/myon-bioinformatics/cli_args/issues/29) and each wrote its own copy:

| Repository | Pre-parse `--format json` scan | Usage error as JSON | `3` means | Record keys |
|---|---|---|---|---|
| `yourself/scripts/yourself_cli.py` | yes (abbreviations too) | yes, on stdout | partial observations | `schema_version`, `error{code,message,exit_code}` |
| `xprobe/scripts/xprobe_cli.py` | — | yes, on stderr | truncated JUnit report | `ok`, `code`, `error`, `exit`, `message` |
| `nvd_nist_known_vulns/nvd_nist_known_vulns.py` | yes | yes, on stderr | — | `category`, `error`, `exit_code`, `message`, `schema`, `status` |
| `gh_identity pr-checks` | — | — | pending / timeout | — |

The shared contract now lives here so the next CLI does not write a fourth variant:

- `EXIT_OK` / `EXIT_FAILURE` / `EXIT_USAGE` / `EXIT_PARTIAL` = `0` / `1` / `2` / `3`. A child's status is data
  inside the output. `3` is never a usage error, so it cannot collide with argparse.
- `requested_format(argv)` reads the last `--format X` / `--format=X` before `--` from raw argv, because
  usage errors happen before argparse returns a namespace.
- `write_error(message, error="usage", exit_code=EXIT_USAGE, format=...)` writes one stderr line in text
  mode or one JSON object `{"ok": false, "error": CODE, "message": ..., "exit_code": N}` (sorted keys,
  extra keys allowed, never shadowing those four) and returns the exit code, so `return write_error(...)`
  is the whole failure path. stdout stays reserved for the successful document.
- `make_parser(json_errors=True)` routes argparse's own `error()` through `write_error` when the argv
  asked for `--format json`; text mode keeps the usual usage line. Typo hints (`suggest_unknown`, on by default) ride along in the JSON `message`.

`scripts/survey_cli_surfaces.py` itself uses all of them (Host-real: `tests/test_survey_cli_surfaces.py`).

What the survey does not claim: it reads `add_argument` calls statically, so options built in loops or
from tables are not counted, exit codes are only the integer literals, and CI commands are matched by
regex on workflow lines. Treat the numbers as a floor, not a census.
