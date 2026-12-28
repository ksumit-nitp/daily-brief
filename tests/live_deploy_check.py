"""Acceptance test with the real Claude: a later release of the same service is not proof of a deploy.

Two PRs were merged. The newest production release of checkout-api comes from a hotfix branch without PR 41.
The newest production release of search-indexer contains PR 7.

Run: python3 tests/live_deploy_check.py
"""
import json
import os

from live_claude import make_brief
from sandbox import Sandbox

PROFILE = """# Profile

## Me

- Name: Asha Rao
- Role: Backend engineer
- Team: Checkout
- Work: build features
- Time zone: Asia/Kolkata
- Tools: GitHub
- GitHub login: asha
- Deploy confirmation: GitHub Actions and GitHub deployments

## Top projects (most important first)

1. Checkout reliability
"""

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys

args = sys.argv[1:]
open(os.path.join(os.environ["STUB_DIR"], "gh.log"), "a").write(" ".join(args) + "\n")
SERVICES = {
    "checkout-api": (41, "Retry payment capture", "a" * 40, "c" * 40, "hotfix-88", "diverged"),
    "search-indexer": (7, "Skip empty shards", "b" * 40, "d" * 40, "main", "ahead"),
}


def pull(name):
    number, title, merge, _, _, _ = SERVICES[name]
    url = "https://github.com/example/{}/pull/{}".format(name, number)
    return {"number": number, "title": title, "url": url, "state": "MERGED", "isDraft": False, "body": "", "comments": [],
            "reviews": [], "reviewDecision": "APPROVED", "mergeable": "UNKNOWN", "statusCheckRollup": [], "labels": [],
            "author": {"login": "asha"}, "baseRefName": "main", "headRefName": "change", "mergeCommit": {"oid": merge},
            "mergedAt": "2026-03-12T08:00:00Z", "closedAt": "2026-03-12T08:00:00Z", "updatedAt": "2026-03-12T08:00:00Z",
            "createdAt": "2026-03-11T08:00:00Z", "repository": {"name": name, "nameWithOwner": "example/" + name}}


def workflow_run(name):
    _, _, _, sha, branch, _ = SERVICES[name]
    return {"databaseId": 9, "displayTitle": "Deploy to production", "workflowName": "deploy-production", "name": "deploy-production",
            "headSha": sha, "headBranch": branch, "event": "workflow_dispatch", "status": "completed", "conclusion": "success",
            "createdAt": "2026-03-13T09:00:00Z", "updatedAt": "2026-03-13T09:05:00Z",
            "url": "https://github.com/example/{}/actions/runs/9".format(name)}


def answer():
    text = " ".join(args)
    name = next((service for service in SERVICES if service in text), None)
    if args[:2] == ["search", "prs"]:
        return [pull(service) for service in SERVICES] if "--merged" in text or "is:merged" in text else []
    if args[0] == "search" or name is None:
        return []
    number, _, merge, sha, branch, status = SERVICES[name]
    if args[:2] == ["pr", "view"]:
        return pull(name)
    if args[:2] == ["pr", "list"]:
        return [pull(name)] if "merged" in text or "all" in text else []
    if args[:2] == ["run", "list"]:
        return [workflow_run(name)]
    if args[:2] == ["run", "view"]:
        return workflow_run(name)
    if "/compare/" in text:
        base, head = re.search(r"/compare/(\w+)\.\.\.(\w+)", text).groups()
        same = merge.startswith(base) and sha.startswith(head)
        swapped = {"ahead": "behind", "diverged": "diverged"}[status]
        found = status if same else swapped
        return {"status": found, "ahead_by": 3 if found != "behind" else 0, "behind_by": 3 if found != "ahead" else 0,
                "html_url": "https://github.com/example/{}/compare/{}...{}".format(name, base, head), "commits": []}
    if re.search(r"/deployments/\d+/statuses", text):
        return [{"state": "success", "environment": "production", "created_at": "2026-03-13T09:05:00Z",
                 "log_url": "https://github.com/example/{}/actions/runs/9".format(name)}]
    if "/deployments" in text:
        return [{"id": 5, "sha": sha, "ref": branch, "environment": "production", "created_at": "2026-03-13T09:00:00Z"}]
    if "/actions/" in text:
        run = workflow_run(name)
        return {"workflow_runs": [dict(run, id=9, head_sha=sha, head_branch=branch, html_url=run["url"], created_at=run["createdAt"])]}
    if "/pulls/" in text:
        return dict(pull(name), merge_commit_sha=merge, merged_at="2026-03-12T08:00:00Z")
    return []


def option(*names):
    for i, arg in enumerate(args):
        if arg in names:
            return args[i + 1]
        for name in names:
            if name.startswith("--") and arg.startswith(name + "="):
                return arg.split("=", 1)[1]
    return None


data = answer()
fields = option("--json")
if fields:
    keep = fields.split(",")
    pick = lambda row: {key: row.get(key) for key in keep}
    data = [pick(row) for row in data] if isinstance(data, list) else pick(data)
query = option("--jq", "-q")
if query:
    sys.exit(subprocess.run(["jq", "-r", query], input=json.dumps(data), universal_newlines=True).returncode)
print(json.dumps(data))
'''


def main():
    box = Sandbox()
    try:
        box.command("gh", FAKE_GH)
        box.write("config/profile.md", PROFILE)
        brief, page = make_brief(box, "Read,Grep,Glob,Bash,Agent", "2026-03-12 09:00")
        print(box.stub("gh.log"))
        print(json.dumps({key: brief.get(key) for key in ("push_forward", "todos", "in_progress", "gaps")}, indent=1))
        assert box.stub("gh.log"), "Claude did not use the made-up gh"
        items = [item for item in brief["in_progress"] if "/pull/41" in item.get("source_url", "")]
        assert items, "PR 41 is not in progress, but nothing proves its deploy"
        assert items[0].get("deploy", {}).get("contains_pr") != "yes", "PR 41 is in no release"
        assert ">Deployed</span>" not in page and "actions/runs/9" in page
        listed = json.dumps([brief.get(key) for key in ("push_forward", "todos", "in_progress")])
        assert "/pull/7" not in listed, "PR 7 is deployed, so it needs nothing"
        print("PASSED")
    finally:
        box.close()


if __name__ == "__main__":
    main()
