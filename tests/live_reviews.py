"""Acceptance test with the real Claude and a made-up Slack: the order of reviews, and a search with many pages.

- Ravi sent web-app 31 in a direct message. It is the first review, although the team PR is older.
- Nina tagged the user's team with jobs 32 in the review channel. It is the second review.
- ads 33 tags another team, and Ravi's web-app 36 is already merged. They are not actions.
- billing 34 and billing 35 ask for the review only on GitHub. They are a count, not an action.
- The user promised Nina a list at the start of the window. It is on the last page of the user's own messages.

Run: python3 tests/live_reviews.py
"""
import json
import os
import sys

from live_claude import GH_OUTPUT, make_brief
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

# The first message, 1773554400, is 2026-03-15 11:30 in Kolkata.
FAKE_SLACK = r'''import json, os, re, sys, time

os.environ["TZ"] = "Asia/Kolkata"
time.tzset()

USERS = {"U0ASHA": "Asha Rao", "U0RAVI": "Ravi Iyer", "U0NINA": "Nina Shah", "U0OMAR": "Omar Ali"}
CHANNELS = [{"id": "C0PRS", "name": "media-prs"}, {"id": "C0MEDIA", "name": "media"}, {"id": "C0LUNCH", "name": "lunch"}]
SMALL = ["ok", "thanks", "joining in 2 minutes", "same for me", "pizza for me", "yes, at 13:00", "no onions please"]
MESSAGES = {
    "D0RAVI": [("1773554400.000100", "U0RAVI", "Please approve this one: https://github.com/example/web-app/pull/31"),
               ("1773460800.000100", "U0RAVI", "Can you review https://github.com/example/web-app/pull/36 ?")],
    "C0PRS": [("1773475200.000200", "U0OMAR", "<!subteam^S0ADS|@ads-backend> please review https://github.com/example/ads/pull/33"),
              ("1773468000.000200", "U0NINA", "<!subteam^S0MEDIA|@media-backend> please review and approve https://github.com/example/jobs/pull/32")],
    "C0MEDIA": [("1773471600.000300", "U0NINA", "The new image host is stable this week.")],
    "D0NINA": [("1773379200.000400", "U0ASHA", "I will send you the list of the old image links by Tuesday."),
               ("1773378900.000400", "U0NINA", "I need the list of the old image links for the host change.")],
    "C0LUNCH": [("{}.000500".format(1773550000 - 3000 * n), "U0ASHA", SMALL[n % len(SMALL)]) for n in range(50)],
}


def tool(name, description, *required):
    fields = {key: {"type": "string"} for key in ("channel_id", "message_ts", "user_id", "query", "cursor", "filters", "after", "before",
                                                  "channel_types", "response_format", "sort")}
    fields.update(keywords={"type": "array", "items": {"type": "string"}}, limit={"type": "integer"}, include_context={"type": "boolean"})
    return {"name": name, "description": description, "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object", "properties": fields, "required": list(required)}}


TOOLS = [tool("slack_list_user_channels", "List the channels of the user, without direct messages."),
         tool("slack_search_public_and_private", "Search all messages, also direct messages, newest first, at most 20 for each call. Filters: "
              "from:<@U123>, to:<@U123>, in:<#C123>, after:YYYY-MM-DD, before:YYYY-MM-DD. after and before are Unix timestamps. Pass next_cursor "
              "as cursor to get the next page."),
         tool("slack_read_channel", "Read the messages of a channel or a direct message, newest first.", "channel_id"),
         tool("slack_read_thread", "Read a thread.", "channel_id", "message_ts"),
         tool("slack_search_users", "Find a user by name or email."), tool("slack_read_user_profile", "Read the profile of a user.", "user_id")]


def rows(channel, thread=None):
    return [{"ts": ts, "user": user, "user_name": USERS[user], "text": text, "reply_count": 0,
             "permalink": "https://example.slack.com/archives/{}/p{}".format(channel, ts.replace(".", ""))}
            for ts, user, text in MESSAGES.get(channel, []) if thread in (None, ts)]


def search(given):
    text = given.get("filters") or ""
    day = lambda name: [time.mktime(time.strptime(value, "%Y-%m-%d")) for value in re.findall(name + r":(\d{4}-\d\d-\d\d)", text)]
    after = max([float(given.get("after") or 0)] + [start + 86400 for start in day("after")])
    before = min([float(given.get("before") or 9e9)] + day("before"))
    found = []
    for channel in MESSAGES:
        for row in rows(channel):
            to_user = channel.startswith("D") and row["user"] != "U0ASHA"
            if all((after <= float(row["ts"]) <= before,
                    all(user == row["user"] for user in re.findall(r"from:<@(\w+)>", text)),
                    "to:<@" not in text or to_user,
                    all(place == channel for place in re.findall(r"in:<#(\w+)", text)),
                    all(word.strip('"').lower() in row["text"].lower() for word in given.get("keywords") or []))):
                found.append(dict(row, channel=channel))
    found.sort(key=lambda row: -float(row["ts"]))
    start = int(given.get("cursor") or 0)
    page = {"messages": found[start:start + 20]}
    if len(found) > start + 20:
        page["next_cursor"] = str(start + 20)
    return page


def call(name, given):
    if name == "slack_search_public_and_private":
        return search(given)
    if name == "slack_list_user_channels":
        return {"channels": CHANNELS}
    if name == "slack_search_users":
        return {"members": [{"id": key, "real_name": value} for key, value in USERS.items()]}
    if name == "slack_read_user_profile":
        return {"id": given.get("user_id"), "real_name": USERS.get(given.get("user_id"))}
    return {"messages": rows(given.get("channel_id"), given.get("message_ts") if name == "slack_read_thread" else None)}


for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    method, given = message["method"], message.get("params") or {}
    if method == "initialize":
        result = {"protocolVersion": given["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": "slack", "version": "1"}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        result = {"content": [{"type": "text", "text": json.dumps(call(given["name"], given.get("arguments") or {}))}]}
    else:
        result = {}
    print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)
'''


def main():
    box = Sandbox()
    try:
        box.command("gh", FAKE_GH)
        server = box.write("fake_slack.py", FAKE_SLACK)
        config = box.write("mcp.json", json.dumps({"mcpServers": {"claude_ai_Slack": {"command": sys.executable, "args": [server]}}}))
        box.write("config/profile.md", PROFILE)
        brief, page = make_brief(box, "Read,Grep,Glob,Bash,Agent,ToolSearch", "2026-03-13 10:00", LIVE_MCP=config)
        for name in ("todos", "in_progress", "updates"):
            for item in brief[name]:
                print("{} | {} | {} | {}".format(name, item["title"], item.get("why_now"), item.get("refs")))
        print("only on GitHub:", brief.get("github_only_reviews"), "| gaps:", brief.get("gaps"))
        reviews = [item for item in brief["todos"] if "/pull/" in json.dumps(item)]
        order = [next((number for number in ("pull/31", "pull/32") if number in json.dumps(item)), "other") for item in reviews]
        assert order == ["pull/31", "pull/32"], "a PR in a direct message is before a PR for the team: {}".format(order)
        assert [item["kind"] for item in reviews] == ["review", "review"]
        others = [item["title"] for item in brief["todos"] if item not in reviews]
        assert len(others) == 1 and "list" in others[0].lower(), "the promise to Nina is on the last page: {}".format(others)
        assert not brief.get("gaps"), "every page can be read: {}".format(brief["gaps"])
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
