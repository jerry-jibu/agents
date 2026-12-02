---
name: feature-dev
description: "Drive or resume a feature through a repo's feature delivery workflow (docs/agents/feature-workflow.md), one stage at a time — when a feature is started or picked up, or its next step is asked for. Locates the current stage with dev-status and presents only that step."
argument-hint: "[issue number] — default: the issue named by the current branch"
depends-on: grill-with-docs, egm-brainstorm, egm-draft, egm-review, to-spec, to-tickets, implement-spec, implement, tdd, pr, wave-closeout, code-review
---

# Feature delivery, one stage at a time

A project's `docs/agents/feature-workflow.md` defines the seven delivery stages and their rules; this skill is an agent's way through them. Each run does exactly one stage — locate it, do it, record it, confirm it. The stages after the current one stay out of sight until their turn, which is what keeps a gate from being rushed.

Argument, optional: the issue number (default: the issue named by the current branch).

## 1. Locate

Determine the current stage using the first available runner:

1. If the target repo's `Makefile` defines a `dev-status` target, run `make dev-status ISSUE=<N> FLOW=feature` (omit `ISSUE=<N>` to infer from the branch).
2. Otherwise run this skill's bundled script (resolving `scripts/dev_status.py` relative to this `SKILL.md`'s directory):
   `python3 <skill-dir>/scripts/dev_status.py --issue <N> --flow feature` (omit `--issue <N>` to infer from the branch).

Read its `current:` and `next:` lines.

**Done when** the output has a `current:` line. `current: done` ends the run here with that report.

## 2. Do the current stage

If the repo has `docs/agents/feature-workflow.md`, read the stage's section (`## 阶段 <n>`) for project-specific rules and gates; otherwise follow the stage contract printed by `dev_status.py`. Then act on the report's `next:` line, skill by skill:

- a skill the report marks `[user-invoked: read and follow]`: Read the `SKILL.md` at the printed path and run its steps, resolving its relative references (`references/…`, `agents/…`) against its own directory; the installed file stays untouched;
- a skill marked `[fire with the Skill tool]`: call it with the Skill tool;
- a stage without a skill (verification gates, `pr-ready`, the merge): follow the workflow doc directly. Before `gh pr ready` in Stage 6, run `make pr-ready` if the repo defines it, otherwise `python3 <skill-dir>/scripts/pr_ready.py`.

Work in the issue's own worktree (`.worktrees/issue-<N>-<slug>`); the main worktree is where nothing is edited.

**Stop and ask** where the stage needs the operator: a design to approve, the bootstrap question past 15 directories, a destructive action on a shared host or environment, or a waiver. A waiver is theirs to give — when the report says artifacts already stand ahead of the records, ask whether to post `[feature-dev stage N done] waived — <reason>` for the earlier stages or to redo them, and wait for the answer.

**Done when** the stage's output exists: what the `next:` line asked for in stages 1–5; in stage 6, its named sub-step; in stage 7, the operator's merge decision.

## 3. Record

Post the stage record on the issue in the exact form the `next:` line gives — `[feature-dev stage N done] <evidence>` — linking the artifacts (design doc, spec issue, PR, verification counts). The workflow authorizes this comment. Stage 6 is recorded by its own artifacts: the PR, `/wave-closeout`'s `[wave-closeout done]` comment on it, the review, the ready state. Stage 7 is recorded by the merge.

**Done when** the record's URL is in this session.

## 4. Confirm

Re-run the same `dev-status` command from step 1.

**Done when** `current:` names the next stage, or says `done`.

Report and stop: what was done, the record link, the new `current:` line. Continuing is the operator's call; the next run resumes from that line.
