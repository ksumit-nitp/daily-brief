"""Run bin/run-brief in a sandbox with the real Claude, made-up data, no connectors and no user settings.

The live_*.py files use this. They cost money, so test discovery does not run them.
"""
import json
import os
import shutil
import subprocess
import sys
import time

from sandbox import REPO

SHIM = """#!/bin/bash
args=()
while [ $# -gt 0 ]; do
  if [ "$1" = --tools ]; then args+=(--tools "$LIVE_TOOLS"); shift 2; else args+=("$1"); shift; fi
done
HOME="$LIVE_HOME" exec "$LIVE_CLAUDE" "${args[@]}" --strict-mcp-config --setting-sources project --max-budget-usd 3 ${LIVE_MCP:+--mcp-config "$LIVE_MCP"}
"""

# The end of a made-up gh: it prints what answer() returns, with the --json and --jq options.
GH_OUTPUT = r'''def option(*names):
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


GITHUB = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys

args = sys.argv[1:]
folder = os.environ["STUB_DIR"]
open(os.path.join(folder, "gh.log"), "a").write(" ".join(args) + "\n")
PULLS = json.load(open(os.path.join(folder, "pulls.json"), encoding="utf-8"))


def answer():
    text = " ".join(args)
    if args[:2] == ["api", "user"]:
        return {"login": "asha"}
    if args[0] == "search":
        return [row for row in PULLS if row["state"] == "OPEN" and {"login": "asha"} in row["reviewRequests"]] if "review-requested" in text else []
    one = next((row for row in PULLS if re.search(r"{}\b".format(row["repository"]["nameWithOwner"]), text)
                and re.search(r"(?<!\d){}(?!\d)".format(row["number"]), text)), None)
    if one and ("/comments" in text or "/reviews" in text):
        return []
    return one or []


''' + GH_OUTPUT


def pull(repo, number, title, author, day, state="OPEN", reviewer="asha"):
    stamp = "2026-03-{:02d}T06:00:00Z".format(day)
    return {"number": number, "title": title, "url": "https://github.com/example/{}/pull/{}".format(repo, number), "state": state, "body": title,
            "author": {"login": author}, "comments": [], "reviews": [], "createdAt": stamp, "updatedAt": stamp, "isDraft": False,
            "repository": {"name": repo, "nameWithOwner": "example/" + repo}, "labels": [], "assignees": [], "reviewRequests": [{"login": reviewer}],
            "reviewDecision": "APPROVED" if state == "MERGED" else "REVIEW_REQUIRED", "mergeable": "MERGEABLE",
            "statusCheckRollup": [{"name": "test", "conclusion": "SUCCESS", "status": "COMPLETED"}]}


def github(box, pulls):
    """Install a made-up gh that knows these PRs. Its log is gh.log in the folder of the stubs."""
    box.command("gh", GITHUB)
    with open(os.path.join(box.stubs, "pulls.json"), "w", encoding="utf-8") as out:
        json.dump(pulls, out)


def at(day, clock):
    """The epoch second of a day of March 2026, the month of the made-up data."""
    hour, minute = map(int, clock.split(":"))
    return int(time.mktime((2026, 3, day, hour, minute, 0, 0, 0, -1)))


def slack(box, me, users, channels, messages, **more):
    """Write the data of a made-up Slack. Return the MCP settings file that LIVE_MCP takes."""
    data = box.write("slack.json", json.dumps(dict({"me": me, "users": users, "channels": channels, "messages": messages}, **more)))
    server = {"command": sys.executable, "args": [os.path.join(REPO, "tests", "fake_slack.py"), data]}
    return box.write("mcp.json", json.dumps({"mcpServers": {"claude_ai_Slack": server}}))


def make_brief(box, tools, since, **settings):
    box.command("claude", SHIM)
    env = dict(os.environ, PATH=box.stubs + ":" + os.environ["PATH"], STUB_DIR=box.stubs, FAKE_NOW=str(box.now), HOME=box.base,
               BRIEF_ATTEMPTS="1", LIVE_TOOLS=tools, LIVE_HOME=os.environ["HOME"], LIVE_CLAUDE=shutil.which("claude"), **settings)
    started = time.time()
    done = subprocess.run([box.path("bin/run-brief"), "--no-open", "--since", since], env=env, stdin=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, universal_newlines=True, timeout=900)
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    folder = "out/{}/".format(box.day())
    run = json.loads(box.read(folder + "run.json"))
    print("cost: ${:.2f}, {:.1f} min, {}".format(run.get("total_cost_usd") or 0, (time.time() - started) / 60, run.get("models")))
    return json.loads(box.read(folder + "brief.json")), box.read(folder + "index.html")
