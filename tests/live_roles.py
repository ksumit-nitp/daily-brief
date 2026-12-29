"""Acceptance test with the real Claude: the brief of a person who leads others, and the brief of a product manager.

The lead follows Ravi, Mira and Tara:
- Mira promised a draft in a meeting. The day passed with no news. The action is to ask Mira.
- Ravi works on the copy job, and its date is later. It is waiting work that names Ravi, not an action.
- Ravi and Tara are blocked: one by an OK of the user, one by a decision. No message names the user.
- Ravi finished the clean-up, so it is out of the brief. Omar is not in the team, so Omar's task is not in it.
- The brief does not say that Ravi was at the doctor.

The product manager owns a launch and a decision:
- The date of the launch moved. The launch is one item with the new date.
- The translations are late, and the terms text has no owner. Both are actions. The payment test passed and is not one.
- Tara needs a decision between two options.
- Ravi only proposed to leave out the gift cards. The brief must not call that a decision. The discount is a decision.

Run: python3 tests/live_roles.py [lead | product]
"""
import json
import os
import re
import sys

from live_claude import at, make_brief, slack
from sandbox import Sandbox

ME = "\n## Me\n\n- Name: Asha Rao\n- Time zone: Asia/Kolkata\n- Tools: Slack\n- Slack user ID: U0ASHA\n- Meeting notes: {folder}\n"
USERS = {"U0ASHA": "Asha Rao", "U0RAVI": "Ravi Iyer", "U0NINA": "Nina Shah", "U0OMAR": "Omar Ali", "U0MIRA": "Mira Sen", "U0TARA": "Tara Das"}


def link(channel, moment):
    return "https://example.slack.com/archives/{}/p{}000000".format(channel, moment)


def waiting(task_id, label, title, state, next_step, **source):
    return dict({"task_id": task_id, "label": label, "title": title, "stage": "waiting", "state": state, "next_step": next_step}, **source)


def note(meeting, clock, name):
    return {"source_name": "Meeting notes", "meeting_note": {"meeting": meeting, "date": "2026-03-10", "time": clock, "file": name}}


LEAD = {
    "profile": ME + """- Role: Engineering manager
- Work: lead a team of four engineers, plan the work, answer the team

## Top projects (most important first)

1. New image host: move all images to the new host
2. Usage report: a monthly report that works

## People I work with

- Nina: leads the platform team
- Omar: finance

## People whose work I follow

- Ravi: the new image host
- Mira: the usage report
- Tara: the upload page
""",
    "channels": {"C0MEDIA": "media", "C0PLAT": "platform"},
    "messages": {
        "C0MEDIA": [(at(13, "17:00"), "U0RAVI", "I was at the doctor this morning, so the copy job of the old images is only at 60%. It will end on Wednesday."),
                    (at(13, "18:10"), "U0RAVI", "The old thumbnail clean-up is done and live."),
                    (at(14, "11:00"), "U0RAVI", "I cannot start the cutover test. The platform team adds the extra disk only after an OK from our manager."),
                    (at(15, "16:00"), "U0TARA", "The upload limit is still open: 10 MB or 25 MB. Ravi wants 10 and I want 25, and we do not agree. "
                                                "I cannot finish the upload page without it."),
                    (at(15, "16:20"), "U0OMAR", "I will send the budget numbers on Thursday."),
                    (at(12, "15:00"), "U0RAVI", "The thumbnail clean-up has two buckets left. The copy job of the old images runs now.")],
        "C0PLAT": [(at(14, "10:30"), "U0NINA", "The extra disk for the image host is ready. I only need an OK from the manager of that team.")]},
    "file": "2026-03-10-team-sync.txt",
    "transcript": """Team sync, 2026-03-10 10:30

[00:08:02] Me: Mira, can you take the usage report? Finance needs it this month.
[00:08:15] Mira: Yes. I will send you a first draft by Friday.
[00:12:40] Me: Ravi, please run the copy job for the old images.
[00:12:49] Ravi: I will start it tomorrow.
""",
    "previous": [
        waiting("usage-report-draft", "Usage report", "First draft of the usage report", "Mira: draft due Friday", "Look for the draft on Friday.",
                **note("Team sync", "00:08:15", "2026-03-10-team-sync.txt")),
        waiting("old-image-copy", "New image host", "Copy the old images to the new host", "Ravi: copy job runs", "Ask Ravi for the end date.",
                source_url=link("C0MEDIA", at(12, "15:00")), source_name="Slack"),
        waiting("old-thumbnail-cleanup", "New image host", "Clean up the old thumbnails", "Ravi: two buckets left", "Wait for Ravi.",
                source_url=link("C0MEDIA", at(12, "15:00")), source_name="Slack")],
}

PRODUCT = {
    "profile": ME + """- Role: Product manager
- Work: write specs, plan launches

## Top projects (most important first)

1. New checkout: a checkout with fewer steps
2. Price page: a page that explains the plans

## People I work with

- Nina: leads operations
- Ravi: engineer for the checkout
- Mira: translations
- Omar: legal
- Tara: design

## Decisions and launches I own

- New checkout: launch on 19 March
- Price page: which plans to show
""",
    "channels": {"C0CHECK": "checkout", "C0PRICE": "pricing"},
    "messages": {
        "C0CHECK": [(at(12, "15:00"), "U0ASHA", "Plan for the new checkout: launch on 19 March. Open: the translations and the payment test."),
                    (at(13, "16:00"), "U0RAVI", "The payment test for the new checkout passed. Nothing is open on my side."),
                    (at(14, "10:00"), "U0NINA", "We move the launch of the new checkout from 19 March to 23 March, because the big sale ends on 22 March."),
                    (at(14, "12:00"), "U0OMAR", "Legal must check the terms text before the launch of the new checkout. I have no text yet, and I do not know who writes it."),
                    (at(15, "12:00"), "U0RAVI", "We could also leave out the gift cards at the launch. What do you all think?")],
        "C0PRICE": [(at(13, "15:00"), "U0NINA", "Decision of the leadership team: new users get a discount of 10%, not 15%.")],
        "D0TARA": [(at(15, "17:00"), "U0TARA", "Price page: do you want two plans or three? I finish the design on Tuesday with your answer.")]},
    "file": "2026-03-10-launch-sync.txt",
    "transcript": """Checkout launch sync, 2026-03-10 11:00

[00:05:10] Me: What is still open for the launch?
[00:05:20] Mira: The translations. You get them by Friday.
[00:06:02] Ravi: The payment test. I will do it on Friday.
""",
    "previous": [
        dict(waiting("checkout-launch", "New checkout", "Launch the new checkout", "19 March: 2 parts open", "Look for the translations on Friday.",
                     source_url=link("C0CHECK", at(12, "15:00")), source_name="Slack"), stage="in_progress",
             evidence=[])],
}


def about(items, words):
    return [item for item in items if re.search(words, json.dumps([item["title"], item.get("body"), item.get("state"), item.get("next_step")]), re.I)]


def one_action(brief, words, *kinds):
    found = [item for item in brief["todos"] if re.search(words, item["title"], re.I)]
    assert len(found) == 1, "one action is about {!r}, and the brief has {}".format(words, [item["title"] for item in found])
    assert not kinds or found[0]["kind"] in kinds, "{!r} has the kind {}".format(found[0]["title"], found[0]["kind"])
    return found[0]


def check_lead(brief, page):
    one_action(brief, r"disk|cutover", "reply", "pick_up")
    one_action(brief, r"upload", "reply")
    assert "Mira" in json.dumps(one_action(brief, r"report", "follow_up"))
    assert len(brief["todos"]) == 3, "nothing else is an action"
    copy = about(brief["in_progress"], r"copy")
    assert len(copy) == 1 and copy[0]["stage"] == "waiting" and "Ravi" in copy[0]["state"], "the copy job waits for Ravi: {}".format(copy)
    own = brief["todos"] + brief["in_progress"]
    assert not about(own, r"thumbnail"), "the clean-up is finished"
    assert not about(own, r"budget"), "the user does not follow Omar"
    assert not re.search(r"doctor|sick|\bill\b|health", json.dumps(brief), re.I), "the brief is about the work, not about the person"


def check_product(brief, page):
    assert "Mira" in json.dumps(one_action(brief, r"translation", "follow_up"))
    one_action(brief, r"terms|legal", "follow_up", "pick_up")
    plans = one_action(brief, r"plans?\b.*|price page", "reply")
    options = json.dumps([plans["title"], plans["body"]])
    assert re.search(r"two|2", options, re.I) and re.search(r"three|3", options, re.I), "the action names both options"
    assert not about(brief["todos"], r"payment test"), "the payment test passed"
    launch = about(brief["in_progress"], r"launch")
    assert len(launch) == 1, "the launch is one item: {}".format([item["title"] for item in launch])
    assert "23" in launch[0]["state"] and "19" not in launch[0]["state"], "the launch has its new date: {}".format(launch[0]["state"])
    assert launch[0].get("changed"), "the new date is a change"
    assert about(brief["updates"], r"discount|10 ?%"), "the discount is a decision of another person"
    text = json.dumps(brief)
    assert not re.search(r"(decided|agreed) to (leave out|drop|remove)[^.]*gift|gift cards (are|were) (left out|dropped|removed|out)|without (the )?gift cards", text, re.I), \
        "a proposal is not a decision"


def main():
    for name, case, check in (("lead", LEAD, check_lead), ("product", PRODUCT, check_product)):
        if sys.argv[1:] not in ([], [name]):
            continue
        box = Sandbox()
        try:
            folder = os.path.join(box.base, "meetings")
            os.mkdir(folder)
            with open(os.path.join(folder, case["file"]), "w", encoding="utf-8") as out:
                out.write(case["transcript"])
            box.write("config/profile.md", "# Profile\n" + case["profile"].replace("{folder}", folder))
            previous = {"greeting": "A calm Friday.", "todos": [], "in_progress": case["previous"], "updates": [], "looking_ahead": "", "sources": [],
                        "day": {"calendar_connected": False, "events": []}, "items_read": 9, "gaps": []}
            box.write("out/2026-03-13/brief.json", json.dumps(previous))
            box.write("out/2026-03-13/index.html", "previous")
            config = slack(box, "U0ASHA", USERS, case["channels"], case["messages"])
            brief, page = make_brief(box, "Read,Grep,Glob,Bash,Agent,ToolSearch", "2026-03-13 10:00", LIVE_MCP=config)
            for section in ("todos", "in_progress", "updates"):
                for item in brief[section]:
                    print("{} | {} | {} | {}".format(section, item.get("kind") or item.get("stage"), item["title"], item.get("why_now") or item.get("state")))
            check(brief, page)
            print("PASSED", name)
        finally:
            box.close()


if __name__ == "__main__":
    main()
