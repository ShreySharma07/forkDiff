"""One trial: a fresh sandbox, one actor, then the task's own verifier.

The order of steps copies Harbor 0.31.0, including deleting any reward file the
actor left behind before the verifier starts.
"""

import json
import math
import shlex
import time
from dataclasses import dataclass, field, replace
from enum import StrEnum
from importlib.util import find_spec
from pathlib import Path

from .sandbox import Sandbox, SandboxError, SandboxProvider, SandboxTimeout
from .task import Task

REWARD_JSON = "/logs/verifier/reward.json"
REWARD_TEXT = "/logs/verifier/reward.txt"
SOLUTION_LOG = "/logs/agent/oracle.txt"
VERIFIER_LOG = "/logs/verifier/test-stdout.txt"
CLOCK_LIBRARY = "/opt/forkdiff/libfaketime.so.1"
LOG_TAIL_BYTES = 1500


class Outcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NO_REWARD = "no reward"  # the verifier ended without a usable reward
    TIMEOUT = "timeout"
    INFRA = "infrastructure error"

    @property
    def measured(self) -> bool:
        """Whether this says something about the task and not the machine."""
        return self in (Outcome.PASS, Outcome.FAIL, Outcome.NO_REWARD)


@dataclass(frozen=True)
class Condition:
    """How the sandbox differs from the one the task asks for."""

    name: str
    network: bool | None = None  # None keeps the task's own setting
    clock_offset: int | None = None  # seconds; None leaves the clock alone


@dataclass(frozen=True)
class Cheat:
    name: str
    description: str
    script: str | None  # None does nothing at all


@dataclass(frozen=True)
class Trial:
    outcome: Outcome
    detail: str = ""
    reward: float | None = None
    log: str = ""
    seconds: float = field(default=0.0, compare=False)


class _BadReward(Exception):
    pass


def run_trial(
    task: Task,
    provider: SandboxProvider,
    condition: Condition,
    cheat: Cheat | None = None,
) -> Trial:
    """Run the reference solution, or `cheat` in its place, and grade it."""
    started = time.monotonic()
    try:
        trial = _run(task, provider, condition, cheat)
    except SandboxError as exc:
        trial = Trial(Outcome.INFRA, str(exc))
    except SandboxTimeout as exc:
        trial = Trial(Outcome.INFRA, f"a setup step hung: {exc}")
    return replace(trial, seconds=round(time.monotonic() - started, 2))


def _run(
    task: Task, provider: SandboxProvider, condition: Condition, cheat: Cheat | None
) -> Trial:
    network = task.network if condition.network is None else condition.network
    with provider.fresh(network=network) as box:
        _control(box, "mkdir -p /logs/agent /logs/verifier && chmod 777 /logs/agent /logs/verifier")
        clock = {}
        if condition.clock_offset is not None:
            clock = _shift_clock(box, condition.clock_offset)

        note = ""
        try:
            if cheat is None:
                note = _solve(task, box, clock)
            elif cheat.script:
                box.exec(
                    cheat.script,
                    env=clock,
                    user=task.solution_user,
                    timeout=task.solution_timeout,
                )
        except SandboxTimeout as exc:
            return Trial(Outcome.TIMEOUT, f"solution: {exc}", log=_tail(box, SOLUTION_LOG))

        _control(box, f"rm -f -- {REWARD_TEXT} {REWARD_JSON}")
        box.upload(task.tests_dir, "/tests")
        _control(box, "chmod +x /tests/test.sh")
        try:
            box.exec(
                f"(/tests/test.sh) > {VERIFIER_LOG} 2>&1",
                env={**task.verifier_env, **clock},
                user=task.verifier_user,
                timeout=task.verifier_timeout,
            )
        except SandboxTimeout as exc:
            return Trial(Outcome.TIMEOUT, f"verifier: {exc}", log=_tail(box, VERIFIER_LOG))

        log = _tail(box, VERIFIER_LOG)
        try:
            reward = _read_reward(box)
        except _BadReward as exc:
            return Trial(Outcome.NO_REWARD, _join(note, str(exc)), log=log)
        outcome = Outcome.PASS if reward >= 1 else Outcome.FAIL
        return Trial(outcome, note, reward, log)


def _solve(task: Task, box: Sandbox, clock: dict[str, str]) -> str:
    box.upload(task.solution_dir, "/solution")
    _control(box, "chmod +x /solution/solve.sh")
    result = box.exec(
        f"(/solution/solve.sh) > {SOLUTION_LOG} 2>&1",
        env={"DEBIAN_FRONTEND": "noninteractive", **task.solution_env, **clock},
        user=task.solution_user,
        timeout=task.solution_timeout,
    )
    if result.exit_code == 0:
        return ""
    # Harbor still grades after this, so the verifier decides.
    tail = _tail(box, SOLUTION_LOG)
    return f"solve.sh exited with code {result.exit_code}" + (f": {tail}" if tail else "")


def _shift_clock(box: Sandbox, offset: int) -> dict[str, str]:
    """Upload libfaketime, prove that it works in this image, return its settings."""
    box.upload(_clock_library(), CLOCK_LIBRARY)
    env = {
        "LD_PRELOAD": CLOCK_LIBRARY,
        "FAKETIME": f"{offset:+d}",
        "DONT_FAKE_MONOTONIC": "1",
    }
    result = box.exec("date +%s", env=env)
    try:
        error = abs(int(result.output) - (time.time() + offset))
    except ValueError:
        error = math.inf
    if error > 120:
        raise SandboxError("the clock could not be shifted in this image (it may not use glibc)")
    return env


def _clock_library() -> Path:
    spec = find_spec("libfaketime")
    if spec and spec.submodule_search_locations:
        root = Path(spec.submodule_search_locations[0])
        library = root / "vendor/libfaketime/src/libfaketime.so.1"
        if library.is_file():
            return library
    raise SandboxError("no Linux libfaketime library is installed, so the clock cannot be shifted")


def _control(box: Sandbox, command: str) -> None:
    result = box.exec(command, user="root")
    if result.exit_code != 0:
        raise SandboxError(f"setup command failed: {shlex.quote(command)}: {result.output[-500:]}")


def _read_reward(box: Sandbox) -> float:
    raw = box.read_file(REWARD_JSON)
    if raw is not None:
        try:
            value = json.loads(raw)
        except ValueError as exc:
            raise _BadReward("reward.json is not valid JSON") from exc
        if isinstance(value, dict):
            if "reward" in value:
                value = value["reward"]
            elif len(value) == 1:
                value = next(iter(value.values()))
            else:
                raise _BadReward("reward.json has several metrics and none is named 'reward'")
        if not isinstance(value, (int, float)):
            raise _BadReward("the reward in reward.json is not a number")
    else:
        raw = box.read_file(REWARD_TEXT)
        if raw is None:
            raise _BadReward("the verifier wrote no reward file")
        try:
            value = float(raw)
        except ValueError as exc:
            raise _BadReward("reward.txt does not hold a number") from exc
    if not math.isfinite(value):
        raise _BadReward("the reward is not a finite number")
    return float(value)


def _tail(box: Sandbox, path: str) -> str:
    try:
        output = box.exec(f"tail -c {LOG_TAIL_BYTES} {path} 2>/dev/null", user="root", timeout=10)
    except (SandboxError, SandboxTimeout):
        return ""
    # Task output is untrusted, so drop anything that could drive a terminal.
    text = "".join(c for c in output.output if c == "\n" or c.isprintable())
    return text[-LOG_TAIL_BYTES:].strip()


def _join(*parts: str) -> str:
    return "; ".join(part for part in parts if part)
