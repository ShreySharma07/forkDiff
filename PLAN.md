# Plan: test the audit on real public tasks

Status: proposed 2026-12-27. Nothing here has been built or run.

## Question

Does `forkdiff audit` give verdicts an agent builder could trust on tasks we did not
write?

## What a first look showed

All 89 tasks of Terminal-Bench 2 were downloaded from Harbor Hub and read by a script.
None was run.

| Fact | Consequence |
|---|---|
| Our loader accepts all 89 | No new task features are needed to start |
| All 89 verifiers install software from the internet while grading | Our network-off probe would call every task `UNHERMETIC`, which tells nobody anything |
| HTTPS from a container fails in the current development session (certificate error) | Most reference solutions would look `BROKEN` here through no fault of the task |
| Moving the clock 400 days can make website certificates look expired | The clock probe may blame a task for a failed download |
| The usual time limit is 15 minutes for the solution and 15 for the verifier | An audit is about 20 runs per task, so time must be measured before choosing a sample |

So the audit is not ready for real tasks. Running it today would give false alarms.

## Stage 1: fix the known false alarms

1. **Check the machine first.** If a task may use the internet, test that a container can
   make an HTTPS request. If not, report `INCONCLUSIVE`, never `BROKEN`.
2. **Treat a needed download as a warning, not a verdict,** when the task openly allows
   internet access. Say whether the solution or the verifier needs it.
3. **Do not blame the clock for a failed download.** If a clock-shifted run fails because
   of a certificate or download error, report `INCONCLUSIVE`.

Done when each fix has a test task that fails before the change and passes after it.

## Stage 2: pilot on 5 tasks

- Pick 5 of the easier tasks by hand. They are for debugging and never count as results.
- Run on GitHub Actions, which has normal internet access. Check its current free limits
  first.
- Compare each reference result with Harbor's own `oracle` run on the same machine.
- Measure the time per task.

Done when all 5 agree with Harbor and we know the cost of a full audit.

## Stage 3: the real test on 20 tasks

- Choose 20 of the remaining 84 at random with a recorded seed, before seeing any result.
- Freeze the code. If a bug forces a change, rerun all 20 and say so.
- Check every flagged problem by hand, and write down whether it is real.
- Also check 5 unflagged tasks by hand for problems we missed.

| Measure | Target |
|---|---|
| Audits that finish with a usable verdict | at least 18 of 20 |
| Tasks flagged wrongly | at most 2 of 20 |
| Reference results that match Harbor | all |

There is no target for problems found. Finding none is a valid result, and so is missing
these targets. If we miss them, we fix the audit before building anything new.

## Stage 4: show it to people

- Tell the task authors about real problems before publishing them.
- Write one page of results, including mistakes.
- Show it to 3 to 5 people who build agents. Ask what they do today when an agent gets
  worse, then whether they would run this.

Their answers decide what bisect should look like.

## Decisions

1. **Needing the internet is a warning, not a failure.** Suggested on 2026-12-27 as the
   default unless the owner objects.
2. **Where the runs happen is still open.** Recommended: GitHub Actions on this
   repository. The other choice is a computer of the owner's with Docker.

The owner chose continual learning as the main goal on 2026-12-28. See
[RESEARCH.md](RESEARCH.md) for how this plan leads there.

## Not in this plan

Bisect, tapes, Kaggle, and tasks from other benchmarks.
