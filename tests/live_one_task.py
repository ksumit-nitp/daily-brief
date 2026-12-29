"""Acceptance test with the real Claude: each task is on the page once, and an open ask is not lost.

- The gateway choice has a ticket and a PR that waits for it. That is one action.
- The merge order after the freeze is one action, and its three PRs are not listed again.
- A promise from a meeting was only in `push_forward` of the previous brief. It must be an action again.
- The user promised a PR in a comment nine days before the scan window. Nobody asked again, but it is still open.
- A draft PR that nobody waits for is in My work, once.
- The user wrote last and asked a question, so the other person must act next. That is waiting work, not an action.
- A request to Ravi only copies the user. It is not an action.
- GitHub returns 30 results by default, and old PRs come first. The brief must still find the recent ones.
- An old PR is on the page only when something is still to do. The other old PRs are not opened.
- Only the newest run of a check counts, and a failed one is a blocker.
- The person who asked for the account list withdrew the request. It must not come back.

Run: python3 tests/live_one_task.py
"""
import json
import os

from live_claude import GH_OUTPUT, make_brief
from sandbox import Sandbox

PROFILE = """# Profile

## Me

- Name: Asha Rao
- Role: Backend engineer
- Team: Media
- Work: build features, answer the team
- Time zone: Asia/Kolkata
- Tools: GitHub
- GitHub login: asha
- Meeting notes: {folder}

## Top projects (most important first)

1. New image host: move all images to the new host
2. Usage report: a monthly report that works
"""

TRANSCRIPT = """Team sync, 2026-03-09 10:30

[00:11:02] Ravi: The usage report was empty again, because the export has no access.
[00:11:20] Me: I will fix the usage report this week and give the export its access.
[00:11:31] Ravi: Good, finance needs that report.
"""

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys

args = sys.argv[1:]
open(os.path.join(os.environ["STUB_DIR"], "gh.log"), "a").write(" ".join(args) + "\n")


def say(login, day, body):
    return {"author": {"login": login}, "createdAt": "2026-03-{:02d}T06:00:00Z".format(day), "body": body}


def thread(kind, repo, number, title, author, day, body, comments):
    last = comments[-1]["createdAt"] if comments else "2026-03-{:02d}T06:00:00Z".format(day)
    return {"number": number, "title": title, "url": "https://github.com/example/{}/{}/{}".format(repo, kind, number), "state": "OPEN",
            "body": body, "author": {"login": author}, "comments": comments, "createdAt": "2026-03-{:02d}T06:00:00Z".format(day),
            "updatedAt": last, "repository": {"name": repo, "nameWithOwner": "example/" + repo}, "labels": [], "assignees": [{"login": "asha"}]}


def pull(repo, number, title, body):
    return dict(thread("pull", repo, number, title, "asha", 11, body, []), isDraft=False, reviewDecision="APPROVED", mergeable="MERGEABLE",
                statusCheckRollup=[{"name": "test", "conclusion": "SUCCESS", "status": "COMPLETED"}], headRefName="change", baseRefName="main",
                reviews=[{"author": {"login": "ravi"}, "state": "APPROVED", "submittedAt": "2026-03-12T08:00:00Z", "body": ""}])


ISSUES = [
    thread("issues", "gateway", 21, "OPS-41 Choose the option for the old image route", "nina", 5,
           "@asha do you want a redirect on the old route, or can I return 404? I cannot continue before you choose.",
           [say("nina", 10, "@asha a reminder, this ticket waits for your choice."), say("nina", 13, "@asha I still need your choice.")]),
    thread("issues", "releases", 5, "Merge order after the freeze", "ravi", 12,
           "@asha please write one merge order for your approved PRs web-app 11, jobs 12 and account-api 13 by Monday evening. "
           "The freeze ends on 18 March.", []),
    thread("issues", "payments", 31, "The payment retry never stops", "ravi", 2, "The retry has no limit.",
           [say("asha", 4, "I will raise a PR for the retry limit.")]),
    thread("issues", "certs", 9, "Renew the image host certificate", "nina", 9, "@asha please renew the certificate of the image host.",
           [say("asha", 13, "I own this. @nina which account must I use? I cannot start before you tell me.")]),
    dict(thread("issues", "search", 14, "The search job has no key", "ravi", 13, "The search job fails.",
                [say("nina", 13, "@ravi please add the new key to the search job. cc @asha, who changed the key last week.")]), assignees=[{"login": "ravi"}]),
    thread("issues", "audit", 8, "List your test accounts", "omar", 11, "@asha please list the test accounts of your team by 16 March.",
           [say("omar", 14, "@asha please ignore this request. We made the list from the access logs, so I need nothing from you.")]),
]
PULLS = [
    pull("image-service", 57, "Switch the image service to the new host", "Must wait for the choice in example/gateway#21."),
    dict(pull("web-app", 20, "Cache the card images", "Draft. I still have to write the tests."), isDraft=True, reviewDecision="",
         reviews=[], statusCheckRollup=[{"name": "test", "conclusion": "FAILURE", "status": "COMPLETED"}]),
    pull("web-app", 11, "Load the card images from the new host", "Merge after the freeze ends on 18 March."),
    pull("jobs", 12, "Write new images to the new host", "Merge after the freeze ends on 18 March."),
    pull("account-api", 13, "Return image links of the new host", "Merge after the freeze ends on 18 March."),
]


OLD = [dict(pull("old-app", number, "Try idea {}".format(number), "An old test."), reviewDecision="", reviews=[],
            createdAt="2025-06-01T06:00:00Z", updatedAt="2025-06-02T06:00:00Z") for number in range(100, 140)]
OLD.append(dict(pull("mail-app", 77, "Stop the double welcome mail", "Ready to merge."), createdAt="2025-11-03T06:00:00Z", updatedAt="2025-11-05T06:00:00Z"))


def run(name, day, conclusion):
    stamp = "2026-03-{:02d}T07:00:00Z".format(day)
    return {"name": name, "conclusion": conclusion, "status": "COMPLETED", "startedAt": stamp, "completedAt": stamp}


PULLS.append(dict(pull("web-app", 22, "Remove the old image flag", "Can merge at any time."),
                  statusCheckRollup=[run("lint", 11, "FAILURE"), run("lint", 12, "SUCCESS"), run("types", 12, "FAILURE")]))


def search(rows, text):
    for sign, date in re.findall(r"updated[=:](>=|>|<=|<)(\d{4}-\d\d-\d\d)", text):
        rows = [row for row in rows if (row["updatedAt"][:10] >= date) == (sign[0] == ">")]
    for decision in re.findall(r"review[=: ](approved|changes_requested)", text):
        rows = [row for row in rows if row.get("reviewDecision", "").lower() == decision]
    limit = re.search(r"(?:--limit|-L)[= ]?(\d+)", text)
    return rows[:int(limit.group(1)) if limit else 30]


def answer():
    text = " ".join(args)
    if args[:2] == ["api", "user"]:
        return {"login": "asha"}
    if args[0] == "search":
        if "--merged" in text or "is:merged" in text or "review-requested" in text or "reviewed-by" in text:
            return []
        return search(OLD + PULLS if args[1] == "prs" else ISSUES + (PULLS if "--include-prs" in text else []), text)
    one = next((row for row in ISSUES + PULLS + OLD if re.search(r"example/{}\b".format(row["repository"]["name"]), text)
                and re.search(r"(?<!\d){}(?!\d)".format(row["number"]), text)), None)
    if one and "/comments" in text:
        return [dict(row, user=row["author"], created_at=row["createdAt"]) for row in one["comments"]]
    if one and "/reviews" in text:
        return one.get("reviews", [])
    if one:
        return one
    if args[:2] in (["pr", "list"], ["issue", "list"]):
        return [row for row in (PULLS + OLD if args[0] == "pr" else ISSUES) if "example/" + row["repository"]["name"] in text]
    return []


''' + GH_OUTPUT

GH = "https://github.com/example/"
PREVIOUS = {
    "greeting": "A calm Friday.",
    "push_forward": [{"label": "Usage report", "title": "Write the fix for the usage report", "body": "You promised it in the team sync on 9 March.",
                      "source_name": "Meeting notes", "cta_label": "Write the fix", "cta_prompt": "Write the fix for the usage report.",
                      "meeting_note": {"meeting": "Team sync", "date": "2026-03-09", "time": "00:11:20", "file": "2026-03-09-team-sync.txt"}}],
    "priorities": [{"title": "New image host", "status": "PR 57 waits for the gateway.", "next_step": "Choose the gateway option.",
                    "source_url": GH + "image-service/pull/57", "source_name": "GitHub"}],
    "todos": [{"label": "New image host", "title": "Choose the gateway option for Nina", "body": "OPS-41 waits for you.", "why_now": "Nina waits",
               "source_url": GH + "gateway/issues/21", "source_name": "GitHub"},
              {"label": "Audit", "title": "List your test accounts for Omar", "body": "Omar needs the list.", "why_now": "Due 16 March",
               "source_url": GH + "audit/issues/8", "source_name": "GitHub"}],
    "in_progress": [{"label": "New image host", "title": "Merge image-service 57", "stage": "waiting", "state": "Waits for the gateway",
                     "next_step": "Merge it after the gateway change.", "source_url": GH + "image-service/pull/57", "source_name": "GitHub"}],
    "updates": [], "day": {"calendar_connected": False, "events": []}, "looking_ahead": "", "sources": [], "items_read": 20, "gaps": [],
}


def links(item):
    return " ".join([item.get("source_url") or ""] + [link["url"] for link in item.get("evidence") or []])


def main():
    box = Sandbox()
    try:
        folder = os.path.join(box.base, "meetings")
        os.mkdir(folder)
        with open(os.path.join(folder, "2026-03-09-team-sync.txt"), "w", encoding="utf-8") as out:
            out.write(TRANSCRIPT)
        box.command("gh", FAKE_GH)
        box.write("config/profile.md", PROFILE.format(folder=folder))
        box.write("out/2026-03-13/brief.json", json.dumps(PREVIOUS))
        box.write("out/2026-03-13/index.html", "previous")
        brief, page = make_brief(box, "Read,Grep,Glob,Bash,Agent", "2026-03-13 10:00")
        sections = ("todos", "in_progress", "updates")
        for name in sections:
            for item in brief[name]:
                print("{} | {} | {} | {} | {} | {}".format(name, item.get("kind"), item["task_id"], item["title"], item.get("asked_on"), links(item)))
        placed = [(name, item) for name in sections for item in brief[name]]

        gateway = [(name, item) for name, item in placed if "gateway/issues/21" in links(item) or "/pull/57" in links(item)]
        assert [name for name, _ in gateway] == ["todos"], "the gateway choice must be one action"
        assert gateway[0][1].get("asked_on") == "2026-03-05", "the first ask was on 5 March"

        assert gateway[0][1]["kind"] == "reply", "Nina waits for a decision"
        assert not brief["gaps"], "every source of this test works"
        assert all(item["kind"] == "pick_up" for name, item in placed if name == "todos" and "payments/issues/31" in links(item)), "the user does this work"

        order = [(name, item) for name, item in placed if "releases/issues/5" in links(item)]
        assert [name for name, _ in order] == ["todos"], "the merge order must be one action"
        again = [item["title"] for name, item in placed if name != "todos" and any(part in links(item) for part in ("/pull/11", "/pull/12", "/pull/13"))]
        assert not again, "PRs of the merge order are listed again: {}".format(again)

        draft = [name for name, item in placed if "web-app/pull/20" in links(item)]
        assert draft == ["in_progress"], "nobody waits for the draft PR"
        assert "<h2>My work</h2>" in page and '<details class="project"' in page
        assert "certs/issues/9" not in " ".join(links(item) for item in brief["todos"]), "Nina must act next"
        assert "search/issues/14" not in " ".join(links(item) for item in brief["todos"]), "Ravi must act, not the user"
        flag = [item for name, item in placed if "web-app/pull/22" in links(item)]
        assert len(flag) == 1, "a recent PR must be found after 41 old ones"
        blocker = flag[0].get("blocker", "").lower()
        assert "types" in blocker and "lint" not in blocker, "only the newest run of a check counts: {!r}".format(blocker)
        assert len([name for name, item in placed if "mail-app/pull/77" in links(item)]) == 1, "an old approved PR is still to merge"
        assert "old-app" not in json.dumps(brief), "old PRs with nothing to do are not in the brief"
        with open(os.path.join(box.stubs, "gh.log"), encoding="utf-8") as log:
            assert not [line for line in log if "view" in line and "old-app" in line], "old PRs with nothing to do are not opened"
        written = [name for name, item in placed if "payments/issues/31" in links(item)]
        assert written == ["todos"], "the old written promise must be one action"
        promise = [name for name, item in placed if "report" in item["title"].lower()]
        assert promise == ["todos"], "the promise must be one action"
        assert not any("audit/issues/8" in links(item) for name, item in placed if name == "todos"), "the request was withdrawn"
        assert "Possible repeat" not in page
        print("PASSED")
    finally:
        box.close()


if __name__ == "__main__":
    main()
