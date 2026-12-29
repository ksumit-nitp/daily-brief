"""A made-up Slack MCP server for the live tests.

Usage: fake_slack.py DATA_JSON

DATA_JSON has `me` (a user ID), `users` and `channels` ({ID: name}), and `messages` ({channel ID: [[epoch, user ID, text], ...]}).
The ID of a direct message starts with D. `down` is a list of channel IDs: to read them is an error, and the search does not find them.
"""
import json
import re
import sys
import time

with open(sys.argv[1], encoding="utf-8") as source:
    DATA = json.load(source)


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
    found = [{"ts": "{:.6f}".format(ts), "user": user, "user_name": DATA["users"][user], "text": text, "reply_count": 0,
              "permalink": "https://example.slack.com/archives/{}/p{}".format(channel, "{:.6f}".format(ts).replace(".", ""))}
             for ts, user, text in DATA["messages"].get(channel, [])]
    return sorted((row for row in found if thread in (None, row["ts"])), key=lambda row: -float(row["ts"]))


def search(given):
    text = given.get("filters") or ""

    def day(name):
        return [time.mktime(time.strptime(value, "%Y-%m-%d")) for value in re.findall(name + r":(\d{4}-\d\d-\d\d)", text)]

    after = max([float(given.get("after") or 0)] + [start + 86400 for start in day("after")])
    before = min([float(given.get("before") or 9e9)] + day("before"))
    found = []
    for channel in set(DATA["messages"]) - set(DATA.get("down") or []):
        for row in rows(channel):
            to_user = channel.startswith("D") and row["user"] != DATA["me"]
            if all((after <= float(row["ts"]) <= before,
                    all(user == row["user"] for user in re.findall(r"from:<@(\w+)>", text)),
                    "to:<@" not in text or to_user,
                    all(place == channel for place in re.findall(r"in:<#(\w+)", text)),
                    all(word.strip('"').lower() in row["text"].lower() for word in given.get("keywords") or []))):
                found.append(dict(row, channel=channel, channel_name=DATA["channels"].get(channel, "direct message")))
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
        return {"channels": [{"id": key, "name": value} for key, value in DATA["channels"].items()]}
    if name == "slack_search_users":
        return {"members": [{"id": key, "real_name": value} for key, value in DATA["users"].items()]}
    if name == "slack_read_user_profile":
        return {"id": given.get("user_id"), "real_name": DATA["users"].get(given.get("user_id"))}
    return {"messages": rows(given.get("channel_id"), given.get("message_ts") if name == "slack_read_thread" else None)}


def main():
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
            asked = given.get("arguments") or {}
            if asked.get("channel_id") in (DATA.get("down") or []):
                result = {"isError": True, "content": [{"type": "text", "text": "503 service_unavailable: this channel cannot be read now."}]}
            else:
                result = {"content": [{"type": "text", "text": json.dumps(call(given["name"], asked))}]}
        else:
            result = {}
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)


if __name__ == "__main__":
    main()
