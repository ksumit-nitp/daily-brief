"""Keep the time from which each source must still be read, until a brief confirms that it read all of it.

Usage: unread.py PREVIOUS_SCAN_JSON PROFILE OLDEST SINCE          print the run context lines for the next brief
       unread.py PREVIOUS_SCAN_JSON PROFILE OLDEST SINCE STAGE    add `unread`, `missing` and `lost` to scan.json in STAGE
"""
import json
import re
import sys
import time
from pathlib import Path

import profiles

NAME = re.compile(r"\s*([^:]{2,100}?)\s*:")


def name_of(gap):
    """The source at the start of a line such as "Gmail: the search failed", or None."""
    found = NAME.match(str(gap))
    return found.group(1) if found else None


def tools_of(profile):
    return [tool.strip().lower() for tool in profiles.profile_field(profile, "Tools").split(",") if tool.strip()]


def is_part(name, source):
    """A place starts with the name of its tool: "Slack checkout-prs channel" is a part of "Slack"."""
    return (name.lower() + " ").startswith(source.lower() + " ")


def carried(scan, profile):
    """What the last brief left unread, {source: epoch second}, without the sources that the user took out of the profile since then."""
    tools, notes = tools_of(profile), profiles.profile_field(profile, "Meeting notes")
    named = "{} {}".format(profiles.profile_field(profile, "Tools"), notes).lower()
    gone = {tool for tool in scan.get("tools") or [] if tool not in named} if tools else set()
    if scan.get("notes") and not notes:
        gone.add("meeting notes")

    def is_read(name):
        return any(tool in name or name in tool for tool in tools) or not any(is_part(name, tool) or name in tool for tool in gone)

    return {name: start for name, start in (scan.get("unread") or {}).items() if is_read(name.lower())}


def still_unread(brief, since, starts, tools):
    known = {name.lower(): name for name in starts}
    failed = [known.get(name.lower(), name) for name in map(name_of, brief.get("gaps") or []) if name]
    read = {known.get(str(name).strip().lower()) for name in brief.get("caught_up") or []} - set(failed)

    def first_missed(name):
        """A place was last read together with its tool. A name without a tool can be a place in each source."""
        has_tool = any(is_part(name, tool) for tool in profiles.TOOLS + tools + ["meeting notes"])
        return min([since] + [start for source, start in starts.items() if is_part(name, source) or not has_tool])

    result = {name: first_missed(name) for name in failed}
    result.update({name: min(start, since) for name, start in starts.items() if name not in read})
    return result


def day_of(epoch):
    return time.strftime("%Y-%m-%d", time.localtime(epoch))


def missing(brief, previous, starts, sources, day):
    """{source: the day and the words of each brief that could not read a part of it}. A source that is not here is unread as a whole."""
    before, said = previous.get("missing") or {}, {}
    for gap in brief.get("gaps") or []:
        if name_of(gap):
            said.setdefault(name_of(gap).lower(), []).append("{}: {}".format(day, " ".join(str(gap).split(":", 1)[1].split())))
    return {name: list(dict.fromkeys(before.get(name, []) + said[name.lower()]))
            for name in sources if name.lower() in said and (name in before or name not in starts)}


def main():
    scan_file, profile_file, oldest, since = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    profile = Path(profile_file).read_text(encoding="utf-8")
    previous = json.loads(Path(scan_file).read_text(encoding="utf-8")) if Path(scan_file).is_file() else {}
    starts = carried(previous, profile)
    read_from = {name: min(max(start, oldest), since) for name, start in starts.items()}
    if len(sys.argv) == 5:
        for name, start in read_from.items():
            words = [words for words in (previous.get("missing") or {}).get(name, []) if words >= day_of(oldest)]
            print("- Not read yet: {}, from {}{}".format(name, time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(start)),
                                                       ". Missing: " + json.dumps(words, ensure_ascii=False) if words else ""))
        return
    stage = Path(sys.argv[5])
    brief = json.loads((stage / "brief.json").read_text(encoding="utf-8"))
    scan = json.loads((stage / "scan.json").read_text(encoding="utf-8"))
    scan["tools"] = tools_of(profile)
    scan["notes"] = bool(profiles.profile_field(profile, "Meeting notes"))
    scan["unread"] = still_unread(brief, since, starts, scan["tools"])
    scan["missing"] = missing(brief, previous, starts, scan["unread"], day_of(scan["until"]))
    scan["lost"] = {name: [start, read_from[name]] for name, start in starts.items()
                    if start < read_from[name] and name not in scan["unread"]}
    scan["dropped"] = {name: start for name, start in (previous.get("unread") or {}).items() if name not in starts}
    (stage / "scan.json").write_text(json.dumps(scan), encoding="utf-8")


if __name__ == "__main__":
    main()
