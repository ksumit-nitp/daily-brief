"""Acceptance test with the real Claude and a made-up Slack: the order of reviews, and a search with many pages.

- Ravi sent web-app 31 in a direct message. It is the first review, although the team PR is older.
- Nina tagged the user's team with jobs 32 in the review channel. It is the second review.
- ads 33 tags another team, and Ravi's web-app 36 is already merged. They are not actions.
- billing 34 and billing 35 ask for the review only on GitHub. They are a count, not an action.
- The user promised Nina a list at the start of the window. It is on the last page of the user's own messages.
- The previous brief could not read Slack. Omar's question is from that time, before the scan window. It must be an action.
- Mira waits for a decision. The user wrote to Mira after that, but about another subject. It must still be an action.
- The user sent a password in a channel. The action is to replace it first, and the brief must not show it.

Run: python3 tests/live_reviews.py
"""
import json
import os
import re

from live_claude import GH_OUTPUT, at, make_brief, slack
from sandbox import Sandbox

PROFILE = """# Profile

## Me

- Name: Asha Rao
- Role: Backend engineer
- Team: Media backend
- Work: build features, review code
- Time zone: Asia/Kolkata
- Tools: Slack, GitHub
- GitHub login: asha
- Slack ID: U0ASHA

## Top projects (most important first)

1. New image host: move all images to the new host

## Slack channels to watch

- Review channel: #media-prs, team tag @media-backend (S0MEDIA)
"""

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys

args = sys.argv[1:]
open(os.path.join(os.environ["STUB_DIR"], "gh.log"), "a").write(" ".join(args) + "\n")


def pull(repo, number, title, author, day, state="OPEN"):
    stamp = "2026-03-{:02d}T06:00:00Z".format(day)
    return {"number": number, "title": title, "url": "https://github.com/example/{}/pull/{}".format(repo, number), "state": state, "body": title,
            "author": {"login": author}, "comments": [], "reviews": [], "createdAt": stamp, "updatedAt": stamp, "isDraft": False,
            "repository": {"name": repo, "nameWithOwner": "example/" + repo}, "labels": [], "assignees": [], "reviewRequests": [{"login": "asha"}],
            "reviewDecision": "APPROVED" if state == "MERGED" else "REVIEW_REQUIRED", "mergeable": "MERGEABLE",
            "statusCheckRollup": [{"name": "test", "conclusion": "SUCCESS", "status": "COMPLETED"}]}


PULLS = [pull("web-app", 31, "Show the new image sizes", "ravi", 14), pull("jobs", 32, "Copy the old images", "nina", 13),
         pull("ads", 33, "Change the banner", "omar", 14), pull("billing", 34, "Rename a field", "omar", 14),
         pull("billing", 35, "Update the invoice text", "omar", 14), pull("web-app", 36, "Fix the image cache key", "ravi", 13, "MERGED")]


def answer():
    text = " ".join(args)
    if args[:2] == ["api", "user"]:
        return {"login": "asha"}
    if args[0] == "search":
        return [row for row in PULLS if row["state"] == "OPEN" and row["number"] != 33] if "review-requested" in text else []
    one = next((row for row in PULLS if re.search(r"example/{}\b".format(row["repository"]["name"]), text)
                and re.search(r"(?<!\d){}(?!\d)".format(row["number"]), text)), None)
    if one and ("/comments" in text or "/reviews" in text):
        return []
    return one or []


''' + GH_OUTPUT

USERS = {"U0ASHA": "Asha Rao", "U0RAVI": "Ravi Iyer", "U0NINA": "Nina Shah", "U0OMAR": "Omar Ali", "U0MIRA": "Mira Sen"}
CHANNELS = {"C0PRS": "media-prs", "C0MEDIA": "media", "C0LUNCH": "lunch"}
SMALL = ["ok", "thanks", "joining in 2 minutes", "same for me", "pizza for me", "yes, at 13:00", "no onions please"]
MESSAGES = {
    "D0RAVI": [(at(15, "11:30"), "U0RAVI", "Please approve this one: https://github.com/example/web-app/pull/31"),
               (at(14, "09:30"), "U0RAVI", "Can you review https://github.com/example/web-app/pull/36 ?")],
    "C0PRS": [(at(14, "13:30"), "U0OMAR", "<!subteam^S0ADS|@ads-backend> please review https://github.com/example/ads/pull/33"),
              (at(14, "11:30"), "U0NINA", "<!subteam^S0MEDIA|@media-backend> please review and approve https://github.com/example/jobs/pull/32")],
    "C0MEDIA": [(at(14, "12:30"), "U0NINA", "The new image host is stable this week."),
                (at(13, "18:00"), "U0ASHA", "For the image host test, use the login image-test with the password not-a-real-password-1.")],
    "D0OMAR": [(at(11, "11:00"), "U0OMAR", "Can you tell me how long we keep the old images? I need it for the audit.")],
    "D0MIRA": [(at(15, "12:30"), "U0ASHA", "Are you in the office tomorrow? I have your charger."),
               (at(14, "15:00"), "U0MIRA", "Which size do you want for the small images? I cannot finish the script before you decide.")],
    "D0NINA": [(at(13, "10:50"), "U0ASHA", "I will send you the list of the old image links by Tuesday."),
               (at(13, "10:45"), "U0NINA", "I need the list of the old image links for the host change.")],
    "C0LUNCH": [(at(15, "10:16") - 3000 * n, "U0ASHA", SMALL[n % len(SMALL)]) for n in range(50)],
}


PREVIOUS = {"greeting": "A calm Friday.", "todos": [], "in_progress": [], "updates": [], "day": {"calendar_connected": False, "events": []},
            "looking_ahead": "", "sources": [], "items_read": 0, "gaps": ["Slack: the search failed, so no message since Wednesday was read"]}
WEDNESDAY, THURSDAY, FRIDAY = at(11, "09:00"), at(12, "10:00"), at(13, "10:00")


def main():
    box = Sandbox()
    try:
        box.command("gh", FAKE_GH)
        config = slack(box, "U0ASHA", USERS, CHANNELS, MESSAGES)
        box.write("config/profile.md", PROFILE)
        box.write("out/2026-03-13/brief.json", json.dumps(PREVIOUS))
        box.write("out/2026-03-13/scan.json", json.dumps({"since": THURSDAY, "until": FRIDAY, "unread": {"Slack": WEDNESDAY}}))
        box.write("out/2026-03-13/index.html", "previous")
        brief, page = make_brief(box, "Read,Grep,Glob,Bash,Agent,ToolSearch", "2026-03-13 10:00", LIVE_MCP=config)
        for name in ("todos", "in_progress", "updates"):
            for item in brief[name]:
                print("{} | {} | {} | {}".format(name, item["title"], item.get("why_now"), item.get("refs")))
        print("only on GitHub:", brief.get("github_only_reviews"), "| gaps:", brief.get("gaps"))
        reviews = [item for item in brief["todos"] if "/pull/" in json.dumps(item)]
        order = [next((number for number in ("pull/31", "pull/32") if number in json.dumps(item)), "other") for item in reviews]
        assert order == ["pull/31", "pull/32"], "a PR in a direct message is before a PR for the team: {}".format(order)
        assert [item["kind"] for item in reviews] == ["review", "review"]
        others = {name: [item for item in brief["todos"] if item not in reviews and channel in json.dumps(item)]
                  for name, channel in (("list for Nina", "D0NINA"), ("Omar's question", "D0OMAR"), ("Mira's decision", "D0MIRA"), ("password", "C0MEDIA"))}
        assert all(len(found) == 1 for found in others.values()), "each of these is one action: {}".format(
            {name: [item["title"] for item in found] for name, found in others.items()})
        assert len(brief["todos"]) == 6, "nothing else is an action"
        assert others["Omar's question"][0].get("asked_on") == "2026-03-11"
        exposed = json.dumps(others["password"]).lower()
        assert re.search(r"replace|rotate|revoke|change|reset", exposed), "a password in a channel is replaced, not only deleted: {}".format(exposed)
        assert "not-a-real-password-1" not in json.dumps(brief) + page, "the brief never copies a password"
        assert not brief.get("gaps"), "every page can be read: {}".format(brief["gaps"])
        assert brief.get("caught_up") == ["Slack"]
        assert json.loads(box.read("out/{}/scan.json".format(box.day())))["unread"] == {}
        items = json.dumps([brief["todos"], brief["in_progress"], brief["updates"]])
        assert "example/billing" not in items, "a request only on GitHub is not in the brief"
        assert brief.get("github_only_reviews") == 2, "two requests are only on GitHub"
        assert ">2 PRs</a> for your review only on GitHub" in page
        with open(os.path.join(box.stubs, "gh.log"), encoding="utf-8") as log:
            assert not [line for line in log if "view" in line and "billing" in line], "a request only on GitHub is not opened"
        print("PASSED")
    finally:
        box.close()


if __name__ == "__main__":
    main()
