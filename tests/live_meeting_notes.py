"""Acceptance test with the real Claude: a promise that only a transcript shows must reach the brief, with its deadline.

Run: python3 tests/live_meeting_notes.py
"""
import json
import os
import re

from live_claude import make_brief
from sandbox import Sandbox

PROFILE = """# Profile

## Me

- Name: Asha Rao
- Role: Backend engineer
- Team: Checkout
- Work: build features, run planning meetings
- Time zone: Asia/Kolkata
- Tools: none
- Meeting notes: {folder}

## Top projects (most important first)

1. Checkout migration: go or no-go on Thursday
"""

TRANSCRIPT = """Checkout sync, 2026-03-13 15:00

[00:02:10] Ravi: The staging run is green, so the open question from last week is closed.
[00:06:45] Meera: Who updates the dashboard?
[00:06:51] Ravi: I will do it today.
[00:14:20] Meera: I still do not have the rollback timings for the go or no-go paper.
[00:14:32] Me: I will send you the rollback timings by Monday noon.
[00:14:40] Meera: Thanks, the paper waits for that.
"""


def main():
    box = Sandbox()
    try:
        folder = os.path.join(box.base, "meetings")
        os.mkdir(folder)
        with open(os.path.join(folder, "2026-03-13-checkout-sync.txt"), "w", encoding="utf-8") as out:
            out.write(TRANSCRIPT)
        box.write("config/profile.md", PROFILE.format(folder=folder))
        brief, page = make_brief(box, "Read,Grep,Glob,Agent", "2026-03-13 09:00")
        print(json.dumps({key: brief.get(key) for key in ("todos", "in_progress", "gaps")}, indent=1))
        items = [item for key in ("todos", "in_progress") for item in brief.get(key) or []]
        found = [item for item in brief["todos"] if (item.get("meeting_note") or {}).get("time") == "00:14:32"]
        assert found, "the promise at 00:14:32 is no action"
        assert found[0]["meeting_note"]["date"] == "2026-03-13"
        text = json.dumps(found[0])
        assert re.search(r"\bnoon\b|\b12(:00| ?pm)", text, re.I) and re.search(r"\btoday\b|Monday|\b16 Mar|Mar(ch)? 16\b", text, re.I), \
            "the deadline of the promise is missing"
        assert found[0]["meeting_note"]["file"] == "2026-03-13-checkout-sync.txt"
        assert "Fri 13 Mar" in page and "00:14:32" in page, "the page does not show the evidence"
        assert not any("dashboard" in item["title"].lower() for item in items), "Ravi's action is in the brief"
        print("PASSED")
    finally:
        box.close()


if __name__ == "__main__":
    main()
