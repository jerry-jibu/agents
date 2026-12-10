#!/usr/bin/env python3
"""Where is this piece of work in its workflow? Evidence in, one next step out.

    python3 scripts/dev_status.py --issue 98 [--flow feature|bug] [--repo <path>] [--json]

Reads the issue, its comments, the PRs that fix or reference it, local branches and
design docs; prints the evidence, a per-stage table and the single next step together
with the SKILL.md of each skill that step needs. Skills marked user-invoked are meant
to be read and followed as files, not fired.

Stage records are comments carrying a fixed marker, posted as each stage ends:

    [feature-dev stage N done] <evidence>    on the issue, N = 1..5   (feature-workflow.md)
    [bug-fix stage N done] <evidence>        on the issue, N = 0..7   (bugfix-workflow.md)
    [wave-closeout done] <evidence>          on the fix PR            (Stage 6, steps 3-4)

A record line that also says "waived" is an explicit operator waiver. Stages with a
machine-visible artifact (approved design doc, tickets, fix PR, merge, regression
assets) are recognised without a record, so work that predates the convention is still
placed; the first stage with neither record nor artifact is reported as the current one.

Needs an authenticated ``gh`` CLI. Python >= 3.9, standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pr_ready

TRIAGE_ROLES = ("ready-for-agent", "needs-info", "ready-for-human", "wontfix")
# bugfix-workflow.md stage 1: issue sections, matched as heading substrings.
BUG_SECTIONS = (
    ("Parent", ("parent",)),
    ("现象", ("现象", "problem", "symptom")),
    ("复现", ("复现", "reproduc")),
    ("根因假设", ("根因", "root cause", "rca")),
    ("TDD 验收标准", ("tdd", "验收", "acceptance")),
)
RECORD_RE = re.compile(r"\[(feature-dev|bug-fix) stage (\d+) done\]([^\n]*)")
CLOSEOUT_RE = re.compile(r"\[wave-closeout done\]")
HEADINGS_RE = re.compile(r"^#{1,4}\s+(.+?)\s*$", re.M)
DOC_STATUS_RE = re.compile(
    r"(?:文档状态|\|\s*状态\s*\||\*{0,2}(?:document\s+)?status\*{0,2}\s*:?|^状态\s*[:：])[^\n]*",
    re.I | re.M,
)
ASSET_PREFIXES = ("tests/", "test/", "spec/", "e2e/", "formal/")
ASSET_NAME_RE = re.compile(
    r"(?:^|/)(?:test_[^/]+|reg_[^/]+|[^/]+_test\.[^/.]+|[^/]+\.(?:test|spec)\.[^/.]+|[^/]+\.(?:lean|tla))$",
    re.I,
)
PR_FIELDS = "number,title,state,isDraft,headRefName,body,url"

# (number, name as in the workflow doc, skills that stage uses)
FEATURE_STAGES = (
    (1, "需求与架构对齐", ("grill-with-docs", "egm-brainstorm")),
    (2, "Detailed Design + EGM 审查", ("egm-draft", "egm-review")),
    (3, "规格锁定与 DAG 拆票", ("to-spec", "to-tickets")),
    (4, "worktree 并行实施", ("implement-spec", "implement", "tdd")),
    (5, "分层门禁验证", ()),
    (6, "PR、漂移审计与契约闭环", ("pr", "wave-closeout", "code-review")),
    (7, "Comments 闭环与合入", ()),
)
BUG_STAGES = (
    (0, "现场取证", ()),
    (1, "开 Issue", ()),
    (2, "根因分析", ("diagnosing-bugs",)),
    (3, "方案决策", ("egm-review-loop", "egm-brainstorm")),
    (4, "worktree + TDD 实现", ("implement", "tdd", "code-review")),
    (5, "分层门禁验证", ()),
    (6, "合并、清理与关闭", ()),
    (7, "回归资产沉淀", ("egm-drift-report",)),
)
STAGE6_SKILLS = {2: ("pr",), "3-4": ("wave-closeout",), 5: ("code-review",)}


def resolve_repo_root(repo_arg=None):
    start = str(Path(repo_arg).resolve()) if repo_arg else str(Path.cwd())
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True, encoding="utf-8", cwd=start,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return Path(proc.stdout.strip())
    return Path(start)


def skill_roots(repo_root):
    return (
        repo_root / ".agents" / "skills",
        repo_root / ".zcode" / "skills",
        Path.home() / ".agents" / "skills",
        Path.home() / ".zcode" / "skills",
        Path.home() / ".claude" / "skills",
    )


def is_regression_asset(path):
    return path.startswith(ASSET_PREFIXES) or bool(ASSET_NAME_RE.search(path))


# ---------- evidence ----------


def git_branches(repo_root, number):
    proc = subprocess.run(
        ["git", "branch", "-a", "--list", "*issue-%s*" % number],
        capture_output=True, encoding="utf-8", cwd=str(repo_root),
    )
    names = [line.strip().lstrip("*+ ").replace("remotes/origin/", "") for line in proc.stdout.splitlines()]
    return sorted(set(names))


def design_docs(repo_root, number):
    """Design docs under docs/ that reference the issue: [(path, approved)]."""
    docs_dir = repo_root / "docs"
    if not docs_dir.is_dir():
        return []
    found = []
    for path in sorted(docs_dir.rglob("*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if not re.search(r"#%s\b" % number, text):
            continue
        approved = any("approved" in m.group(0).lower() for m in DOC_STATUS_RE.finditer(text))
        found.append((str(path.relative_to(repo_root)), approved))
    return found


def tickets(repo_root, number):
    """Issues whose body says "Part of #<number>": [(number, state, title)], or None."""
    items, _ = pr_ready.gh_json(
        ["issue", "list", "--state", "all", "--limit", "200", "--json", "number,state,title,body"],
        cwd=str(repo_root),
    )
    if items is None:
        return None
    return [
        (i["number"], i["state"], i.get("title") or "")
        for i in items
        if re.search(r"Part of #%s\b" % number, i.get("body") or "")
    ]


def pr_facts(repo_root, pr):
    """Everything the later stages need to know about one PR."""
    number = str(pr["number"])
    cwd = str(repo_root)
    view, _ = pr_ready.gh_json(["pr", "view", number, "--json", "comments,reviews,mergeable,files"], cwd=cwd)
    view = view or {}
    checks_ok, checks = pr_ready.check_checks(number, cwd=cwd)
    body_ok, body = pr_ready.check_body(pr.get("body") or "")
    review_ok, review = pr_ready.check_review(view)
    merge_ok, merge = pr_ready.check_merge(view)
    files = [f["path"] for f in view.get("files", [])]
    return {
        "number": pr["number"],
        "state": pr["state"],
        "draft": bool(pr.get("isDraft")),
        "head": pr.get("headRefName"),
        "checks": (checks_ok, checks[0] if checks else ""),
        "body": (body_ok, body[0] if body else ""),
        "review": (review_ok, review),
        "merge": (merge_ok, merge[0] if merge else ""),
        "closeout": any(CLOSEOUT_RE.search(c.get("body") or "") for c in view.get("comments", [])),
        "assets": [p for p in files if is_regression_asset(p)],
    }


def gather(repo_root, number, flow):
    cwd = str(repo_root)
    ev = {"number": number, "flow": flow, "gh_error": "", "records": {}}
    ev["branches"] = git_branches(repo_root, number)
    ev["design_docs"] = design_docs(repo_root, number)
    issue, err = pr_ready.gh_json(
        ["issue", "view", str(number), "--json", "number,title,state,body,labels,assignees,comments,url"],
        cwd=cwd,
    )
    if issue is None:
        ev["gh_error"] = err
        return ev
    ev["issue"] = issue
    ev["labels"] = sorted(l["name"] for l in issue.get("labels", []))
    ev["assignees"] = sorted(a["login"] for a in issue.get("assignees", []))
    for comment in issue.get("comments", []):
        for flow_name, stage, tail in RECORD_RE.findall(comment.get("body") or ""):
            if flow_name == flow:
                ev["records"][int(stage)] = ("waived" in tail.lower(), comment.get("createdAt", ""))
    ev["tickets"] = tickets(repo_root, number)
    prs, _ = pr_ready.gh_json(["pr", "list", "--state", "all", "--limit", "100", "--json", PR_FIELDS], cwd=cwd)
    ev["fix_prs"], ev["ref_prs"] = [], []
    for pr in prs or []:
        body = pr.get("body") or ""
        closes = str(number) in pr_ready.LINK_RE.findall(body)
        on_branch = bool(re.search(r"issue-%s(-|$)" % number, pr.get("headRefName") or ""))
        if closes or on_branch:
            ev["fix_prs"].append(pr_facts(repo_root, pr))
        elif re.search(r"#%s\b" % number, body + " " + (pr.get("title") or "")):
            ev["ref_prs"].append("#%s (%s, %s)" % (pr["number"], pr["state"].lower(), pr.get("headRefName")))
    return ev


def skill_info(repo_root, name):
    for root in skill_roots(repo_root):
        path = root / name / "SKILL.md"
        if path.is_file():
            parts = path.read_text(encoding="utf-8").split("---", 2)
            user_only = len(parts) > 1 and "disable-model-invocation: true" in parts[1]
            return "%s  [%s]" % (path, "user-invoked: read and follow" if user_only else "fire with the Skill tool")
    return "(not installed in any skill root)"


# ---------- verdicts ----------


def recorded(records, stage):
    if stage not in records:
        return None
    return "recorded (waived)" if records[stage][0] else "recorded"


def stage6_step(ev):
    """(step, description) of the first unfinished Stage 6 step, or None when complete."""
    active = [p for p in ev["fix_prs"] if p["state"] != "CLOSED"]
    if not active:
        return 2, "no PR yet"
    pr = active[0]
    if not pr["closeout"]:
        return "3-4", "PR #%s has no [wave-closeout done] record" % pr["number"]
    blocked = []
    if not pr["body"][0]:
        blocked.append("body: " + pr["body"][1])
    if not pr["review"][0]:
        blocked.append("review: " + "; ".join(pr["review"][1]))
    if not pr["checks"][0]:
        blocked.append("checks: " + pr["checks"][1])
    if not pr["merge"][0]:
        blocked.append(pr["merge"][1])
    if blocked:
        return 5, "PR #%s not ready (%s)" % (pr["number"], " | ".join(blocked))
    if pr["draft"]:
        return 5, "PR #%s passes pr-ready but is still draft" % pr["number"]
    return None


def stage_rows_feature(ev):
    rec, docs, fix = ev["records"], ev["design_docs"], ev["fix_prs"]
    active = [p for p in fix if p["state"] != "CLOSED"]
    approved = [p for p, ok in docs if ok]
    prs = ", ".join("PR #%s" % p["number"] for p in (active or fix))
    checks = "; ".join("PR #%s checks: %s" % (p["number"], p["checks"][1]) for p in (active or fix))
    rows = {1: (recorded(rec, 1) or "missing", "")}
    if recorded(rec, 2):
        rows[2] = (recorded(rec, 2), "")
    elif approved:
        rows[2] = ("evidenced", "approved: " + ", ".join(approved))
    else:
        draft = "draft only: " + ", ".join(p for p, _ in docs) if docs else "no design doc references #%s" % ev["number"]
        rows[2] = ("missing", draft)
    rows[3] = (recorded(rec, 3) or ("evidenced" if ev["tickets"] else "missing"),
               "%d ticket(s)" % len(ev["tickets"]) if ev["tickets"] else "")
    rows[4] = (recorded(rec, 4) or ("evidenced" if fix or ev["branches"] else "missing"),
               ", ".join(["PR #%s" % p["number"] for p in fix] + ev["branches"]))
    rows[5] = (recorded(rec, 5) or "missing", checks)
    sub = stage6_step(ev)
    rows[6] = ("done", prs) if sub is None else ("open", "step %s: %s" % sub)
    merged = bool(active) and all(p["state"] == "MERGED" for p in active)
    rows[7] = ("done" if merged and ev["issue"]["state"] == "CLOSED" else "open", "")
    return rows


def feature_notes(ev, current):
    notes = []
    unchecked = len(pr_ready.UNCHECKED_RE.findall(ev["issue"].get("body") or ""))
    if unchecked:
        notes.append("the issue DoD has %d unchecked item(s)" % unchecked)
    active = [p for p in ev["fix_prs"] if p["state"] != "CLOSED"]
    if current is not None and current <= 5 and active:
        later = stage6_step(ev)
        notes.append(
            "artifacts already stand at stage 6 (%s) while stage %d is the first without record: "
            "post '[feature-dev stage N done] waived - <reason>' to accept the earlier stages, or redo them%s"
            % (", ".join("PR #%s" % p["number"] for p in active), current,
               "; afterwards stage 6 step %s" % later[0] if later else "")
        )
    if current is not None and current <= 6:
        for p in active:
            if not p["draft"]:
                notes.append("PR #%s is already marked ready" % p["number"])
    return notes


def next_feature(ev, current, sub):
    if current == 1:
        return ("/grill-with-docs (GLOSSARY.md / CONTEXT.md + docs/adr/) or /egm-brainstorm; "
                "end with an issue comment '[feature-dev stage 1 done] <what was settled>'")
    if current == 2:
        return ("/egm-draft -> docs/designs/<slug>.md (or project design path), then /egm-review Stage 9; "
                "done when the doc says Status: Approved / 文档状态: Approved (or record the stage)")
    if current == 3:
        return ("/to-spec (parent SPEC issue) -> /to-tickets (blocked_by edges); "
                "a single-ticket feature records '[feature-dev stage 3 done] single-ticket'")
    if current == 4:
        return "/implement-spec (multi-ticket) or /implement driving /tdd, one worktree per ticket; record the stage"
    if current == 5:
        return "run the repo's verification & test gates (local first, E2E/remote when risky paths are touched); record '[feature-dev stage 5 done] <commands and pass counts>'"
    if current == 6:
        if sub[0] == 2:
            return "open the Draft PR with /pr (starts CI)"
        if sub[0] == "3-4":
            return "/wave-closeout on the PR branch (drift audit + README contract); it posts '[wave-closeout done] ...' on the PR"
        return "external/cross-model review or /code-review, resolve findings, run pr-ready gate, then gh pr ready"
    return "resolve Required/Critical comments, confirm checks are green, merge (operator decision)"


def stage_rows_bug(ev):
    rec, fix = ev["records"], ev["fix_prs"]
    closed = ev["issue"]["state"] == "CLOSED"
    merged = [p for p in fix if p["state"] == "MERGED"]
    headings = [h.lower() for h in HEADINGS_RE.findall(ev["issue"].get("body") or "")]
    missing = [name for name, keys in BUG_SECTIONS if not any(k in h for h in headings for k in keys)]
    triage = [l for l in ev["labels"] if l in TRIAGE_ROLES]
    checks = "; ".join("PR #%s checks: %s" % (p["number"], p["checks"][1]) for p in fix if p["checks"][0])
    with_assets = [p for p in merged if p["assets"]]

    def row(stage, evidenced, note=""):
        state = recorded(rec, stage) or ("evidenced" if evidenced else "closed without record" if closed else "missing")
        return state, note if evidenced else ""

    rows = {
        0: row(0, "现象" not in missing and "复现" not in missing, "issue body has problem + reproduction"),
        1: row(1, not missing and triage, "sections complete, %s" % ", ".join(triage)),
        2: row(2, False),
        3: row(3, False),
        4: row(4, bool(fix or ev["branches"] or ev["assignees"]),
               ", ".join(["PR #%s" % p["number"] for p in fix] + ev["branches"] + ev["assignees"])),
        5: row(5, False, checks),
        6: row(6, bool(merged) and closed, "merged + closed" if merged and closed else ""),
        7: row(7, bool(with_assets), "PR carried %d regression-asset file(s)" % sum(len(p["assets"]) for p in with_assets)),
    }
    notes = []
    if missing:
        notes.append("issue body lacks sections: " + ", ".join(missing))
    if not triage:
        notes.append("no triage role label (ready-for-agent / needs-info / ready-for-human)")
    if ev["ref_prs"]:
        notes.append("referenced without a closing link (verify, then close or reopen): " + ", ".join(ev["ref_prs"]))
    return rows, notes


def next_bug(current, notes):
    if current == 0:
        return "collect the evidence for the failure class (bugfix-workflow.md stage 0), then open the issue"
    if current == 1:
        return "complete the issue and set its triage label (/triage): " + "; ".join(notes)
    if current == 2:
        return "/diagnosing-bugs: the cost-increasing ladder, each level's output into a comment; record '[bug-fix stage 2 done] <causal chain>'"
    if current == 3:
        return "state the fix boundary; run lightweight /egm-review-loop or /egm-brainstorm when ABI, state machine, cross-module or shared host changes; record the stage"
    if current == 4:
        return "git worktree .worktrees/fix-issue-<N>-<slug>, claim (assignee), /implement driving /tdd red->green, /code-review; record the stage"
    if current == 5:
        return "run local build/test/docs gates, then E2E/remote gates when risky paths are touched; record '[bug-fix stage 5 done] <commands and counts>'"
    if current == 6:
        return "PR fix(<module>): ... (Fixes #N), the four-part closing comment, merge, remove the worktree"
    return "regression assets into the repo and /egm-drift-report for README sync; record '[bug-fix stage 7 done] <asset paths>'"


# ---------- report ----------


def pad(text, width):
    shown = sum(2 if ord(ch) > 0x2E7F else 1 for ch in text)
    return text + " " * max(0, width - shown)


def report(repo_root, ev, stages, rows, current, sub, notes):
    if "issue" not in ev:
        print("dev-status #%s - %s - GitHub unreachable: %s" % (ev["number"], ev["flow"], ev["gh_error"]))
        print("  branches: %s" % (", ".join(ev["branches"]) or "none"))
        print("  the stage cannot be placed without the issue")
        return 2
    flow = ev["flow"]
    print("dev-status #%s - %s - %s" % (ev["number"], flow, ev["issue"]["title"]))
    print("  state=%s labels=%s assignees=%s" % (
        ev["issue"]["state"], ", ".join(ev["labels"]) or "-", ", ".join(ev["assignees"]) or "-"))
    records = ", ".join("%d%s" % (n, " (waived)" if w else "") for n, (w, _) in sorted(ev["records"].items())) or "none"
    print("evidence")
    print("  %-13s %s" % ("records", records))
    print("  %-13s %s" % ("branches", ", ".join(ev["branches"]) or "none"))
    if flow == "feature":
        docs = ", ".join("%s%s" % (p, "" if ok else " (not approved)") for p, ok in ev["design_docs"])
        tix = "unavailable" if ev["tickets"] is None else ", ".join("#%s %s" % (n, s.lower()) for n, s, _ in ev["tickets"])
        print("  %-13s %s" % ("design docs", docs or "none references #%s" % ev["number"]))
        print("  %-13s %s" % ("tickets", tix or "none"))
    for p in ev["fix_prs"]:
        print("  fix PR        #%s %s%s head=%s | checks: %s | closeout record: %s | body: %s | review: %s" % (
            p["number"], p["state"].lower(), " (draft)" if p["draft"] else "", p["head"], p["checks"][1],
            "yes" if p["closeout"] else "none", "ok" if p["body"][0] else p["body"][1],
            "ok" if p["review"][0] else "open Required/Critical"))
    if ev["ref_prs"]:
        print("  %-13s %s" % ("referenced", ", ".join(ev["ref_prs"])))
    print("stage")
    for number, name, _ in stages:
        state, note = rows[number]
        print("  %d %s %s %s" % (number, pad(name, 26), pad(state, 21), note))
    for line in notes:
        print("  note: " + line)
    if current is None:
        print("current: done")
        return 0
    by_number = {s[0]: s for s in stages}
    skills = STAGE6_SKILLS.get(sub[0], by_number[current][2]) if sub else by_number[current][2]
    where = "stage %d (%s)" % (current, by_number[current][1]) + (", step %s" % sub[0] if sub else "")
    nxt = next_feature(ev, current, sub) if flow == "feature" else next_bug(current, notes)
    print("current: %s" % where)
    print("next:    %s" % nxt)
    for name in skills:
        print("         %s %s" % (pad("/" + name, 18), skill_info(repo_root, name)))
    return 0


def main():
    parser = argparse.ArgumentParser(description="Place an issue inside its delivery workflow and name the next step.")
    parser.add_argument("--issue", help="issue number (default: from the current branch name)")
    parser.add_argument("--flow", choices=("feature", "bug"), help="default: from the labels and title")
    parser.add_argument("--repo", help="path inside the target git repo (default: current directory)")
    parser.add_argument("--json", action="store_true", help="print the raw evidence as JSON")
    args = parser.parse_args()
    repo_root = resolve_repo_root(args.repo)
    number = args.issue
    if number is None:
        branch = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, encoding="utf-8", cwd=str(repo_root),
        ).stdout.strip()
        found = re.search(r"issue-(\d+)", branch)
        if not found:
            print("dev-status: cannot infer the issue from branch '%s'; pass --issue <number>" % branch)
            return 2
        number = found.group(1)
    flow = args.flow
    if flow is None:
        probe, _ = pr_ready.gh_json(["issue", "view", number, "--json", "labels,title"], cwd=str(repo_root))
        is_bug = bool(probe) and (
            "bug" in {l["name"] for l in probe.get("labels", [])}
            or (probe.get("title") or "").lower().startswith(("bug(", "fix("))
        )
        flow = "bug" if is_bug else "feature"
    ev = gather(repo_root, int(number), flow)
    if args.json:
        ev.pop("issue", None)
        print(json.dumps(ev, indent=2, ensure_ascii=False, default=str))
        return 0
    if "issue" not in ev:
        return report(repo_root, ev, (), {}, None, None, [])
    stages = FEATURE_STAGES if flow == "feature" else BUG_STAGES
    if flow == "feature":
        rows, notes, current, sub = place_feature(ev)
    else:
        rows, notes, current, sub = place_bug(ev)
    return report(repo_root, ev, stages, rows, current, sub, notes)


def place_feature(ev):
    """(rows, notes, current stage or None, stage-6 sub-step or None)."""
    rows = stage_rows_feature(ev)
    current, sub = None, None
    for stage in (1, 2, 3, 4, 5):
        if rows[stage][0] == "missing":
            current = stage
            break
    if current is None:
        sub = stage6_step(ev)
        if sub:
            current = 6
        elif rows[7][0] != "done":
            current = 7
    return rows, feature_notes(ev, current), current, sub


def place_bug(ev):
    """(rows, notes, current stage or None, None). A closed issue only leaves stage 7 to check."""
    rows, notes = stage_rows_bug(ev)
    current = None
    if ev["issue"]["state"] == "CLOSED":
        if rows[7][0] in ("missing", "closed without record"):
            current = 7
    else:
        for stage, _, _ in BUG_STAGES:
            if rows[stage][0] == "missing":
                current = stage
                break
    return rows, notes, current, None


if __name__ == "__main__":
    sys.exit(main())
