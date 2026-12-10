#!/usr/bin/env python3
"""Gate for ``gh pr ready``: the conditions the feature workflow requires before a
PR leaves draft, checked mechanically.

    python3 scripts/pr_ready.py              # the PR of the current branch
    python3 scripts/pr_ready.py --pr 102

All five must pass:

  checks   no failing, cancelled or pending check
  body     the PR body carries the /pr sections: ## Summary, ## Evidence, ## Merge Danger
  closes   every "Closes|Fixes|Resolves #N" names an issue whose task list has no
           unchecked "- [ ]" box (otherwise link it as "Refs #N")
  review   a comment or review that labels a finding Required or Critical is followed
           by a later comment saying it was addressed, resolved or fixed (heuristic)
  merge    GitHub does not report the PR as CONFLICTING

Needs an authenticated ``gh`` CLI. Python >= 3.9, standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

PR_SECTIONS = ("Summary", "Evidence", "Merge Danger")
LINK_RE = re.compile(
    r"\b(?:close|closes|closed|fix|fixes|fixed|resolve|resolves|resolved)\s*:?\s+#(\d+)",
    re.I,
)
UNCHECKED_RE = re.compile(r"^[ \t]*[-*][ \t]+\[ \](.*)$", re.M)
# A label the way reviewers write it: "**Required (…)**", "Critical:", "- Required: …".
# Prose such as "no Critical found" does not match.
MARKER_RE = re.compile(r"\b(?:Required|Critical)\b[ \t]*(?:\*\*|[-—–:：(])")
ADDRESSED_RE = re.compile(r"\b(?:addressed|resolved|fixed)\b", re.I)
FAILING_BUCKETS = ("fail", "cancel")


def gh_json(args, cwd=None):
    """Run ``gh <args>`` and return (parsed JSON, error text).

    ``gh pr checks`` exits non-zero on failing checks while still printing JSON,
    so the exit code is not consulted.
    """
    proc = subprocess.run(["gh"] + args, capture_output=True, encoding="utf-8", cwd=cwd)
    try:
        return json.loads(proc.stdout), ""
    except json.JSONDecodeError:
        err = proc.stderr.strip() or proc.stdout.strip()
        return None, err or "gh %s printed no JSON" % " ".join(args)


def check_checks(number, cwd=None, allow_no_checks=False):
    data, err = gh_json(["pr", "checks", number, "--json", "name,state,bucket"], cwd=cwd)
    if data is None:
        if allow_no_checks and "no checks reported" in err.lower():
            return True, ["no checks reported (allowed via --allow-no-checks)"]
        return False, ["cannot read checks: %s" % err]
    failing = ["%s (%s)" % (c["name"], c["state"]) for c in data if c["bucket"] in FAILING_BUCKETS]
    pending = [c["name"] for c in data if c["bucket"] == "pending"]
    if not data:
        if allow_no_checks:
            return True, ["no checks reported (allowed via --allow-no-checks)"]
        return False, ["no checks reported yet"]
    details = []
    if failing:
        details.append("failing: " + ", ".join(failing))
    if pending:
        details.append("pending: " + ", ".join(pending))
    if details:
        return False, details
    return True, ["%d checks, none failing or pending" % len(data)]


def check_body(body):
    missing = [
        s
        for s in PR_SECTIONS
        if not re.search(r"^##[ \t]+" + re.escape(s) + r"[ \t]*$", body, re.M | re.I)
    ]
    if missing:
        return False, ["missing /pr section(s): " + ", ".join("## " + s for s in missing)]
    return True, ["has " + ", ".join("## " + s for s in PR_SECTIONS)]


def check_closes(body, cwd=None):
    ok, details = True, []
    for number in dict.fromkeys(LINK_RE.findall(body)):
        issue, err = gh_json(["api", "repos/{owner}/{repo}/issues/%s" % number], cwd=cwd)
        if issue is None:
            ok = False
            details.append("#%s: cannot read the linked issue (%s)" % (number, err))
            continue
        if "pull_request" in issue:
            details.append("#%s is a pull request: no task list to check" % number)
            continue
        unchecked = [" ".join(line.split()) for line in UNCHECKED_RE.findall(issue.get("body") or "")]
        if unchecked:
            ok = False
            details.append(
                "#%s '%s' still has unchecked items; link it as 'Refs #%s' until they are done:"
                % (number, issue.get("title"), number)
            )
            details += ["    - [ ] " + line[:100] for line in unchecked]
        else:
            details.append("#%s: every task-list item is checked" % number)
    if not details:
        details = ["no Closes/Fixes/Resolves link in the body"]
    return ok, details


def check_review(pr):
    items = [
        (c.get("createdAt", ""), (c.get("author") or {}).get("login", ""), c.get("body") or "", c.get("url", ""))
        for c in pr.get("comments", [])
    ]
    items += [
        (r.get("submittedAt", ""), (r.get("author") or {}).get("login", ""), r.get("body") or "", r.get("url", ""))
        for r in pr.get("reviews", [])
    ]
    items.sort(key=lambda item: item[0])
    ok, details, markers = True, [], 0
    for index, (_, who, text, url) in enumerate(items):
        if not MARKER_RE.search(text):
            continue
        markers += 1
        if any(ADDRESSED_RE.search(later[2]) for later in items[index + 1:]):
            details.append("Required/Critical findings in %s have a later addressed/resolved comment" % url)
        else:
            ok = False
            details.append(
                "%s (%s) marks findings Required/Critical and no later comment says "
                "addressed, resolved or fixed" % (url, who)
            )
    if not markers:
        details = ["no comment or review labels a finding Required or Critical"]
    return ok, details


def check_merge(pr):
    state = pr.get("mergeable")
    if state == "CONFLICTING":
        return False, ["GitHub reports merge conflicts with the base branch"]
    return True, ["mergeable: %s" % state]


def main():
    parser = argparse.ArgumentParser(description="Mechanical gate before gh pr ready.")
    parser.add_argument("--pr", help="PR number (default: the PR of the current branch)")
    parser.add_argument("--repo", help="path inside the target git repo (default: current directory)")
    parser.add_argument("--allow-no-checks", action="store_true", help="pass when the repo has no CI checks configured")
    args = parser.parse_args()
    cwd = args.repo or None
    target = args.pr.lstrip("#") if args.pr else None
    if target is None:
        data, err = gh_json(["pr", "view", "--json", "number"], cwd=cwd)
        if data is None:
            print("pr-ready: FAIL - no PR found for the current branch (%s); pass --pr <number>" % err)
            return 2
        target = str(data["number"])

    pr, err = gh_json(["pr", "view", target, "--json", "url,isDraft,mergeable,body,comments,reviews"], cwd=cwd)
    if pr is None:
        print("pr-ready: FAIL - cannot read PR #%s (%s)" % (target, err))
        return 2
    print("pr-ready: checking %s%s" % (pr["url"], " (still draft)" if pr.get("isDraft") else ""))

    results = [
        ("checks", check_checks(target, cwd=cwd, allow_no_checks=args.allow_no_checks)),
        ("body", check_body(pr.get("body") or "")),
        ("closes", check_closes(pr.get("body") or "", cwd=cwd)),
        ("review", check_review(pr)),
        ("merge", check_merge(pr)),
    ]
    for name, (ok, details) in results:
        print("%-4s %s" % ("PASS" if ok else "FAIL", name))
        for line in details:
            print("       " + line)
    failed = [name for name, (ok, _) in results if not ok]
    if failed:
        print("pr-ready: FAIL (%s)" % ", ".join(failed))
        return 1
    print("pr-ready: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
