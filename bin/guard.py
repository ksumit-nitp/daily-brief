#!/usr/bin/env python3
"""PreToolUse hook: refuse every tool call that is not on the read-only list.

Usage: guard.py [LOG]    (LOG gets one line for each refusal)

Claude Code sends the call as JSON on stdin. No output lets the call go on to the normal permission check.
"""
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config"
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
URL = re.compile(r"https://([\w.-]+)(?=/|\Z)", re.ASCII)
REST_PATH = re.compile(r"/?(?:repos|search|user|orgs|notifications)(?:/[A-Za-z0-9_.-]+)*(?:\?[^#\s]*)?\Z")


# Text that the shell and shlex read as the same words: no operator, expansion, escape or comment.
WORD = r"(?:[\w@%+=:,./-]|'[^']*'|\"[^\"$`\\!]*\")+"
COMMAND = re.compile(r"{0}(?: +{0})*".format(WORD), re.ASCII)


class Refused(Exception):
    pass


def command_words(command):
    """Accept only a single command whose shell text exactly represents its arguments."""
    line = command.strip()
    if not COMMAND.fullmatch(line):
        raise Refused("use one command with no shell operators, and put each argument that needs it in single quotes")
    return shlex.split(line)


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
    if not endpoint or not REST_PATH.fullmatch(endpoint):
        raise Refused("gh api takes a GitHub REST path from repos, search, user, orgs or notifications")
    if any(part in {".", ".."} for part in endpoint.split("?", 1)[0].split("/")):
        raise Refused("gh api takes a direct GitHub REST path")
    if fields and not explicit_get:
        raise Refused("gh api fields need an explicit GET")
    if any(value.startswith("@") for _, value in fields):
        raise Refused("gh api cannot read a field from a file")


def known_servers():
    """github.com, and each server where gh is signed in."""
    folder = os.environ.get("GH_CONFIG_DIR") or os.path.join(os.environ.get("XDG_CONFIG_HOME") or "~/.config", "gh")
    try:
        hosts = Path(folder, "hosts.yml").expanduser().read_text(encoding="utf-8", errors="replace")
    except OSError:
        hosts = ""
    names = re.findall(r"^([\w.-]+):", hosts, re.M) + ["github.com", os.environ.get("GH_HOST") or "github.com"]
    return {name.lower() for name in names}


def check_servers(group, args):
    """gh contacts the server that a URL, or a repository in the form SERVER/OWNER/REPO, names."""
    named = []
    for before, arg in zip([""] + args, args):
        urls = URL.findall(arg)
        named += urls if len(urls) == arg.count("://") else [arg]
        joined = re.match(r"(?:-\w*?R=?|--repo=)(.+)", arg, re.S)
        is_repo = group == "repo" or re.fullmatch(r"-\w*R|--repo", before)
        repo = joined.group(1) if joined else arg if is_repo else ""
        if not repo.startswith("https://") and ("@" in repo or repo.count("/") > 1):
            named.append(repo.split("/")[0])
    if {name.lower() for name in named} - known_servers():
        raise Refused("gh may contact only github.com and the servers where it is signed in")


def check_command(words):
    name, args = words[0], words[1:]
    if name == "gh":
        group = args[0] if args else ""
        if group == "api":
            check_api(args[1:])
        elif len(args) < 2 or args[1] not in GH_READS.get(group, ()):
            raise Refused("gh {} is not a read command".format(" ".join(args[:2])))
        elif any(arg.startswith("--web") or
                 (arg.startswith("-") and not arg.startswith("--") and "w" in arg.split("=", 1)[0])
                 for arg in args):
            raise Refused("do not open a browser")
        elif group != "search":
            check_servers(group, args[2:])
    elif name == "date":
        if args[:1] == ["-u"]:
            args = args[1:]
        if args[:1] == ["-r"] and len(args) > 1 and re.fullmatch(r"-?\d+", args[1]):
            args = args[2:]
        if args and not (len(args) == 1 and args[0].startswith("+")):
            raise Refused("date may only display a time")
    else:
        raise Refused("{} is not allowed; use only a read-only gh query or date".format(name))


def allowed_tools():
    names = set()
    for path in (CONFIG / "allow-tools.txt", CONFIG / "allow-tools.local.txt"):
        if path.exists():
            lines = path.read_text(encoding="utf-8").splitlines()
            declared = {line.split("#")[0].strip() for line in lines}
            if path.name == "allow-tools.local.txt":
                declared = {name for name in declared if name.startswith("mcp__")}
            names.update(declared)
    return names - {"", "Bash", "PowerShell", "Monitor"}


def check(call):
    tool, given = call["tool_name"], call.get("tool_input") or {}
    if tool == "Bash":
        if given.get("dangerouslyDisableSandbox"):
            raise Refused("the shell command must stay sandboxed")
        check_command(command_words(given["command"]))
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
