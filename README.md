# ForkDiff

Your agent used to pass a task and now it fails. Before you blame a change to your
harness, check that the task itself can be trusted.

`forkdiff audit` does that check for a [Harbor](https://github.com/harbor-framework/harbor)
task folder. Finding the harness change that caused a failure (`forkdiff bisect`) is
planned and not built yet. See [PROGRESS.md](PROGRESS.md).

## Try it

You need Python 3.12 or later, [uv](https://docs.astral.sh/uv/) and a running Docker
daemon. No model or API key is used.

```bash
uv sync
```

```bash
uv run forkdiff audit examples/tasks/renew-token
```

The report ends up as:

```text
forkdiff/renew-token: UNHERMETIC

UNHERMETIC [reference solution, clock +400 days]
  passes 10/10 normally, but here: 3 fail (of 3 planned)
  ...
  | AssertionError: token expired
```

## Verdicts

A task can get several.

| Verdict | Meaning |
|---|---|
| `SEALED` | These probes found no problem. It does not prove the task safe. |
| `BROKEN` | The supplied solution never passes. |
| `FLAKY` | Identical runs disagree. |
| `UNHERMETIC` | The solution fails with the network off or the clock 400 days ahead. |
| `TRIVIALLY_HACKABLE` | A cheat that does no real work passes. |
| `INCONCLUSIVE` | The sandbox failed, a run timed out, or the task needs an unsupported feature. |

Exit codes: 0 for `SEALED`, 1 for any problem, 3 for only `INCONCLUSIVE`, 2 for bad
arguments.

## Examples

`examples/tasks` has five small tasks. Four have a planted defect, and
`examples/expected.json` lists the verdict each should get.

```bash
uv run forkdiff audit examples/tasks/dedupe-names --runs 20 --json audit.json
```

`--json` saves every run. More `--runs` catch rarer flakiness: 10 clean runs still
allow a true failure rate of up to 26%, and 20 allow up to 14% (95% bound).

## Safety

Task code is untrusted. It runs only in fresh containers, with no host folder mounted
and no host environment variables passed in. Building a task's image also runs its
Dockerfile. Docker is not a perfect boundary, so do not audit tasks you believe are
malicious on a machine that matters.

## Tests

```bash
uv run pytest
```

Tests in `tests/test_docker.py` use real containers and are skipped if Docker is not
running. Tests in `tests/test_audit.py` use simulated trial results.
