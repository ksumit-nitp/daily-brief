"""Keep the time from which each source must still be read, until a brief confirms that it read all of it.

Usage: unread.py PREVIOUS_SCAN_JSON PROFILE OLDEST SINCE          print the run context lines for the next brief
       unread.py PREVIOUS_SCAN_JSON PROFILE OLDEST SINCE STAGE    add `unread` and `lost` to scan.json in STAGE
"""
import json
import re
import sys
import time
from pathlib import Path

NAME = re.compile(r"\s*([^:]{2,40}?)\s*:")


def name_of(gap):
    """The source at the start of a line such as "Gmail: the search failed", or None."""
    found = NAME.match(str(gap))
    return found.group(1) if found else None


def carried(scan_file, profile_file):
    """What the last brief left unread, {source: epoch second}, without the sources that the profile no longer names."""
    if not Path(scan_file).is_file():
        return {}
    starts = json.loads(Path(scan_file).read_text(encoding="utf-8")).get("unread") or {}
    profile = Path(profile_file).read_text(encoding="utf-8")
    line = re.search(r"^- Tools:[ \t]*(\S.*)$", profile, re.M)
    tools = [tool.strip() for tool in line.group(1).lower().split(",") if tool.strip()] if line else []
    has_notes = re.search(r"^- Meeting notes:[ \t]*\S", profile, re.M)

    def is_read(name):
        if name.startswith("meeting"):
            return bool(has_notes)
        return not tools or any(tool in name or name in tool for tool in tools)

    return {name: start for name, start in starts.items() if is_read(name.lower())}


def still_unread(brief, since, starts):
    known = {name.lower(): name for name in starts}
    failed = [known.get(name.lower(), name) for name in map(name_of, brief.get("gaps") or []) if name]
    read = {known.get(str(name).strip().lower()) for name in brief.get("caught_up") or []} - set(failed)
    result = dict.fromkeys(failed, since)
    result.update({name: min(start, since) for name, start in starts.items() if name not in read})
    return result


def main():
    scan_file, profile_file, oldest, since = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    starts = carried(scan_file, profile_file)
    read_from = {name: min(max(start, oldest), since) for name, start in starts.items()}
    if len(sys.argv) == 5:
        for name, start in read_from.items():
            print("- Not read yet: {}, from {}".format(name, time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(start))))
        return
    stage = Path(sys.argv[5])
    brief = json.loads((stage / "brief.json").read_text(encoding="utf-8"))
    scan = json.loads((stage / "scan.json").read_text(encoding="utf-8"))
    scan["unread"] = still_unread(brief, since, starts)
    scan["lost"] = {name: [start, read_from[name]] for name, start in starts.items()
                    if start < read_from[name] and name not in scan["unread"]}
    (stage / "scan.json").write_text(json.dumps(scan), encoding="utf-8")


if __name__ == "__main__":
    main()
