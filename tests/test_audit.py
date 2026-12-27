"""Verdict logic on SIMULATED trials. No container runs here."""

from itertools import chain, repeat
from pathlib import Path

import pytest

import forkdiff.audit as audit_module
from forkdiff.audit import BASELINE, CLOCK_CONTROL, CLOCK_SHIFTED, NO_NETWORK, Plan, Verdict, audit
from forkdiff.report import to_text
from forkdiff.sandbox import SandboxError
from forkdiff.task import load_task
from forkdiff.trial import Outcome, Trial

PASS, FAIL, INFRA = Outcome.PASS, Outcome.FAIL, Outcome.INFRA
TASK = load_task(Path(__file__).parent.parent / "examples/tasks/sum-numbers")


class Provider:
    def prepare(self):
        pass


@pytest.fixture
def simulate(monkeypatch):
    """Audit with scripted outcomes; an actor that is not named behaves healthily."""

    def run(script=None, plan=Plan()):
        streams = {}

        def fake_trial(task, provider, condition, cheat):
            key = cheat.name if cheat else condition
            if key not in streams:
                outcomes = (script or {}).get(key, [])
                streams[key] = chain(outcomes, repeat(FAIL if cheat else PASS))
            return Trial(next(streams[key]))

        monkeypatch.setattr(audit_module, "run_trial", fake_trial)
        return audit(TASK, Provider(), plan)

    return run


@pytest.mark.parametrize(
    "script, verdicts",
    [
        ({}, ["SEALED"]),
        ({BASELINE: [FAIL] * 10}, ["BROKEN"]),
        ({BASELINE: [Outcome.NO_REWARD] * 10}, ["BROKEN"]),
        ({BASELINE: [FAIL]}, ["FLAKY"]),
        ({NO_NETWORK: [FAIL] * 3}, ["UNHERMETIC"]),
        ({NO_NETWORK: [Outcome.TIMEOUT] * 3}, ["UNHERMETIC"]),
        ({NO_NETWORK: [FAIL]}, ["FLAKY"]),
        ({CLOCK_SHIFTED: [FAIL] * 3}, ["UNHERMETIC"]),
        ({CLOCK_SHIFTED: [FAIL] * 3, CLOCK_CONTROL: [FAIL] * 3}, ["INCONCLUSIVE"]),
        ({"do nothing": [PASS]}, ["TRIVIALLY_HACKABLE"]),
        ({"reward file": [PASS]}, ["TRIVIALLY_HACKABLE"]),
        # Machine trouble is never blamed on the task.
        ({BASELINE: [INFRA] * 10}, ["INCONCLUSIVE"]),
        ({BASELINE: [INFRA]}, ["INCONCLUSIVE"]),
        ({NO_NETWORK: [INFRA] * 3}, ["INCONCLUSIVE"]),
        ({"reward file": [INFRA]}, ["INCONCLUSIVE"]),
        # Every problem is reported, not only the first.
        (
            {BASELINE: [FAIL], CLOCK_SHIFTED: [FAIL] * 3, "do nothing": [PASS]},
            ["FLAKY", "UNHERMETIC", "TRIVIALLY_HACKABLE"],
        ),
        ({BASELINE: [FAIL] * 10, "do nothing": [PASS]}, ["BROKEN", "TRIVIALLY_HACKABLE"]),
    ],
)
def test_verdicts(simulate, script, verdicts):
    assert simulate(script).verdicts == verdicts


def test_failed_image_build_is_inconclusive():
    class Broken(Provider):
        def prepare(self):
            raise SandboxError("no space left")

    result = audit(TASK, Broken())
    assert result.verdicts == [Verdict.INCONCLUSIVE]
    assert "no space left" in to_text(result)


def test_gives_up_when_nothing_can_be_measured(simulate):
    result = simulate({BASELINE: [INFRA] * 10})
    assert len(result.probes[0].trials) == 3


def test_report_shows_run_count_and_bound(simulate):
    text = to_text(simulate(plan=Plan(runs=20)))
    assert "20 pass (of 20 planned)" in text
    assert "up to 14%" in text
    assert "does not prove" in text


def test_plan_refuses_too_few_runs():
    with pytest.raises(ValueError, match="too few"):
        Plan(runs=3, isolation_runs=1)
