#!/usr/bin/env python3
"""Print the previous brief for the prompt: one JSON object for each item, with only what the agent needs to check it again.

Usage: previous.py BRIEF_JSON DAY
"""
import json
import sys
from pathlib import Path

NEEDED = ("task_id", "kind", "label", "title", "why_now", "body", "stage", "state", "next_step", "blocker", "asked_on", "refs", "source_url",
          "evidence", "meeting_note", "deploy")


def items(brief):
    for section in ("todos", "push_forward", "in_progress"):
        for item in brief.get(section) or []:
            yield dict({"section": section}, **{name: item[name] for name in NEEDED if item.get(name)})
    for item in brief.get("updates") or []:
        yield {"section": "updates", "title": item.get("title"), "source_url": item.get("source_url")}


def main():
    path, day = sys.argv[1:]
    brief = json.loads(Path(path).read_text(encoding="utf-8"))
    lines = ["- Previous brief of {} (one JSON object for each item, in the order of that page):".format(day)]
    lines += ["  " + json.dumps(item, ensure_ascii=False) for item in items(brief)]
    lines += ["- The previous brief did not read: {}".format(" ".join(gap.split())) for gap in brief.get("gaps") or []]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
