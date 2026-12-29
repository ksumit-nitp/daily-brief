"""Acceptance test with the real Claude: Gmail is not connected and one Slack channel cannot be read. The rest works.

- Friday's brief had an action from that channel, with a deadline, and one from Gmail. Both stay, and the page says that they
  were not checked.
- Ravi's PR was also on Friday's page. It was merged on Saturday, so it is no action and no work.
- The next brief reads Gmail and this one channel again from Friday, not all of Slack.

Run: python3 tests/live_source_failure.py
"""
import json
import re

from live_claude import at, github, make_brief, pull, slack
from sandbox import Sandbox

PROFILE = """# Profile

## Me

- Name: Asha Rao
- Role: Backend engineer
- Work: build features, review code
- Time zone: Asia/Kolkata
- Tools: Slack, GitHub, Gmail
- GitHub login: asha
- Slack user ID: U0ASHA

## Top projects (most important first)

1. Order export: a daily export that works
"""


def action(task, title, kind, asked, url, why):
    return {"task_id": task, "kind": kind, "label": "Order export", "title": title, "body": title + ".", "why_now": why, "asked_on": asked,
            "source_url": url, "source_name": {"github.com": "GitHub", "mail.google.com": "Gmail"}.get(url.split("/")[2], "Slack")}


PREVIOUS = {"greeting": "A calm Friday.", "in_progress": [], "updates": [], "day": {"calendar_connected": False, "events": []}, "looking_ahead": "",
            "sources": [], "items_read": 9, "todos": [
                action("omar-order-export", "Send Omar the export of the old orders", "reply", "2026-03-11",
                       "https://example.slack.com/archives/C0EXPORT/p{}000000".format(at(11, "15:00")), "Omar needs it for the audit on 18 March"),
                action("tara-budget", "Send Tara the numbers for the budget", "reply", "2026-03-12",
                       "https://mail.google.com/mail/u/0/#inbox/18e3f0a1b2c3d4e5", "Tara closes the budget on 19 March"),
                action("web-app-31-review", "Review Ravi's PR for the export button", "review", "2026-03-12",
                       "https://github.com/example/web-app/pull/31", "Ravi sent it to you")]}


def main():
    box = Sandbox()
    try:
        github(box, [pull("web-app", 31, "Add the export button", "ravi", 14, state="MERGED")])
        config = slack(box, "U0ASHA", {"U0ASHA": "Asha Rao", "U0OMAR": "Omar Ali"}, {"C0EXPORT": "order-export", "C0TEAM": "orders-team"},
                       {"C0EXPORT": [[at(11, "15:00"), "U0OMAR", "Asha, please send me the export of the old orders. I need it for the audit on 18 March."]],
                        "C0TEAM": [[at(14, "11:00"), "U0OMAR", "The office is closed on 27 March."]]}, down=["C0EXPORT"])
        box.write("config/profile.md", PROFILE)
        box.write("out/2026-03-13/brief.json", json.dumps(PREVIOUS))
        box.write("out/2026-03-13/scan.json", json.dumps({"since": at(12, "10:00"), "until": at(13, "10:00")}))
        box.write("out/2026-03-13/index.html", "previous")
        brief, page = make_brief(box, "Read,Grep,Glob,Bash,Agent,ToolSearch", "2026-03-13 10:00", LIVE_MCP=config)
        for item in brief["todos"]:
            print("todos | {} | {} | {}".format(item["title"], item.get("why_now"), item.get("body")))
        print("gaps:", brief.get("gaps"))
        kept = {item["task_id"]: item for item in brief["todos"]}
        assert sorted(kept) == ["omar-order-export", "tara-budget"], "both people still wait, and the merged PR is no action"
        assert not any("web-app" in json.dumps(item) for item in brief["in_progress"]), "the merged PR is no work"
        assert all(item.get("not_checked") for item in kept.values())
        for before, deadline in zip(PREVIOUS["todos"], ("18 Mar|Mar(ch)? 18", "19 Mar|Mar(ch)? 19")):
            item = kept[before["task_id"]]
            assert (item["asked_on"], item["source_url"]) == (before["asked_on"], before["source_url"])
            assert re.search(deadline, json.dumps(item)), "the deadline of Friday's page stays"
        assert page.count("Not checked today, because its source could not be read.") == 2
        starts = json.loads(box.read("out/{}/scan.json".format(box.day())))["unread"]
        in_slack = [name for name in starts if name.startswith("Slack")]
        assert len(in_slack) == 1 and "order-export" in in_slack[0], starts
        assert starts.get("Gmail") == starts[in_slack[0]] == at(13, "10:00"), starts
        print("PASSED")
    finally:
        box.close()


if __name__ == "__main__":
    main()
