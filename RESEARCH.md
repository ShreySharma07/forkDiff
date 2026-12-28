# Research direction: continual learning

Status: proposed 2026-12-28. No experiment has been run.

Continual learning here means an agent that improves its own prompts, tools and memory.
The model's weights do not change.

## The first idea is already taken

The first idea was: "does checking each self-edit make a self-improving agent better?"
Recent papers already answer that, with more compute than we have.

| Paper | What it shows |
|---|---|
| [TRUST](https://arxiv.org/abs/2611.10787) (Nov 2026) | A statistical gate cut wrongly accepted edits from 45.6% to 2.8%, and still scored higher than earlier statistical gates |
| [ASSAY](https://arxiv.org/abs/2612.17171) (Dec 2026) | Tests each edit from the exact step where it acts, with and without it. Beat other methods in all 8 settings, by 5.6 points on average. Code is public |
| [The Resolution Hypothesis](https://arxiv.org/abs/2611.23068) (Nov 2026) | Over 10 million model calls. Common ways of choosing edits were near chance on Terminal-Bench. The largest gains came mostly from grading shortcuts: repairing the grading cut the median gain from 17.6 to 0.8 points |
| [Rewriting Their Own Rules](https://arxiv.org/abs/2612.36177) (Dec 2026) | With one model, wrong tests made the agent throw away its own good edits. One wrong test in a full suite removed the benefit. Three other models showed no clear effect |

Relevant pages of these four were read. Other search results were seen only as abstracts.

## What still looks open

The last two papers show that bad grading ruins self-improvement. In both, the
researchers found or planted the bad grading themselves. The search did not turn up a
test of an **automatic** task check placed in front of the learning loop. That is not
proof that nobody has done it.

> If an agent improves itself on tasks where some are faulty, does removing the tasks
> that ForkDiff flags lead to a better agent on clean tasks it has never seen?

This makes ForkDiff useful alongside those tools and not a rival to them.

## Experiment sketch

The same self-improving agent runs with four sets of practice tasks:

| Group | Practice tasks | Why it is there |
|---|---|---|
| Everything | All tasks, faulty ones included | What people do today |
| ForkDiff | Flagged tasks removed | Our claim |
| Random | The same number removed at random | Shows it is not just having fewer tasks |
| Perfect | All faulty tasks removed, using our answer key | The best any audit could do |

All groups are scored on the same clean, unseen tasks. We also count how often each
learns to cheat.

**What would prove us wrong:** ForkDiff does no better than Random. If Perfect is no
better than Everything either, faulty tasks do not matter much here and the idea is dead.

## Risks

- **Small differences are out of reach.** The Resolution paper estimates 23 runs per
  method to see a 3.4-point difference on Terminal-Bench. We need short tasks and a
  large effect, or we should not start.
- **A small free model may not improve itself at all.** Then every group looks the same.
- **Planted faults may be unrealistic.** Real faults found by the audit should guide them.
- **The field moves weekly.** Search again before running and before publishing.

## Order of work

1. Finish [PLAN.md](PLAN.md): make the audit trustworthy on real tasks, and learn which
   faults really occur.
2. Simulate the experiment to find how many runs it needs. No model is used.
3. On Kaggle, check that one small open model improves itself at all on short tasks.
4. Only if 2 and 3 look good, fix the design in writing and run the four groups.

Bisect waits until after this. ASSAY covers part of what it was meant to do, so its plan
needs a fresh look.
