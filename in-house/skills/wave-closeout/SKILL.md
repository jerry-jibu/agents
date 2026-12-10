---
name: wave-closeout
description: "Stage 6 closeout of a feature or Wave PR — design-vs-code drift audit and module README.md contract pass — between the Draft PR and `gh pr ready`; also the agent-reachable route to the installed user-invoked `egm-drift-report` and `egm-bootstrap` skills."
argument-hint: "[full] — audit every design document against the whole codebase and cover every module directory"
depends-on: egm-drift-report, egm-bootstrap
---

# Wave closeout: drift audit + README contract

Stage 6, steps 3–4 of `docs/agents/feature-workflow.md`, for the PR on the current branch. The procedures belong to the installed `egm-drift-report` and `egm-bootstrap` skills. They are user-invoked, so this skill reaches them as files: read each `SKILL.md` and run its steps with the inputs below, resolving each skill's relative references (`references/…`, `agents/…`) against its own directory. Leave the installed files untouched.

Argument, optional: `full` — check every design document against the whole codebase and take every module directory in step 4.

## 1. Locate the EGM skills

Find `egm-drift-report/SKILL.md` and `egm-bootstrap/SKILL.md` in the skill roots, in this order: `.agents/skills/`, `.zcode/skills/`, `~/.agents/skills/`, `~/.zcode/skills/`, `~/.claude/skills/`.

**Done when** both paths resolve. When one is missing, name it and go to step 5 with the operator's answer: they install the EGM skills, or waive the step on the PR.

## 2. Drift audit

Run the `egm-drift-report` procedure with these inputs:

- **Documents**: all relevant design/spec documents in the repo — any design doc linked in the PR body or parent SPEC issue, plus design/PRD/spec/RFC docs under `docs/` (`*design*.md`, `*prd*.md`, `*spec*.md`, `*rfc*.md`) whose subject overlaps the change, and the module `README.md` files touched by the change. A PR or Wave with no standalone design doc uses its GitHub issue body (`gh issue view <N> --json body`) as the design document.
- **Changed-code set**: `git diff --name-only $(git merge-base origin/<base> HEAD)...HEAD`, where `<base>` is the PR's base branch (`gh pr view --json baseRefName -q .baseRefName`, default `main`). Check each document against this set; a document whose subject the set leaves untouched gets the single line "No drift in this PR's scope".
- **Report file**: `$TMPDIR/<YYYY-MM-DD>_DRIFT_REPORT.md` — outside the repository, which keeps agent reports out of commits.

**Done when** the report holds one section per document and every finding names both the document line and the code location.

## 3. Resolve drift

For each finding, either fix it on this PR and re-run the repo's verification command (from `AGENTS.md`, `Makefile`, or project docs — e.g. `make verify` or the project's build + lint + test gate), or get the operator's explicit acceptance. A finding is substantive in any of the four classes the feature workflow names: a documented feature missing from the code, a struct / schema / API / ABI field missing, dynamic logic written as a hardcoded shortcut, an implementation off the documented architecture.

**Done when** every finding is either fixed with the verification gate green afterwards, or accepted by the operator — none left undecided.

## 4. README contract pass

Run the `egm-bootstrap` procedure once per in-scope directory with `target_filename=README.md`, `is_worker=false`:

- **In-scope directories**: for each non-test source file of the changed-code set, its nearest ancestor module directory that owns a `README.md`. A top-level module/package directory that gains new source files and has no `README.md` yet is in scope too, and gets one. With `full`, every module directory in the repo that owns a `README.md` is in scope.
- **Scope inside a directory**: keep one contract `README.md` per module directory, anchored into its whole subtree as `[file:symbol]`. Update that file in place rather than proliferating per-subdirectory files unless the repo already keeps contracts deeper in the tree. Discovery and scouting of the subtree still follow the skill, including its approval question past 15 directories.
- **Verification command**: use the repository's documented root verification command (e.g. `make verify`, or the stack's lint + test command) and any module-local lint/test command (e.g. `go test -race ./...`, `pytest`, `cargo test`, `pnpm test`) that applies to the directory.

**Done when** every in-scope `README.md` cites each public interface point this PR added under that directory — exported functions/types/classes, public headers/endpoints/RPCs, CLI flags, config keys — and the skill's final correctness pass (code grounding, links, verification targets) ran over every file written.

## 5. Record on the PR

Post one `gh pr comment` on this branch's PR whose first line is `[wave-closeout done]` — the record `dev_status.py` looks for — followed by the drift verdict per document (fixed / accepted / out of scope), the `README.md` files changed, and the latest verification gate result; for a step the operator declined or could not run, quote their waiver instead. Commit and push of the written files stay with the operator.

**Done when** the comment URL is in this session.
