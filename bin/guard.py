#!/usr/bin/env python3
"""PreToolUse hook: refuse every tool call that is not on the read-only list.

Usage: guard.py [LOG]    (LOG gets one line for each refusal)

Claude Code sends the call as JSON on stdin. No output lets the call go on to the normal permission check.
"""
import json
import re
import sys
import time
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config"
FILTERS = {"echo", "printf", "jq", "head", "tail", "wc", "grep", "cut", "tr", "sort", "date", "true"}
GH_READS = {
    "search": {"prs", "issues", "commits", "repos", "code"},
    "pr": {"view", "list", "checks", "diff", "status"},
    "issue": {"view", "list", "status"},
    "repo": {"view", "list"},
    "release": {"view", "list"},
    "run": {"view", "list"},
    "workflow": {"view", "list"},
}
API_SWITCHES = {"--paginate", "--slurp", "--include", "-i", "--silent"}
API_VALUES = {"--jq", "-q", "--template", "-t", "--cache"}
HARMLESS_REDIRECT = re.compile(r"2>\s*(?:/dev/null|&1)(?=[\s;|&]|$)")


class Refused(Exception):
    pass


def split_command(command):
    """Return the simple commands in a shell line as word lists. Refuse all shell syntax that can hide a command."""
    commands, words, word = [], [], None
    text = command.replace("\\\n", " ")
    i = 0
    while i < len(text):
        char = text[i]
        if char == "'":
            end = text.find("'", i + 1)
            if end < 0:
                raise Refused("a quote is not closed")
            word = (word or "") + text[i + 1:end]
            i = end + 1
        elif char == '"':
            word = word or ""
            i += 1
            while i < len(text) and text[i] != '"':
                if text[i] in "$`":
                    raise Refused("no variables or command substitution; put the text in single quotes")
                if text[i] == "\\" and text[i + 1:i + 2] in ('"', "\\"):
                    i += 1
                word += text[i]
                i += 1
            if i >= len(text):
                raise Refused("a quote is not closed")
            i += 1
        elif char in " \t;|&\n" or (word is None and HARMLESS_REDIRECT.match(text, i)):
            if word is not None:
                words.append(word)
                word = None
            redirect = HARMLESS_REDIRECT.match(text, i)
            if redirect:
                i = redirect.end()
                continue
            if char not in " \t":
                if char == "&" and text[i:i + 2] != "&&":
                    raise Refused("no background commands")
                if text[i:i + 2] in ("&&", "||"):
                    i += 1
                commands.append(words)
                words = []
            i += 1
        elif char in "$`(){}<>#*[\\":
            raise Refused("no loops, variables, substitution, redirects or comments; "
                          "put jq filters in single quotes, and write several commands with ; between them")
        else:
            word = (word or "") + char
            i += 1
    if word is not None:
        words.append(word)
    commands.append(words)
    return [words for words in commands if words]


def check_graphql(fields):
    queries = [value for name, value in fields if name == "query"]
    if len(queries) != 1 or re.search(r"\b(?:mutation|subscription)\b", queries[0]):
        raise Refused("gh api graphql is only for one query")
    if any(value.startswith("@") for _, value in fields):
        raise Refused("gh api cannot read a field from a file")


def check_api(args):
    endpoint, fields, explicit_get = None, [], False
    rest = iter(args)
    for arg in rest:
        name, has_value, value = arg.partition("=") if arg.startswith("--") else (arg, "", "")
        if arg.startswith("-X") and len(arg) > 2:
            name, has_value, value = "-X", "=", arg[2:].lstrip("=")
        if name in API_SWITCHES and not has_value:
            continue
        if name in API_VALUES | {"-X", "--method", "-H", "--header", "-f", "--raw-field", "-F", "--field"}:
            value = value if has_value else next(rest, "")
            if name in ("-X", "--method"):
                if value.upper() != "GET":
                    raise Refused("gh api is only for GET")
                explicit_get = True
            elif name in ("-H", "--header") and not value.lower().startswith("accept:"):
                raise Refused("gh api takes only an Accept header")
            elif name in ("-f", "--raw-field", "-F", "--field"):
                key, _, field = value.partition("=")
                fields.append((key, field))
        elif arg.startswith("-"):
            raise Refused("gh api option {} is not allowed".format(arg))
        elif endpoint is None:
            endpoint = arg
        else:
            raise Refused("gh api takes one endpoint")
    if not endpoint or "://" in endpoint:
        raise Refused("gh api needs a path, not a full address")
    if endpoint.strip("/").split("?")[0] == "graphql":
        check_graphql(fields)
    elif fields and not explicit_get:
        raise Refused("gh api fields send a POST; put them in the address, or add --method GET")
    elif any(value.startswith("@") for _, value in fields):
        raise Refused("gh api cannot read a field from a file")


def check_command(words):
    name, args = words[0], words[1:]
    if name == "gh":
        group = args[0] if args else ""
        if group == "api":
            check_api(args[1:])
        elif len(args) < 2 or args[1] not in GH_READS.get(group, ()):
            raise Refused("gh {} is not a read command".format(" ".join(args[:2])))
        elif any(arg == "-w" or arg.startswith("--web") for arg in args):
            raise Refused("do not open a browser")
    elif name not in FILTERS:
        raise Refused("{} is not allowed; use only gh, date, {}".format(name, ", ".join(sorted(FILTERS - {"date", "true"}))))
    elif name == "sort" and not all(re.fullmatch(r"-[bdfgnru]+|-k[\d.,]+[nr]*", arg) for arg in args):
        raise Refused("sort takes only -b -d -f -g -n -r -u and -kN")


def allowed_tools():
    names = set()
    for path in (CONFIG / "allow-tools.txt", CONFIG / "allow-tools.local.txt"):
        if path.exists():
            lines = path.read_text(encoding="utf-8").splitlines()
            names.update(line.split("#")[0].strip() for line in lines)
    return names - {"", "Bash"}


def check(call):
    tool, given = call["tool_name"], call.get("tool_input") or {}
    if tool == "Bash":
        for words in split_command(given["command"]):
            check_command(words)
    elif tool not in allowed_tools():
        raise Refused("{} is not on the read-only list".format(tool))
    elif tool == "Agent" and given.get("isolation"):
        raise Refused("agents must run in this session")


def main():
    try:
        call = json.load(sys.stdin)
        check(call)
    except Refused as refusal:
        if len(sys.argv) > 1:
            with open(sys.argv[1], "a", encoding="utf-8") as log:
                log.write("{} Guard refused {}: {}\n".format(time.strftime("%H:%M:%S"), call["tool_name"], refusal))
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "The daily brief is read-only: {}.".format(refusal),
        }}))
    except Exception as error:
        print("The read-only guard failed: {!r}".format(error), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
