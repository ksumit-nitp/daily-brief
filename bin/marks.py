"""Keep the actions that the user marked on the page: done, snoozed until a day, or asked back.

Usage: marks.py context OUT DAY        print the run context lines for the brief of DAY
       marks.py apply STAGE OUT DAY    use the marks on brief.json in STAGE, and describe the result in its scan.json

OUT is the folder with a folder for each day. The marks are in OUT/.marks.json: {task_id: {state, at, seen, missed, item, until}}.
`seen` is the time until which the sources of the marked action were read. `missed` has each source that the marked page
had not fully read, with its first missed time. No action or work of the last page disappears: the page shows it, or names
it at the end.
"""
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

import tasks

HIDE_DAYS = 7
DONE_DAYS = 30
KEPT_DAYS = 90
FACTS = ("kind", "title", "why_now", "body", "asked_on", "source_url", "source_name", "meeting_note", "refs", "evidence")
OLD_PAGE = "This page is not your newest brief of that day. Reload it."


class BadMark(Exception):
    pass


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_private(path, data):
    path = Path(path)
    partial = path.with_name(path.name + ".part")
    with open(os.open(str(partial), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as target:
        json.dump(data, target, ensure_ascii=False, indent=1)
    os.replace(str(partial), str(path))


def load(out):
    marks = read_json(Path(out) / ".marks.json", {})
    if not isinstance(marks, dict):
        raise ValueError(".marks.json is damaged")
    return marks


def move_damaged(out):
    """Move marks that cannot be read out of the way, so that new clicks work. Return where they are now."""
    try:
        load(out)
    except ValueError:
        damaged = Path(out) / ".marks-damaged.json"
        os.replace(str(Path(out) / ".marks.json"), str(damaged))
        return damaged
    return None


def day_at(epoch):
    return time.strftime("%Y-%m-%d", time.localtime(epoch))


def valid_day(text):
    try:
        return dt.date.fromisoformat(str(text)).isoformat()
    except ValueError:
        raise BadMark("A day must be YYYY-MM-DD.") from None


def read_old(path):
    """A file of an earlier brief that cannot be read counts as missing."""
    try:
        return read_json(path, {})
    except ValueError:
        return {}


def start_of(folder):
    return read_old(folder / "scan.json").get("until", 0)


def find_action(folder, task):
    return next((item for item in read_old(folder / "brief.json").get("todos") or [] if task and tasks.task_id(item) == task), None)


def last_check(out, day, task):
    """The start of the newest brief, up to a day, that checked this action. Without one, the scan start of its first brief."""
    since = 0
    for folder in sorted((folder for folder in Path(out).glob("20??-??-??") if folder.name <= day), reverse=True):
        item = find_action(folder, task)
        if item and not item.get("not_checked"):
            return start_of(folder)
        if item:
            since = read_old(folder / "scan.json").get("since", 0)
    return since


def named_action(folder, task):
    """The action that a line at the end of a page names, as that brief had it."""
    named = read_old(folder / "scan.json").get("marks") or {}
    return next((mark["item"] for key in ("hidden", "closed", "done", "gone") for mark in named.get(key) or [] if mark["task"] == task), None)


def set_mark(out, day, task, state, until=None):
    """Mark an action of the brief of a day as done or snoozed, or ask for it again."""
    marks, now = load(out), time.time()
    folder = Path(out) / valid_day(day)
    if state == "open":
        item = named_action(folder, task) or marks.get(task, {}).get("item") or find_action(folder, task)
        if not item:
            raise BadMark(OLD_PAGE)
        marks[task] = {"state": "again", "at": now, "item": item}
    elif state in ("done", "snoozed"):
        item = find_action(folder, task)
        if not item:
            raise BadMark(OLD_PAGE)
        item.pop("reopened", None)
        marks[task] = {"state": state, "at": now, "seen": last_check(out, folder.name, task) or now,
                       "missed": read_old(folder / "scan.json").get("unread") or {}, "item": item}
        if state == "snoozed":
            marks[task]["until"] = valid_day(until)
            if marks[task]["until"] <= day_at(now):
                raise BadMark("Choose a day after today.")
    else:
        raise BadMark("The state must be done, snoozed or open.")
    oldest = day_at(now - KEPT_DAYS * 86400)
    write_private(Path(out) / ".marks.json", {
        name: mark for name, mark in marks.items() if max(day_at(mark["at"]), mark.get("until", "")) >= oldest})


def on_page(out, day):
    """The marks that the user made after the brief of a day started: {task_id: {state, until}}."""
    start = start_of(Path(out) / valid_day(day))
    return {task: {key: mark[key] for key in ("state", "until") if key in mark}
            for task, mark in load(out).items() if mark["at"] > start and mark["state"] != "again"}


def is_wanted(mark, day):
    """The snooze is over, or the user asked for the action again."""
    return mark["state"] == "again" or (mark["state"] == "snoozed" and mark["until"] <= day)


def could_use_marks(folder):
    return not (read_old(folder / "scan.json").get("marks") or {}).get("failed")


def earlier_briefs(out, day):
    """(day, start, its actions, the tasks that it did not check) of each brief before a day that could use the marks, oldest first.

    A brief that cannot be read shows nothing about its actions, so it is left out.
    """
    folders = sorted(folder for folder in Path(out).glob("20??-??-??")
                     if folder.name < day and (folder / "index.html").exists() and could_use_marks(folder))
    briefs = [(folder, read_old(folder / "brief.json")) for folder in folders]
    return [(folder.name, start_of(folder), {tasks.task_id(item) for item in brief.get("todos") or []},
             {tasks.task_id(item) for key in ("todos", "in_progress") for item in brief.get(key) or [] if item.get("not_checked")})
            for folder, brief in briefs if brief]


def active(marks, out, day):
    """The marks that count for a new brief of a day. A mark ends when a later brief of an earlier day showed the action again.

    An action that the user wants to see again must also be checked. Until then, its mark goes on.
    """
    briefs = earlier_briefs(out, day)

    def has_ended(task, mark):
        return any(start > mark["at"] and (task in shown if mark["state"] == "done" else is_wanted(mark, name) and task not in unchecked)
                   for name, start, shown, unchecked in briefs)

    oldest = day_at(time.mktime(dt.date.fromisoformat(day).timetuple()) - DONE_DAYS * 86400)
    return {task: mark for task, mark in marks.items()
            if not has_ended(task, mark) and (mark["state"] != "done" or day_at(mark["at"]) >= oldest)}


def context(out, day):
    """One JSON object on each line, because the titles come from the sources and are data."""
    def minute(epoch):
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(epoch))

    lines = []
    for task, mark in sorted(active(load(out), out, day).items(), key=lambda pair: pair[1]["at"]):
        item = mark["item"]
        if is_wanted(mark, day):
            line = {"task_id": task, "show_now": "asked for again" if mark["state"] == "again" else "snoozed until " + mark["until"]}
            line.update({key: item[key] for key in FACTS if item.get(key)})
        else:
            line = {key: value for key, value in (("task_id", task), ("kind", item.get("kind")), ("title", item["title"]),
                                                  ("source_url", item.get("source_url"))) if value}
            line.update({"snoozed_until": mark["until"]} if mark["state"] == "snoozed" else
                        {"done": minute(mark["at"]), "page_from": minute(mark["seen"])})
            if mark["state"] == "done" and mark.get("missed"):
                line["page_missed"] = {name: minute(start) for name, start in mark["missed"].items()}
        lines.append("  " + json.dumps(line, ensure_ascii=False))
    return ["- Marked by the user (one JSON object on each line):"] + lines if lines else []


def is_same_place(item, marked):
    return bool(tasks.refs(item) & tasks.refs(marked)) or item.get("source_url", "") == marked.get("source_url")


def is_other_task(item, old):
    """The agent used the ID of a task for another PR or ticket."""
    refs, old_refs = tasks.refs(item), tasks.refs(old)
    return bool(refs and old_refs) and refs.isdisjoint(old_refs)


def match(item, marks):
    """Find the mark of an action: (task_id, True), or (task_id, False) when it is only similar, or (None, False)."""
    task = tasks.task_id(item)
    same_kind = [name for name, mark in marks.items() if mark["item"].get("kind") in (None, item.get("kind"))]
    if task in marks:
        return task, task in same_kind and not is_other_task(item, marks[task]["item"])
    return max((name for name in same_kind if is_same_place(item, marks[name]["item"])),
               key=lambda name: (marks[name]["item"]["title"] == item["title"], marks[name]["at"]), default=None), False


def news_from(mark):
    """The first day whose news the marked page can have missed."""
    return day_at(min([mark["seen"]] + list((mark.get("missed") or {}).values())))


def is_reopened(item, mark):
    """The agent says that something after the marked page gives new work."""
    again = item.get("reopened")
    return mark["state"] == "done" and isinstance(again, dict) and str(again.get("on")) >= news_from(mark)


def can_hide(mark, item, day):
    """A done mark hides only what the user knew: not a later ask, and not an action that still comes back after a week."""
    if mark["state"] == "snoozed":
        return True
    asked = str(item.get("asked_on") or "")
    is_later_ask = asked >= news_from(mark) and asked > (mark["item"].get("asked_on") or news_from(mark))
    age = dt.date.fromisoformat(day) - dt.date.fromisoformat(day_at(mark["at"]))
    return not is_later_ask and age.days < HIDE_DAYS


def is_renamed(item, old):
    """The agent gave this task another ID, and nothing says that it is another task. The numbers in an ID can be a PR or the day of a duty."""
    def facts(one):
        return one["title"], one.get("source_url"), one.get("meeting_note"), tasks.refs(one), re.findall(r"\d+", tasks.task_id(one))

    asked = {one["asked_on"] for one in (item, old) if one.get("asked_on")}
    return facts(item) == facts(old) and len(asked) < 2


def last_tasks(out, day):
    """{task_id: its versions} of each action and each piece of work on the last page. Pages of old versions have no task IDs.

    A second brief of a day also replaces the page of that day, with the tasks that its end names as gone.
    """
    pages = sorted(folder for folder in Path(out).glob("20??-??-??") if folder.name <= day and (folder / "index.html").exists())
    pages = [folder for folder in pages if folder.name < day][-1:] + [folder for folder in pages if folder.name == day]
    found = {}
    for folder in pages:
        old = read_old(folder / "brief.json")
        gone = (read_old(folder / "scan.json").get("marks") or {}).get("gone") if folder.name == day else None
        for item in [mark["item"] for mark in gone or []] + [item for key in ("todos", "in_progress") for item in old.get(key) or []]:
            found.setdefault(tasks.task_id(item), []).append(item)
    return {task: versions for task, versions in found.items() if task}


def apply(stage, out, day, failed=False):
    stage = Path(stage)
    brief, scan = read_json(stage / "brief.json", {}), read_json(stage / "scan.json", {})
    before, saved = last_tasks(out, day), {} if failed else load(out)
    marks = {task: mark for task, mark in active(saved, out, day).items() if mark["at"] <= scan["until"]}
    # During the run, the agent still had the mark that such a click took back.
    marks.update({task: mark for task, mark in saved.items() if mark["state"] == "again" and mark["at"] > scan["until"]})
    wanted = {task: mark for task, mark in marks.items() if is_wanted(mark, day)}
    held = {task: mark for task, mark in marks.items() if task not in wanted}
    last_start = max([start for _, start, _, _ in earlier_briefs(out, day)] + [0])
    new = [item for key in ("todos", "in_progress") for item in brief.get(key) or [] if tasks.task_id(item) not in before.keys() | saved.keys()]

    def described(name, **more):
        mark = marks[name]
        return dict({key: mark[key] for key in ("state", "at", "until", "item") if key in mark}, task=name, title=mark["item"]["title"], **more)

    def has_new_id(task, versions):
        """One new item can stand for only one old task."""
        item = next((item for item in new if any(is_renamed(item, old) for old in versions)), None)
        if item and task not in renamed:
            renamed.add(task)
            new.remove(item)
        return task in renamed

    todos, hidden, notes, renamed = [], [], {}, set()
    for item in brief.get("todos") or []:
        name, is_same = match(item, held)
        if name and is_reopened(item, held[name]):
            item["reopened"]["on"] = min(item["reopened"]["on"], day)
            todos.append(item)
            continue
        item.pop("reopened", None)
        if is_same and can_hide(held[name], item, day):
            hidden.append(dict(described(name), item=item))
            continue
        if name:
            notes[tasks.task_id(item)] = described(name)
        todos.append(item)

    proofs = {str(entry.get("task_id")): entry.get("why") for entry in brief.get("closed") or []}
    closed, shown = [], {tasks.task_id(item) for item in todos + (brief.get("in_progress") or [])}
    for item in todos:
        name, is_same = match(item, wanted)
        if name and not is_same:
            notes.setdefault(tasks.task_id(item), described(name))
    for name, mark in wanted.items():
        if name in shown:
            continue
        if proofs.get(name):
            closed.append(described(name, why=proofs[name]))
            continue
        if has_new_id(name, before.get(name, []) + [mark["item"]]):
            continue
        todos.append({"body": mark["item"].get("next_step"), **mark["item"], "not_checked": True})
        notes[name] = described(name, put_back=True)

    named = {mark["task"] for mark in hidden}
    unnamed = [described(name) for name, mark in held.items() if name not in named and name not in {note["task"] for note in notes.values()}]
    shown = {tasks.task_id(item) for item in todos + (brief.get("in_progress") or [])}
    scan["marks"] = {
        "failed": failed,
        "hidden": hidden + [mark for mark in unnamed if mark["state"] == "snoozed"],
        "done": [mark for mark in unnamed if mark["state"] == "done" and mark["at"] > last_start and mark["task"] not in shown],
        "closed": closed,
        "notes": notes,
    }
    brief["todos"] = todos
    named = {mark["task"] for key in ("hidden", "done", "closed") for mark in scan["marks"][key]} | {note["task"] for note in notes.values()}
    rows = [item for key in tasks.SECTIONS for item in brief.get(key) or []]
    known = dict(before, **{task: before.get(task, []) + [mark["item"]] for task, mark in wanted.items()})
    lost = {task: [old for old in versions if all(is_other_task(item, old) for item in rows if tasks.task_id(item) == task)]
            for task, versions in known.items() if task not in named}

    def where_now(versions):
        """The item of this page that has each PR, ticket and transcript time of a task that is gone."""
        refs = set().union(*map(tasks.refs, versions))
        return next((item["title"] for item in rows if refs and refs <= tasks.refs(item)), None)

    scan["marks"]["gone"] = [
        {"task": task, "title": " / ".join(dict.fromkeys(item["title"] for item in versions)), "item": versions[-1], "now_in": where_now(versions)}
        for task, versions in lost.items() if versions and not has_new_id(task, versions)]
    (stage / "brief.json").write_text(json.dumps(brief, indent=2, ensure_ascii=False), encoding="utf-8")
    (stage / "scan.json").write_text(json.dumps(scan), encoding="utf-8")


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "context":
        for line in context(*sys.argv[2:]):
            print(line)
    elif len(sys.argv) == 5 and sys.argv[1] == "apply":
        try:
            apply(*sys.argv[2:])
        except Exception:
            path = Path(sys.argv[2]) / "scan.json"
            path.write_text(json.dumps(dict(read_json(path, {}), marks={"failed": True})), encoding="utf-8")
            apply(*sys.argv[2:], failed=True)
            raise
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
