"""Acceptance test with the real Claude and a made-up Slack: what the user marked as done or snoozed on Friday's page.

- Ravi's rollout date is done. On Sunday Ravi wrote that the date does not work and needs a new one. It is an action
  again, and the page says why.
- Nina's prices are done, and Nina only said thanks. The review of web-app 31 is done, but GitHub still asks for it.
  Both stay out.
- Omar's holiday plan is snoozed until Wednesday. Omar asked again on Sunday. It stays out, and the page names it.
- Mira's audit questions are snoozed until today, and they are still open. It is an action, with the date of the ask.
- Tara's logo question is snoozed until today, but Tara took it back on Saturday. It stays out, and the page says why.

Run: python3 tests/live_marks.py
"""
import html
import json
import os
import sys
from unittest import mock

from live_claude import at, github, make_brief, pull, slack
from sandbox import REPO, Sandbox

sys.path.insert(0, os.path.join(REPO, "bin"))
import marks  # noqa: E402

PROFILE = """# Profile

## Me

- Name: Asha Rao
- Role: Backend engineer
- Work: build features, review code
- Time zone: Asia/Kolkata
- Tools: Slack, GitHub
- GitHub login: asha
- Slack user ID: U0ASHA

## Top projects (most important first)

1. New image host: move all images to the new host
"""

USERS = {"U0ASHA": "Asha Rao", "U0RAVI": "Ravi Iyer", "U0NINA": "Nina Shah", "U0OMAR": "Omar Ali", "U0MIRA": "Mira Sen", "U0TARA": "Tara Das"}
MESSAGES = {
    "D0RAVI": [(at(11, "10:00"), "U0RAVI", "Which day do you want for the rollout of the new image host? I need a date for the plan."),
               (at(13, "16:00"), "U0ASHA", "Let us take the 25th."),
               (at(15, "11:00"), "U0RAVI", "The 25th does not work, the sale runs until the 27th. Which other day do you want? I must close the plan on Tuesday.")],
    "D0NINA": [(at(12, "09:00"), "U0NINA", "Please send me the prices of the old image host."),
               (at(13, "15:00"), "U0ASHA", "It costs 40 per month for each server."), (at(14, "10:00"), "U0NINA", "Thank you, that is all I need.")],
    "D0OMAR": [(at(12, "12:00"), "U0OMAR", "Please send me your holiday plan for April."), (at(15, "10:00"), "U0OMAR", "Did you have time for the holiday plan?")],
    "D0MIRA": [(at(11, "15:00"), "U0MIRA", "Three questions for the audit: who can delete an image, how long do we keep the logs, and where are the backups?")],
    "D0TARA": [(at(12, "11:00"), "U0TARA", "Which logo do you want on the upload page, the old or the new one?"),
               (at(14, "12:00"), "U0TARA", "You can forget my question about the logo. We keep the old one.")],
}


def action(task, title, kind, asked, place):
    url = place if place.startswith("https") else "https://example.slack.com/archives/{}/p{}000000".format(place, MESSAGES[place][0][0])
    return {"task_id": task, "kind": kind, "label": "New image host", "title": title, "body": title + ".", "why_now": "Someone waits",
            "asked_on": "2026-03-" + asked, "source_url": url, "source_name": "GitHub" if "github" in url else "Slack"}


ACTIONS = [(action("rollout-date", "Tell Ravi the rollout date", "reply", "11", "D0RAVI"), "done", None),
           (action("host-prices", "Send Nina the prices of the old host", "reply", "12", "D0NINA"), "done", None),
           (action("web-app-31-review", "Review Ravi's PR for the image sizes", "review", "12", "https://github.com/example/web-app/pull/31"), "done", None),
           (action("holiday-plan", "Send Omar your holiday plan", "reply", "12", "D0OMAR"), "snoozed", "2026-03-18"),
           (action("audit-questions", "Answer Mira's audit questions", "reply", "11", "D0MIRA"), "snoozed", "2026-03-16"),
           (action("logo-choice", "Choose the logo for Tara", "reply", "12", "D0TARA"), "snoozed", "2026-03-16")]


def main():
    box = Sandbox()
    try:
        github(box, [pull("web-app", 31, "Show the new image sizes", "ravi", 12)])
        config = slack(box, "U0ASHA", USERS, {"C0MEDIA": "media"}, MESSAGES)
        box.write("config/profile.md", PROFILE)
        previous = {"greeting": "A calm Friday.", "todos": [item for item, _, _ in ACTIONS], "in_progress": [], "updates": [],
                    "day": {"calendar_connected": False, "events": []}, "looking_ahead": "", "sources": [], "items_read": 9, "gaps": []}
        box.write("out/2026-03-13/brief.json", json.dumps(previous))
        box.write("out/2026-03-13/scan.json", json.dumps({"since": at(12, "10:00"), "until": at(13, "10:00")}))
        box.write("out/2026-03-13/index.html", "previous")
        with mock.patch("time.time", return_value=at(13, "17:00")):
            for item, state, until in ACTIONS:
                marks.set_mark(box.path("out"), "2026-03-13", item["task_id"], state, until)
        brief, page = make_brief(box, "Read,Grep,Glob,Bash,Agent,ToolSearch", "2026-03-13 10:00", LIVE_MCP=config)
        page = html.unescape(page)
        for name in ("todos", "in_progress", "updates"):
            for item in brief[name]:
                print("{} | {} | {} | {}".format(name, item["task_id"], item["title"], item.get("reopened")))
        shown = json.loads(box.read("out/2026-03-16/scan.json"))["marks"]
        print("marks:", {name: [mark["task"] for mark in shown[name]] for name in ("hidden", "done", "closed", "gone")}, "| notes:", list(shown["notes"]))
        print("closed:", brief.get("closed"))
        todos = {item["task_id"]: item for item in brief["todos"]}
        assert sorted(todos) == ["audit-questions", "rollout-date"], "only these two need the user: {}".format(sorted(todos))
        assert todos["rollout-date"].get("reopened", {}).get("on") == "2026-03-15", "Ravi's new question opens the action again"
        assert "Open again, 15 Mar</span>" in page
        assert todos["audit-questions"].get("asked_on") == "2026-03-11"
        assert "Snoozed until Wed 18 Mar: Send Omar your holiday plan." in page
        assert "but it is closed: Choose the logo for Tara. " in page
        assert "did not check this again" not in page, "the agent checked both snoozed actions itself"
        for title in ("Send Nina the prices of the old host", "Review Ravi's PR for the image sizes"):
            assert "marked it as done on 13 Mar: {}.".format(title) in page
        assert not brief["in_progress"], "nothing here is work in progress"
        print("PASSED")
    finally:
        box.close()


if __name__ == "__main__":
    main()
