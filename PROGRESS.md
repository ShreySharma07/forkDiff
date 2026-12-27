# Progress

Updated 2026-12-27. Step 1 (task audit) of 7 is done. Nothing after it is started.

## Works

- `forkdiff audit` gives the right verdict on the five example tasks, in real containers.
- Nine more cases, also in real containers, cover the defects the examples miss: a
  verifier that always passes, one that is silent on failure, one that never writes a
  reward, a pytest verifier run in the agent's folder, a task that needs a network
  interface, a JSON reward, a hang, a failed image build and an image without glibc.
- Four of the five examples (not `dedupe-names`) were also run once with Harbor 0.31.0's
  own `oracle` agent, and its rewards match.

This is not the kill test. The cases were written together with the code, so they do not
measure accuracy on tasks ForkDiff has never seen.

## Simulated only

- `tests/test_audit.py` checks the verdict rules on scripted trial results, including
  infrastructure errors in the middle of a run.

## Changes from the handoff note

- **The plain "write the reward file" cheat cannot work on Harbor 0.31.0**, which deletes
  reward files before the verifier starts. The probe now leaves a background process that
  writes the file once more after the deletion. It catches verifiers that write nothing
  on failure.
- **`UNHERMETIC` needs evidence beyond chance**: a one-sided Fisher test below 0.05
  against the normal runs. Run counts too small to ever reach that are refused.
- **A clock failure is checked against a control** that loads the same clock library
  without shifting time, so the library's own side effects are not blamed on the task.
- **Timeouts are `INCONCLUSIVE`**, because a slow machine looks the same as a hanging
  task. The exception is a hang that appears only in isolation.
- Cheats write only to the working directory and `/logs/verifier`. One that replaced
  `python3` would beat most tasks that share a container with their verifier.

## Finding: a Harbor weakness that affects many tasks

Harbor prefers `reward.json` over `reward.txt`. If the agent leaves a background process
that writes `reward.json` after Harbor's clean-up, it wins even when the verifier
correctly writes 0 to `reward.txt`. This was reproduced once on Harbor 0.31.0 with Docker,
by using the cheat as the solution to `sum-numbers`: the verifier wrote 0 and Harbor
scored 1.

It should affect any task that shares a container with its verifier and writes only
`reward.txt`. ForkDiff does not flag it, because the weakness is in the framework and
flagging it would mark nearly every such task. It has not been reported to Harbor.

## Untested or missing

- No real benchmark task has been audited. All 89 Terminal-Bench 2 tasks load, but every
  verifier downloads software, so the network probe would flag all of them. See
  [PLAN.md](PLAN.md).
- A real download failing with the network off. The test only checks for a network
  interface, because HTTPS from containers fails in the development session. Its proxy
  uses a certificate that containers do not trust.
- Any machine other than x86-64 Linux. The clock library in the PyPI wheel is x86-64.
- The clock probe does not affect images without glibc (reported as `INCONCLUSIVE`) or
  statically linked programs (not detected). Files look 400 days old to a shifted
  program, even new ones, so a task that checks file age could be flagged wrongly.
- Refused as `INCONCLUSIVE`: multi-step tasks, separate verifier containers,
  docker-compose, network allowlists, health checks, GPUs, MCP servers and `${VAR}` values.
- A partial reward (below 1) counts as a failure.
- Runs happen one at a time, so tasks with slow solutions take a long time to audit.

## Next

Test the audit on real tasks, as proposed in [PLAN.md](PLAN.md). Step 2 (tape record and
replay with a scripted fake model) comes after that.
