"""Command line entry point."""

import argparse
import json
import sys
from pathlib import Path

from .audit import Audit, Plan, Verdict, audit, inconclusive
from .report import to_json, to_text
from .sandbox import DockerProvider
from .task import TaskError, load_task

EXIT_SEALED = 0
EXIT_PROBLEM = 1
EXIT_INCONCLUSIVE = 3  # argparse uses 2 for bad arguments


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="forkdiff", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("audit", help="check whether a Harbor task can be trusted")
    command.add_argument("task", type=Path, help="Harbor task folder")
    command.add_argument("--runs", type=int, default=Plan.runs, help="default: %(default)s")
    command.add_argument(
        "--isolation-runs",
        type=int,
        default=Plan.isolation_runs,
        help="runs with the network off, and again with the clock shifted (default: %(default)s)",
    )
    command.add_argument(
        "--cheat-runs", type=int, default=Plan.cheat_runs, help="runs per cheat (default: %(default)s)"
    )
    command.add_argument("--json", type=Path, metavar="FILE", help="also write every trial here")
    command.add_argument("--quiet", action="store_true", help="hide progress")
    args = parser.parse_args(argv)

    try:
        plan = Plan(args.runs, args.isolation_runs, args.cheat_runs)
    except ValueError as exc:
        parser.error(str(exc))

    result = _audit(args.task, plan, args.quiet)
    print(to_text(result))
    if args.json:
        args.json.write_text(json.dumps(to_json(result), indent=2) + "\n")
    return _exit_code(result)


def _audit(path: Path, plan: Plan, quiet: bool) -> Audit:
    try:
        task = load_task(path)
    except TaskError as exc:
        return inconclusive(str(path), str(exc))

    def progress(message: str) -> None:
        if not quiet:
            print(message, file=sys.stderr, flush=True)

    provider = DockerProvider(task)
    try:
        return audit(task, provider, plan, progress)
    finally:
        provider.cleanup()


def _exit_code(result: Audit) -> int:
    if result.verdicts == [Verdict.SEALED]:
        return EXIT_SEALED
    if result.verdicts == [Verdict.INCONCLUSIVE]:
        return EXIT_INCONCLUSIVE
    return EXIT_PROBLEM
