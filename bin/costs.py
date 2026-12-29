#!/usr/bin/env python3
"""Show the cost and the time of each brief, and the averages of quiet and crowded days.

Usage: costs.py OUT_DIR
       costs.py --add TOTAL RUN_JSON    (prints TOTAL plus the cost of that run)
"""
import datetime as dt
import json
import re
import statistics
import sys
from pathlib import Path


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def minutes(folder, scan):
    if scan.get("finished"):
        return (scan["finished"] - scan["until"]) / 60
    try:
        log = (folder / "run.log").read_text(encoding="utf-8")
    except OSError:
        return None
    started = taken = None
    for hour, minute, second, event in re.findall(r"^(\d\d):(\d\d):(\d\d) (Attempt 1|Brief ready)", log, re.M):
        moment = int(hour) * 60 + int(minute) + int(second) / 60
        if event == "Attempt 1":
            started = moment
        elif started is not None:
            taken = (moment - started) % (24 * 60)
    return taken


def row_of(folder):
    brief, scan = load(folder / "brief.json"), load(folder / "scan.json")
    cost = float(scan.get("cost_usd") or load(folder / "run.json").get("total_cost_usd") or 0)
    if not brief or not cost:
        return None
    sections = [brief.get(name) or [] for name in ("todos", "push_forward", "in_progress", "updates")]
    return {"day": dt.date.fromisoformat(folder.name), "items": sum(map(len, sections)), "actions": len(sections[0]),
            "minutes": minutes(folder, scan), "cost": cost}


def days(out):
    for folder in sorted(out.glob("20??-??-??")):
        try:
            row = row_of(folder)
        except (AttributeError, KeyError, TypeError, ValueError):
            print("The files of {} could not be read.".format(folder.name), file=sys.stderr)
            continue
        if row:
            yield row


def average(rows):
    times = [row["minutes"] for row in rows if row["minutes"] is not None]
    return "${:.2f}{} on average ({} day{})".format(
        statistics.mean(row["cost"] for row in rows), " and {:.1f} min".format(statistics.mean(times)) if times else "",
        len(rows), "" if len(rows) == 1 else "s")


def table(rows):
    lines = ["{:<16} {:>5} {:>8} {:>8} {:>8}".format("Day", "Items", "Actions", "Minutes", "Cost")]
    for row in rows:
        lines.append("{:<16} {:>5} {:>8} {:>8} {:>8}".format(
            row["day"].strftime("%a %d %b %Y"), row["items"], row["actions"],
            "-" if row["minutes"] is None else "{:.1f}".format(row["minutes"]), "${:.2f}".format(row["cost"])))
    middle = int(statistics.median(row["items"] for row in rows))
    quiet = [row for row in rows if row["items"] <= middle]
    crowded = [row for row in rows if row["items"] > middle]
    if crowded:
        lines += ["", "Quiet days, {} items or fewer: {}".format(middle, average(quiet)),
                  "Crowded days, more than {} items: {}".format(middle, average(crowded))]
    else:
        lines += ["", "All days: {}".format(average(rows))]
    lines += ["", "Claude Code estimates the cost. It is not a bill."]
    return "\n".join(lines)


def main():
    if sys.argv[1] == "--add":
        print(float(sys.argv[2]) + (load(Path(sys.argv[3])).get("total_cost_usd") or 0))
        return
    rows = list(days(Path(sys.argv[1])))
    print(table(rows) if rows else "There is no brief with a cost yet. Run: daily-brief")


if __name__ == "__main__":
    main()
