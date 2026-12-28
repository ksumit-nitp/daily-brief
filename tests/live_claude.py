"""Run bin/run-brief in a sandbox with the real Claude, made-up data, no connectors and no user settings.

The live_*.py files use this. They cost money, so test discovery does not run them.
"""
import json
import os
import shutil
import subprocess

SHIM = """#!/bin/bash
args=()
while [ $# -gt 0 ]; do
  if [ "$1" = --tools ]; then args+=(--tools "$LIVE_TOOLS"); shift 2; else args+=("$1"); shift; fi
done
HOME="$LIVE_HOME" exec "$LIVE_CLAUDE" "${args[@]}" --strict-mcp-config --setting-sources project --max-budget-usd 3
"""


def make_brief(box, tools, since):
    box.command("claude", SHIM)
    env = dict(os.environ, PATH=box.stubs + ":" + os.environ["PATH"], STUB_DIR=box.stubs, FAKE_NOW=str(box.now), HOME=box.base,
               BRIEF_ATTEMPTS="1", LIVE_TOOLS=tools, LIVE_HOME=os.environ["HOME"], LIVE_CLAUDE=shutil.which("claude"))
    done = subprocess.run([box.path("bin/run-brief"), "--no-open", "--since", since], env=env, stdin=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, universal_newlines=True, timeout=900)
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    folder = "out/{}/".format(box.day())
    print("cost: ${:.2f}".format(json.loads(box.read(folder + "run.json")).get("total_cost_usd") or 0))
    return json.loads(box.read(folder + "brief.json")), box.read(folder + "index.html")
