---
name: bug-fix
description: "Drive or resume a bug fix through a repo's bug-fix workflow (docs/agents/bugfix-workflow.md), one stage at a time — when a bug is reported, triaged, picked up, or its next step is asked for. Locates the current stage with dev-status and presents only that step."
argument-hint: "[issue number] — default: the issue named by the current branch; omit when the bug has no issue yet"
depends-on: diagnosing-bugs, egm-review-loop, egm-brainstorm, implement, tdd, code-review, egm-drift-report, triage
---

# Bug fix, one stage at a time

A project's `docs/agents/bugfix-workflow.md` defines stages 0–7 and their rules; this skill is an agent's way through them. Each run does exactly one stage — locate it, do it, record it, confirm it. The stages after the current one stay out of sight until their turn, which is what keeps evidence ahead of the fix.

Argument, optional: the issue number (default: the issue named by the current branch). When the bug has no issue yet, the run starts at stage 0 and its stage 1 is opening the issue.

## 1. Locate

With no issue yet, stage 0 is current by definition. Otherwise determine the current stage using the first available runner:

1. If the target repo's `Makefile` defines a `dev-status` target, run `make dev-status ISSUE=<N> FLOW=bug` (omit `ISSUE=<N>` to infer from the branch).
2. Otherwise run this skill's bundled script (resolving `scripts/dev_status.py` relative to this `SKILL.md`'s directory):
   `python3 <skill-dir>/scripts/dev_status.py --issue <N> --flow bug` (omit `--issue <N>` to infer from the branch).

Read its `current:` and `next:` lines.

**Done when** the output has a `current:` line. `current: done` ends the run here with that report.

## 2. Do the current stage

If the repo has `docs/agents/bugfix-workflow.md`, read the stage's section (`## 阶段 <n>`) for project-specific rules and gates; otherwise follow the stage contract printed by `dev_status.py`. Then act on the report's `next:` line, skill by skill:

- a skill the report marks `[user-invoked: read and follow]`: Read the `SKILL.md` at the printed path and run its steps, resolving its relative references (`references/…`, `agents/…`) against its own directory; the installed file stays untouched;
- a skill marked `[fire with the Skill tool]`: call it with the Skill tool;
- a stage without a skill (evidence collection, the issue itself, the gates, the merge): follow the workflow doc directly.

Work in the bug's own worktree (`.worktrees/fix-issue-<N>-<slug>`, branch `fix/issue-<N>-<slug>`); the main worktree is where nothing is edited.

**Stop and ask** where the stage needs the operator: the stage-3 decision when the fix touches an ABI, a state machine, a cross-module boundary, or a shared host; any destructive action on a shared test environment, including a bug that crashes or starves it; a triage call on PRs that reference the issue without closing it; or a waiver. A waiver is theirs to give — when the report says artifacts already stand ahead of the records, ask whether to post `[bug-fix stage N done] waived — <reason>` for the earlier stages or to redo them, and wait for the answer.

**Done when** the stage's output exists: for stage 0, the collected evidence; afterwards, what the `next:` line asked for, ending with the operator's merge decision in stage 6 and the asset paths in stage 7.

## 3. Record

Post the stage record on the issue in the exact form the `next:` line gives — `[bug-fix stage N done] <evidence>` — carrying what the workflow doc's stage table lists for that stage: fingerprints, causal chain and probe output, worktree and red-to-green test names, gate commands and counts, the four-part closing comment, regression asset paths. The workflow authorizes this comment. Stage 0's record is the issue itself; stage 6's record is the closing comment plus the merge.

**Done when** the record's URL is in this session, or the stage's record is the issue or the merge.

## 4. Confirm

Re-run the same `dev-status` command from step 1.

**Done when** `current:` names the next stage, or says `done`.

Report and stop: what was done, the record link, the new `current:` line. Continuing is the operator's call; the next run resumes from that line.
