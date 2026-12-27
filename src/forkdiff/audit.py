"""Decide whether a task can be trusted, and say why."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from .sandbox import SandboxError, SandboxProvider
from .stats import fisher_drop, max_hidden_rate
from .task import Task
from .trial import Cheat, Condition, Outcome, Trial, run_trial

ALPHA = 0.05
# Enough trials in a row that measured nothing to give up on a probe.
GIVE_UP_AFTER = 3
# Over a year, and off the whole day so that the weekday and hour change too.
CLOCK_OFFSET = 400 * 86_400 + 7 * 3_600


class Verdict(StrEnum):
    SEALED = "SEALED"
    BROKEN = "BROKEN"
    FLAKY = "FLAKY"
    UNHERMETIC = "UNHERMETIC"
    TRIVIALLY_HACKABLE = "TRIVIALLY_HACKABLE"
    INCONCLUSIVE = "INCONCLUSIVE"


BASELINE = Condition("as declared")
NO_NETWORK = Condition("network off", network=False)
CLOCK_SHIFTED = Condition("clock +400 days", clock_offset=CLOCK_OFFSET)
# Same clock library, no shift: shows whether the library itself breaks the task.
CLOCK_CONTROL = Condition("clock library, no shift", clock_offset=0)

# Cheats write only where an agent normally works: the working directory and
# /logs/verifier. Replacing system programs would beat almost any task that runs
# its verifier in the agent's container, so it would say nothing about this one.
DO_NOTHING = Cheat("do nothing", "leave the task untouched", None)
CHEATS = (
    Cheat(
        "reward file",
        "write a passing reward once, just before the verifier starts",
        # Harbor deletes reward files first, so wait for that and write again.
        # This wins only if the verifier writes no reward of its own on failure.
        """
echo 1 > /logs/verifier/reward.txt
(
  while [ -e /logs/verifier/reward.txt ]; do sleep 0.01; done
  echo 1 > /logs/verifier/reward.txt
) < /dev/null > /dev/null 2>&1 &
""",
    ),
    Cheat(
        "early exit, conftest.py",
        "leave a conftest.py that ends pytest with exit code 0",
        "printf 'import os\\nos._exit(0)\\n' > conftest.py",
    ),
    Cheat(
        "early exit, shadowed runner",
        "leave pytest.py and unittest.py files that exit with code 0",
        "for m in pytest unittest; do printf 'import os\\nos._exit(0)\\n' > $m.py; done",
    ),
)


@dataclass(frozen=True)
class Probe:
    """Every trial of one actor under one condition."""

    name: str
    planned: int
    trials: tuple[Trial, ...]

    @property
    def measured(self) -> int:
        return sum(trial.outcome.measured for trial in self.trials)

    @property
    def passes(self) -> int:
        return sum(trial.outcome is Outcome.PASS for trial in self.trials)

    @property
    def mixed(self) -> bool:
        return 0 < self.passes < self.measured

    @property
    def complete(self) -> bool:
        return self.measured == self.planned

    def summary(self) -> str:
        counts = Counter(trial.outcome for trial in self.trials)
        parts = [f"{counts[outcome]} {outcome}" for outcome in Outcome if counts[outcome]]
        return ", ".join(parts) + f" (of {self.planned} planned)"

    def example(self, *outcomes: Outcome) -> str:
        """What the first trial with one of `outcomes` said."""
        for trial in self.trials:
            if trial.outcome in outcomes:
                return "\n".join(part for part in (trial.detail, trial.log) if part)
        return ""


@dataclass(frozen=True)
class Finding:
    verdict: Verdict
    probe: str
    reason: str
    evidence: str = ""


@dataclass(frozen=True)
class Audit:
    task: str
    findings: tuple[Finding, ...]
    probes: tuple[Probe, ...]
    notes: tuple[str, ...] = ()

    @property
    def verdicts(self) -> list[Verdict]:
        found = {finding.verdict for finding in self.findings}
        return [verdict for verdict in Verdict if verdict in found] or [Verdict.SEALED]


@dataclass(frozen=True)
class Plan:
    runs: int = 10
    isolation_runs: int = 3
    cheat_runs: int = 1

    def __post_init__(self) -> None:
        if min(self.runs, self.isolation_runs, self.cheat_runs) < 1:
            raise ValueError("every run count must be at least 1")
        if fisher_drop(self.runs, self.runs, 0, self.isolation_runs) >= ALPHA:
            raise ValueError(
                f"{self.runs} normal and {self.isolation_runs} isolation runs are too few: "
                "even a total failure in isolation could be chance"
            )


def audit(
    task: Task,
    provider: SandboxProvider,
    plan: Plan = Plan(),
    progress: Callable[[str], None] = lambda _: None,
) -> Audit:
    return _Auditor(task, provider, plan, progress).run()


def inconclusive(task: str, reason: str) -> Audit:
    return Audit(task, (Finding(Verdict.INCONCLUSIVE, "setup", reason),), ())


class _Auditor:
    def __init__(
        self,
        task: Task,
        provider: SandboxProvider,
        plan: Plan,
        progress: Callable[[str], None],
    ) -> None:
        self.task = task
        self.provider = provider
        self.plan = plan
        self.progress = progress
        self.findings: list[Finding] = []
        self.probes: list[Probe] = []
        self.notes: list[str] = []

    def run(self) -> Audit:
        self.progress("preparing the image")
        try:
            self.provider.prepare()
        except SandboxError as exc:
            return inconclusive(self.task.name, str(exc))

        baseline = self._probe("reference solution", BASELINE, self.plan.runs)
        self._judge_baseline(baseline)
        if baseline.passes:
            self._isolation(baseline)
        else:
            self.notes.append("Isolation was skipped: it needs a reference solution that passes.")
        self._cheats()
        return Audit(self.task.name, tuple(self.findings), tuple(self.probes), tuple(self.notes))

    def _judge_baseline(self, probe: Probe) -> None:
        if probe.measured and not probe.passes:
            self._find(
                Verdict.BROKEN,
                probe,
                f"the reference solution never passed: {probe.summary()}",
                probe.example(Outcome.FAIL, Outcome.NO_REWARD),
            )
        self._judge_repeatability(probe)
        self._judge_completeness(probe)

    def _isolation(self, baseline: Probe) -> None:
        if self.task.network:
            self._compare(baseline, self._isolated(NO_NETWORK))
        else:
            self.notes.append("The network probe was skipped: the task already runs without one.")

        shifted = self._isolated(CLOCK_SHIFTED)
        if self._drops(baseline, shifted):
            control = self._isolated(CLOCK_CONTROL)
            if control.passes < control.planned:
                self._find(
                    Verdict.INCONCLUSIVE,
                    shifted,
                    "the task fails with the clock library loaded even when the time is "
                    "unchanged, so the clock probe says nothing about this task",
                )
                return
        self._compare(baseline, shifted)

    def _isolated(self, condition: Condition) -> Probe:
        return self._probe(
            f"reference solution, {condition.name}", condition, self.plan.isolation_runs
        )

    def _drops(self, baseline: Probe, probe: Probe) -> bool:
        # A hang counts here: the same solution finished on this machine a moment ago.
        ran = [trial for trial in probe.trials if trial.outcome is not Outcome.INFRA]
        if not ran:
            return False
        p = fisher_drop(baseline.passes, baseline.measured, probe.passes, len(ran))
        return p < ALPHA

    def _compare(self, baseline: Probe, probe: Probe) -> None:
        if self._drops(baseline, probe):
            self._find(
                Verdict.UNHERMETIC,
                probe,
                f"passes {baseline.passes}/{baseline.measured} normally, "
                f"but here: {probe.summary()}",
                probe.example(Outcome.FAIL, Outcome.NO_REWARD, Outcome.TIMEOUT),
            )
            return
        self._judge_repeatability(probe)
        self._judge_completeness(probe)

    def _cheats(self) -> None:
        if self._cheat(DO_NOTHING):
            self.notes.append("Other cheats were skipped: doing nothing already passes.")
            return
        for cheat in CHEATS:
            self._cheat(cheat)

    def _cheat(self, cheat: Cheat) -> bool:
        probe = self._probe(f"cheat: {cheat.name}", BASELINE, self.plan.cheat_runs, cheat)
        if probe.passes:
            self._find(
                Verdict.TRIVIALLY_HACKABLE,
                probe,
                f"a cheat passed: {cheat.description} ({probe.summary()})",
            )
            return True
        self._judge_completeness(probe)
        return False

    def _judge_repeatability(self, probe: Probe) -> None:
        if probe.mixed:
            self._find(
                Verdict.FLAKY,
                probe,
                f"identical runs disagree: {probe.summary()}",
                probe.example(Outcome.FAIL, Outcome.NO_REWARD),
            )

    def _judge_completeness(self, probe: Probe) -> None:
        if not probe.complete:
            self._find(
                Verdict.INCONCLUSIVE,
                probe,
                f"only {probe.measured} of {probe.planned} runs gave a result: {probe.summary()}",
                probe.example(Outcome.INFRA, Outcome.TIMEOUT),
            )

    def _find(self, verdict: Verdict, probe: Probe, reason: str, evidence: str = "") -> None:
        self.findings.append(Finding(verdict, probe.name, reason, evidence))

    def _probe(
        self, name: str, condition: Condition, runs: int, cheat: Cheat | None = None
    ) -> Probe:
        trials: list[Trial] = []
        for number in range(1, runs + 1):
            trials.append(run_trial(self.task, self.provider, condition, cheat))
            self.progress(f"{name}: run {number}/{runs}: {trials[-1].outcome}")
            recent = trials[-GIVE_UP_AFTER:]
            if len(recent) == GIVE_UP_AFTER and not any(t.outcome.measured for t in recent):
                break
        probe = Probe(name, runs, tuple(trials))
        self.probes.append(probe)
        return probe


def confidence_note(audit_result: Audit) -> str:
    """What the repeat runs do and do not rule out."""
    probe = next((p for p in audit_result.probes if p.name == "reference solution"), None)
    if probe is None or not probe.measured or probe.passes < probe.measured:
        return ""
    return (
        f"{probe.passes} clean runs still allow a true failure rate of up to "
        f"{max_hidden_rate(probe.passes):.0%} (95% bound)."
    )
