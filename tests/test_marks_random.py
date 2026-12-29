"""Nothing disappears between two pages: random clicks, sources that fail, and an agent that gives items back in random ways."""
import contextlib
import html
import io
import json
import os
import random
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from sandbox import DAY, MONDAY, REPO

sys.path.insert(0, os.path.join(REPO, "bin"))
import marks  # noqa: E402
import render  # noqa: E402

WAYS = ["same", "same", "title", "kind", "link", "other item", "new name", "news", "moved", "reopened", "later ask", "closed", "left out", "left out"]
ENDS = ("hidden", "done", "closed", "gone")


def as_action(item, kind="reply"):
    return dict({key: value for key, value in item.items() if key not in ("stage", "state", "next_step")}, kind=kind, why_now="Today", body="Text.")


def as_work(item):
    return dict({key: value for key, value in item.items() if key not in ("kind", "why_now", "body")}, stage="waiting", state="Waits", next_step="Ask.")


def look(item):
    return item["title"], item["source_url"], tuple(sorted(item["refs"])), item["due"]


class World:
    """The code under test does not know the `thing` of an item: the real task, whatever its name and its title are now."""

    def __init__(self, seed, out):
        self.random, self.out, self.now, self.log, self.count = random.Random(seed), Path(out), MONDAY, [], 0
        self.day, self.yesterday, self.rows, self.gone, self.pages = "", [], [], [], []
        self.things, self.clicked, self.not_yet_checked = {}, {}, set()

    def new_name(self, item):
        self.count += 1
        return dict(item, task_id="task-{}{}".format("".join("abcdefghij"[int(digit)] for digit in str(self.count)), item["due"]))

    def new_item(self):
        source = self.random.choice(["Slack", "GitHub"])
        item = self.new_name({"title": "Title {}.".format(self.random.randrange(4)), "label": "Checkout", "source_name": source,
                              "source_url": "https://example.com/{}/{}".format(source, self.random.randrange(2)),
                              "refs": self.random.sample(["OPS-41", "shop/web#{}".format(self.count)], self.random.randrange(3)),
                              "due": self.random.choice(["", "", "-2026-03-20", "-w12"])})
        item["thing"] = self.count
        return as_action(item, self.random.choice(["reply", "review"])) if self.random.random() < .7 else as_work(item)

    def day_after(self, days=0):
        return time.strftime("%Y-%m-%d", time.localtime(self.now + days * DAY))

    def agent(self, item, brief, failed):
        way = "not checked" if item["source_name"] in failed else self.random.choice(WAYS)
        self.log.append("  {} (thing {}) -> {}".format(item["task_id"], item["thing"], way))
        if way == "left out":
            return
        if way == "closed":
            brief["closed"].append({"task_id": item["task_id"], "why": "Proof."})
            return
        if way == "news":
            brief["updates"].append(self.new_name(as_action(item)))
            return
        item = {"same": lambda: item, "title": lambda: dict(item, title=item["title"] + "!"), "kind": lambda: as_action(item, "pick_up"),
                "link": lambda: dict(item, source_url=item["source_url"] + "/new"), "other item": lambda: dict(self.new_item(), source_url=item["source_url"], title=item["title"]),
                "new name": lambda: self.new_name(item), "moved": lambda: as_action(item) if "stage" in item else as_work(item),
                "reopened": lambda: dict(item, reopened={"on": self.day, "why": "New."}), "later ask": lambda: dict(item, asked_on=self.day),
                "not checked": lambda: dict(item, not_checked=True)}[way]()
        brief["in_progress" if "stage" in item else "todos"].append(item)

    def missing(self, expected, entries):
        """The expected things that no entry stands for. An entry that is not needed for its own thing can stand for one that looks the same."""
        looks, there = {}, {}
        for item in expected:
            looks.setdefault(item["thing"], set()).add(look(item))
        for item in entries:
            there.setdefault(item["thing"], []).append(look(item))
        lost = []
        for thing in sorted(looks.keys() - there.keys()):
            twin = next((other for other in there if len(there[other]) > (other in looks) and looks[thing] & set(there[other])), None)
            if twin:
                there[twin].remove((looks[thing] & set(there[twin])).pop())
            else:
                lost.append("thing {}".format(thing))
        return lost

    def brief(self, *added):
        """Make a brief from the last pages and the marks. Return what is wrong with its page."""
        start, day = self.now, self.day_after()
        told = {mark["task_id"]: mark for mark in map(json.loads, marks.context(self.out, day)[1:])}
        if day != self.day:
            self.day, self.yesterday, self.rows, self.gone = day, self.rows, [], []
        failed = {source for source in ("Slack", "GitHub") if self.random.random() < .15}
        self.log.append("brief of {}, failed: {}, told: {}".format(time.strftime("%Y-%m-%d %H:%M", time.localtime(start)), sorted(failed), list(told)))
        known = {item["task_id"]: item for item in self.rows + self.yesterday + list(added)}
        for task, mark in told.items():
            known[task] = dict(self.things[task], **{key: mark[key] for key in marks.FACTS if key in mark})
        brief = {"todos": [], "in_progress": [], "updates": [], "closed": [], "day": {}}
        for item in known.values():
            self.agent({key: value for key, value in item.items() if key not in ("reopened", "not_checked")}, brief, failed)
        folder, page = self.write(brief, {"since": start - DAY, "until": start, "finished": start + 600, "unread": {source: start - DAY for source in failed}})
        brief, scan = (json.loads((folder / name).read_text(encoding="utf-8")) for name in ("brief.json", "scan.json"))
        rows, ends = brief["todos"] + brief["in_progress"], [mark for key in ENDS for mark in scan["marks"][key]]
        shown, wanted = {item["task_id"] for item in rows}, {task for task, mark in told.items() if "show_now" in mark}

        before = self.yesterday + self.rows + self.gone + [known[task] for task in wanted]
        wrong = self.missing(before + list(self.clicked.values()), rows + [mark["item"] for mark in ends + list(scan["marks"]["notes"].values())])
        wrong += self.missing([item for item in before if item["task_id"] in wanted], rows + [mark["item"] for mark in scan["marks"]["closed"]])
        wrong += ["{} is not wanted any more".format(task) for task in self.not_yet_checked - set(self.clicked) - wanted]
        wrong += ["{} is not in the text of the page".format(title) for title in [item["title"] for item in rows + ends] if title not in page]
        wrong += ["the end names a task two times"] if len({mark["task"] for mark in ends}) < len(ends) else []
        wrong += ["the end names {}, which is on the page".format(mark["task"]) for mark in scan["marks"]["gone"] if mark["task"] in shown]

        self.not_yet_checked = {item["task_id"] for item in rows if item.get("not_checked")} & wanted
        self.rows, self.gone = rows, [mark["item"] for mark in scan["marks"]["gone"]]
        self.things.update({item["task_id"]: item for item in rows})
        held = {task for task, mark in marks.load(self.out).items() if mark["state"] == "snoozed" and mark["until"] > day}
        self.clicked = {task: item for task, item in self.clicked.items() if task in held}
        self.pages.append((day, [(item["task_id"], item, state) for item in brief["todos"] for state in ("done", "snoozed")] +
                           [(mark["task"], mark["item"], "open") for mark in ends]))
        return wrong

    def write(self, brief, scan):
        folder = self.out / self.day
        folder.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory() as stage:
            files = {"brief.json": brief, "scan.json": scan}
            for name, data in files.items():
                Path(stage, name).write_text(json.dumps(data), encoding="utf-8")
            marks.apply(stage, self.out, self.day)
            for name in files:
                (folder / name).write_text(Path(stage, name).read_text(encoding="utf-8"), encoding="utf-8")
        arguments = ["render", str(folder / "brief.json"), str(folder), "--scan", str(folder / "scan.json"), "--day", self.day]
        with mock.patch.object(sys, "argv", arguments), mock.patch.object(render, "fetch_painting", return_value=False), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            render.main()
        text = (folder / "index.html").read_text(encoding="utf-8")
        return folder, html.unescape(re.sub(r"<(script|style)>.*?</\1>", "", text, flags=re.S))

    def click(self):
        """Mark an action of one of the last pages, or press the button of a line at its end. The page can be an old tab."""
        day, choices = self.random.choice(self.pages[-3:])
        if not choices:
            return
        task, item, state = self.random.choice(choices)
        self.log.append("{} on a page of {}: {}".format(task, day, state))
        try:
            with mock.patch("time.time", return_value=self.now):
                marks.set_mark(self.out, day, task, state, self.day_after(self.random.choice([1, 2, 4])) if state == "snoozed" else None)
        except marks.BadMark:
            self.log.append("  refused")
        else:
            self.clicked[task] = item


class RandomTest(unittest.TestCase):
    def test_page_shows_or_names_everything_that_was_on_the_last_one(self):
        for seed in range(120):
            with self.subTest(seed), tempfile.TemporaryDirectory() as out:
                world = World(seed, out)
                self.assertEqual(world.brief(*(world.new_item() for _ in range(4))), [], "\n".join(world.log))
                for _ in range(5):
                    for _ in range(world.random.randrange(3)):
                        world.now += 600
                        world.click()
                    world.now += world.random.choice([3600, 3600, DAY, DAY, 3 * DAY])
                    self.assertEqual(world.brief(), [], "\n".join(world.log))


if __name__ == "__main__":
    unittest.main()
