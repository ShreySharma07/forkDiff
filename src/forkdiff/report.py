"""Turn an audit into text for people or JSON for programs."""

from dataclasses import asdict
from textwrap import indent

from .audit import Audit, Verdict, confidence_note


def to_text(result: Audit) -> str:
    lines = [f"{result.task}: {', '.join(result.verdicts)}"]
    for finding in result.findings:
        lines += ["", f"{finding.verdict} [{finding.probe}]", f"  {finding.reason}"]
        if finding.evidence:
            lines.append(indent(finding.evidence, "  | ", lambda _: True))
    if result.probes:
        lines += ["", "Runs"]
        width = max(len(probe.name) for probe in result.probes)
        lines += [f"  {probe.name:<{width}}  {probe.summary()}" for probe in result.probes]
    notes = [*result.notes, confidence_note(result)]
    if result.verdicts == [Verdict.SEALED]:
        notes.append("SEALED means these probes found no problem. It does not prove the task safe.")
    if any(notes):
        lines += ["", *(note for note in notes if note)]
    return "\n".join(lines)


def to_json(result: Audit) -> dict:
    return {
        "task": result.task,
        "verdicts": result.verdicts,
        "findings": [asdict(finding) for finding in result.findings],
        "probes": [
            {
                "name": probe.name,
                "planned": probe.planned,
                "measured": probe.measured,
                "passes": probe.passes,
                "trials": [asdict(trial) for trial in probe.trials],
            }
            for probe in result.probes
        ],
        "notes": [note for note in (*result.notes, confidence_note(result)) if note],
    }
