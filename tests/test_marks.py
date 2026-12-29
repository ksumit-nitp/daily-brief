import html
import json
import os
import re
import sys
import unittest
from unittest import mock

from sandbox import DAY, MONDAY, REPO, Sandbox

sys.path.insert(0, os.path.join(REPO, "bin"))
import marks  # noqa: E402


def action(task, title, kind="reply", **more):
    return dict({"task_id": task, "kind": kind, "label": "Checkout", "title": title, "body": "Text.", "why_now": "Today",
                 "source_url": "https://example.com/" + task, "source_name": "Slack"}, **more)


PLAN = action("rollout-plan", "Reply to Asha on the plan", asked_on="2026-03-12")
PRICES = action("price-list", "Send Ravi the prices")
NOT_CHECKED = "Not checked today, because its source could not be read."


def work(task, title, **more):
    return dict({"task_id": task, "label": "Checkout", "title": title, "stage": "building", "state": "Two of three parts are ready",
                 "next_step": "Write the last part.", "source_url": "https://example.com/" + task, "source_name": "GitHub"}, **more)


def review(task, *repos):
    return work(task, "Get reviews of " + " and ".join(repos), refs=["shop/{}#7".format(repo) for repo in repos])


class CarryoverTest(unittest.TestCase):
    """Day 0 is Monday 16 March 2026."""

    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)

    def brief(self, day, *todos, hours=0, work=(), **more):
        """Make a brief. Return its action titles, its page, and what the agent was told about the marks."""
        self.box.now = MONDAY + day * DAY + hours * 3600
        self.box.result(dict(dict(self.box.sample(), updates=[]), todos=list(todos), in_progress=list(work), **more))
        done = self.box.run("run-brief", "--force")
        self.assertEqual(done.returncode, 0, done.stderr)
        page = html.unescape(self.box.read("out/{}/index.html".format(self.box.day())))
        told = self.box.stub("prompt").partition("- Marked by the user")[2].splitlines()[1:]
        return re.findall(r'<li class="todo".*?<h3>(.*?)</h3>', page), page, [json.loads(line) for line in told]

    def mark(self, task, state, until=None, hours=1):
        with mock.patch("time.time", return_value=self.box.now + hours * 3600):
            marks.set_mark(self.box.path("out"), self.box.day(), task, state, until)

    def test_done_action_stays_out_with_a_new_title_a_new_rank_and_a_new_link(self):
        self.brief(0, PRICES, PLAN)
        self.mark("rollout-plan", "done")
        moved = action("rollout-plan", "Answer Asha's plan", source_url="https://example.com/doc", evidence=[{"name": "PR 7", "url": "https://example.com/pr/7"}])
        titles, page, told = self.brief(1, moved, PRICES)
        self.assertEqual(titles, ["Send Ravi the prices"])
        self.assertIn("Not shown, because you marked it as done on 16 Mar: Reply to Asha on the plan.", page)
        self.assertEqual(told, [{"task_id": "rollout-plan", "kind": "reply", "title": "Reply to Asha on the plan",
                                 "source_url": "https://example.com/rollout-plan", "done": "2026-03-16 11:00", "page_from": "2026-03-16 10:00"}])
        self.assertEqual(self.brief(6, moved, PRICES)[0], ["Send Ravi the prices"])

    def test_done_action_that_still_comes_back_after_a_week_is_shown_with_a_note(self):
        duty = action("weekly-report", "Send the weekly report", "pick_up")
        self.brief(0, duty)
        self.mark("weekly-report", "done")
        titles, page, _ = self.brief(7, duty)
        self.assertEqual(titles, ["Send the weekly report"])
        self.assertIn("On 16 Mar you marked this as done: Send the weekly report. It can be the same task.", page)

    def test_done_does_not_hide_a_later_ask_with_the_same_name(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        titles, page, _ = self.brief(1, dict(PLAN, title="Reply to Asha on the budget", asked_on="2026-03-17"))
        self.assertEqual(titles, ["Reply to Asha on the budget"])
        self.assertIn("On 16 Mar you marked this as done: Reply to Asha on the plan.", page)

    def test_page_names_both_titles_when_a_hidden_action_has_a_new_one(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        titles, page, _ = self.brief(1, dict(PLAN, title="Reply to Asha on the budget"))
        self.assertEqual(titles, [])
        self.assertIn("marked it as done on 16 Mar: Reply to Asha on the plan. Now it is: Reply to Asha on the budget.", page)
        self.mark("rollout-plan", "open")
        titles, _, told = self.brief(2)
        self.assertEqual((titles, told[0]["title"]), (["Reply to Asha on the budget"], "Reply to Asha on the budget"))

    def test_next_page_names_each_done_action_that_the_agent_left_out(self):
        self.brief(0, PLAN, PRICES)
        self.mark("rollout-plan", "done")
        self.mark("price-list", "done")
        page = self.brief(1)[1]
        self.assertIn("<summary>Not shown, because you marked them as done: 2</summary>", page)
        for title in ("Reply to Asha on the plan", "Send Ravi the prices"):
            self.assertIn("Not shown, because you marked it as done on 16 Mar: {}.".format(title), page)
        self.assertNotIn("you marked", self.brief(2)[1])

    def test_ask_between_the_page_and_the_tick_opens_the_action_again(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done", hours=7.5)
        titles, _, told = self.brief(1, dict(PLAN, reopened={"on": "2026-03-16", "why": "Asha asked for a new date at noon"}))
        self.assertEqual((told[0]["page_from"], told[0]["done"]), ("2026-03-16 10:00", "2026-03-16 17:30"))
        self.assertEqual(titles, ["Reply to Asha on the plan"])

    def test_done_action_opens_again_for_new_work_and_stays_open(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        titles, page, _ = self.brief(1, dict(PLAN, reopened={"on": "2026-03-17", "why": "Asha moved the deadline to Friday"}))
        self.assertEqual(titles, ["Reply to Asha on the plan"])
        self.assertIn("Open again, 17 Mar</span>Asha moved the deadline to Friday", page)
        titles, _, told = self.brief(2, PLAN)
        self.assertEqual((titles, told), (["Reply to Asha on the plan"], []))
        self.mark("rollout-plan", "done")
        self.assertEqual(self.brief(3, PLAN)[0], [])

    def test_news_from_before_the_tick_does_not_open_an_action(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        self.assertEqual(self.brief(1, dict(PLAN, reopened={"on": "2026-03-13", "why": "Asha asked"}))[0], [])

    def test_snoozed_action_is_out_until_its_day(self):
        self.brief(0, PLAN, PRICES)
        self.mark("rollout-plan", "snoozed", "2026-03-18")
        titles, page, told = self.brief(1, dict(PLAN, reopened={"on": "2026-03-17", "why": "Asha asks again"}), PRICES)
        self.assertEqual(titles, ["Send Ravi the prices"])
        self.assertIn("Snoozed until Wed 18 Mar: Reply to Asha on the plan.", page)
        self.assertEqual([mark["snoozed_until"] for mark in told], ["2026-03-18"])
        titles, page, told = self.brief(2, PLAN, PRICES)
        self.assertEqual(titles, ["Reply to Asha on the plan", "Send Ravi the prices"])
        self.assertNotIn("Snoozed until Wed 18 Mar", page)
        self.assertEqual([(mark["show_now"], mark["body"], mark["asked_on"]) for mark in told], [("snoozed until 2026-03-18", "Text.", "2026-03-12")])
        titles, _, told = self.brief(3, PLAN, PRICES)
        self.assertEqual((titles, told), (["Reply to Asha on the plan", "Send Ravi the prices"], []))

    def test_snooze_that_ends_on_a_day_without_a_brief_ends_in_the_next_one(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-18")
        titles, _, told = self.brief(4, PLAN)
        self.assertEqual((titles, [mark["show_now"] for mark in told]), (["Reply to Asha on the plan"], ["snoozed until 2026-03-18"]))

    def test_action_comes_back_when_its_snooze_ends_also_when_the_agent_says_nothing(self):
        self.brief(0, dict(PLAN, cta_label="Draft the reply", cta_prompt="Draft it"))
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        titles, page, _ = self.brief(1, PRICES)
        self.assertEqual(titles, ["Send Ravi the prices", "Reply to Asha on the plan"])
        self.assertIn("You snoozed it until today", page)
        self.assertIn("The brief did not check this again. You snoozed it on 16 Mar. The earlier page said: Today.", page)
        self.assertIn("Draft the reply with Claude", page)

    def test_snoozed_action_keeps_its_deadline(self):
        self.brief(0, dict(PLAN, why_now="Due Friday 20 March"))
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        page, told = self.brief(2, PRICES)[1:]
        self.assertEqual(told[0]["why_now"], "Due Friday 20 March")
        self.assertIn('<span>You snoozed it until Tue 17 Mar</span>', page)
        self.assertIn("The earlier page said: Due Friday 20 March.", page)

    def test_page_gives_the_proof_that_a_snoozed_action_is_closed(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        titles, page, _ = self.brief(1, PRICES, closed=[{"task_id": "rollout-plan", "why": "Asha took it back on 16 March."}])
        self.assertEqual(titles, ["Send Ravi the prices"])
        self.assertIn("You wanted to see this now, but it is closed: Reply to Asha on the plan. Asha took it back on 16 March.", page)

    def test_ended_snooze_stays_on_the_page_until_a_brief_checks_it(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        for day in (1, 2, 3):
            titles, page, told = self.brief(day, gaps=["Slack: the login has expired"])
            self.assertEqual((titles, len(told)), (["Reply to Asha on the plan"], 1))
            self.assertIn("The brief did not check this again. You snoozed it on 16 Mar.", page)
        titles, page, _ = self.brief(4, closed=[{"task_id": "rollout-plan", "why": "Asha took it back."}])
        self.assertEqual(titles, [])
        self.assertIn("but it is closed: Reply to Asha on the plan. Asha took it back.", page)
        self.assertEqual(self.brief(7)[2], [])

    def test_two_snoozed_actions_of_one_thread_come_back_one_time_each(self):
        budget = dict(PLAN, task_id="asha-budget", title="Reply to Asha on the budget")
        self.brief(0, PLAN, budget)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        self.mark("asha-budget", "snoozed", "2026-03-17", hours=2)
        titles, page, _ = self.brief(1, dict(PLAN, task_id="plan-answer"), dict(budget, task_id="budget-answer"))
        self.assertEqual(titles, ["Reply to Asha on the plan", "Reply to Asha on the budget"])
        for title in titles:
            self.assertIn("On 16 Mar you marked this to see later: {}. It can be the same task.".format(title), page)

    def test_snoozed_action_does_not_come_back_twice(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        renamed = dict(PLAN, task_id="asha-plan")
        self.assertEqual(self.brief(1, renamed)[0], ["Reply to Asha on the plan"])
        waiting = {key: PLAN[key] for key in ("task_id", "label", "source_url", "source_name")}
        waiting.update(title="Rollout plan", stage="waiting", state="Asha: reads it", next_step="Ask on Thursday.")
        self.assertEqual(self.brief(1, work=[waiting])[0], [])

    def test_open_action_is_named_when_a_new_one_only_looks_like_it(self):
        review = action("ops-41-web", "Review Ravi's PR", "review", refs=["shop/web#31", "OPS-41"], source_url="https://github.com/shop/web/pull/31")
        duty = action("weekly-status-2026-03-13", "Send the weekly status to Meera", "pick_up")
        answer = action("plan-web", "Answer Ravi", refs=["shop/web#31"])
        note = {"meeting": "Team sync", "date": "2026-03-13", "file": "sync.md"}
        promise = {key: value for key, value in action("send-notes", "Send the notes", meeting_note=note).items() if key != "source_url"}
        cases = [(PLAN, {"asked_on": "2026-03-16"}), (review, {"refs": ["shop/api#12", "OPS-41"], "source_url": "https://github.com/shop/api/pull/12"}),
                 (duty, {"task_id": "status-to-meera-2026-03-20"}), (dict(duty, task_id="status-w11"), {"task_id": "status-w12"}), (answer, {"refs": ["shop/api#12"]}),
                 (promise, {"meeting_note": dict(note, meeting="Planning", file="planning.md")})]
        for number, (old, more) in enumerate(cases):
            with self.subTest(old["task_id"]):
                self.brief(2 * number, old)
                titles, page, _ = self.brief(2 * number + 1, dict(old, **dict({"task_id": "new-name"}, **more)))
                self.assertEqual(titles, [old["title"]])
                self.assertIn("On your last page, but not on this one: 1", page)

    def test_update_does_not_stand_for_an_action_that_the_user_wants_to_see(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        news = dict(PLAN, task_id="asha-news", why_it_matters="Asha still waits.")
        self.assertEqual(self.brief(1, PRICES, updates=[news])[0], ["Send Ravi the prices", "Reply to Asha on the plan"])

    def test_proof_is_shown_when_a_new_item_looks_like_the_closed_action(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        page = self.brief(1, dict(PLAN, task_id="asha-plan", kind="pick_up"), closed=[{"task_id": "rollout-plan", "why": "Asha took it back."}])[1]
        self.assertIn("You wanted to see this now, but it is closed: Reply to Asha on the plan. Asha took it back.", page)

    def test_done_on_work_that_was_put_back_takes_it_out(self):
        self.brief(0, PRICES, work=[work("search-index", "Move the search index")])
        self.brief(1, PRICES)
        self.mark("search-index", "open")
        self.assertEqual(self.brief(2, PRICES)[0], ["Send Ravi the prices", "Move the search index"])
        self.mark("search-index", "done")
        self.assertEqual(self.brief(3, PRICES, action("search-index", "Move the search index", "pick_up"))[0], ["Send Ravi the prices"])

    def test_only_an_action_that_the_brief_left_out_shows_what_the_earlier_page_said(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-20")
        page = self.brief(1, dict(PLAN, kind="pick_up", why_now="Asha asks again", not_checked=True))[1]
        self.assertIn(NOT_CHECKED, page)
        self.assertIn("<span>Asha asks again</span>", page)
        self.assertNotIn("The earlier page said", page)

    def test_snoozed_action_that_moves_to_my_work_under_another_name_is_there_once(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        titles, page, _ = self.brief(1, work=[work("asha-reads", PLAN["title"], source_url=PLAN["source_url"])])
        self.assertEqual((titles, "On your last page" in page), ([], False))

    def test_action_that_the_user_asks_back_is_in_the_next_brief(self):
        for state, until in (("done", None), ("snoozed", "2026-03-25")):
            with self.subTest(state):
                self.brief(0, PLAN)
                self.mark("rollout-plan", state, until)
                self.assertEqual(self.brief(1)[0], [])
                self.mark("rollout-plan", "open")
                titles, page, told = self.brief(2)
                self.assertEqual([(mark["show_now"], mark["body"]) for mark in told], [("asked for again", "Text.")])
                self.assertEqual(titles, ["Reply to Asha on the plan"])
                self.assertIn("The brief did not check this again. You asked for it on 17 Mar.", page)
                self.assertEqual(self.brief(3)[0], ["Reply to Asha on the plan"])
                self.assertEqual([len(self.brief(day, PLAN)[2]) for day in (4, 7)], [1, 0])

    def test_action_that_the_user_asks_back_is_also_in_a_second_brief_of_the_day(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        self.assertEqual(self.brief(1)[0], [])
        self.mark("rollout-plan", "open")
        for hours in (2, 4):
            self.assertEqual(self.brief(1, hours=hours)[0], ["Reply to Asha on the plan"])
        self.assertEqual([len(self.brief(day, PLAN)[2]) for day in (2, 3)], [1, 0])

    def test_undo_during_a_run_brings_the_action_back(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        self.mark("rollout-plan", "open", hours=24.1)
        titles, page, _ = self.brief(1)
        self.assertEqual(titles, ["Reply to Asha on the plan"])
        self.assertIn("The brief did not check this again. You asked for it on 17 Mar.", page)

    def test_news_dated_after_today_opens_the_action_again(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        titles, page, _ = self.brief(1, dict(PLAN, reopened={"on": "2026-03-18", "why": "Asha asks for the new date"}))
        self.assertEqual(titles, ["Reply to Asha on the plan"])
        self.assertIn("Open again, 17 Mar", page)

    def test_snoozed_action_comes_back_next_to_other_work_on_the_same_pr(self):
        review = action("pr-7-review", "Review PR 7", "review", refs=["shop/web#7"])
        self.brief(0, review)
        self.mark("pr-7-review", "snoozed", "2026-03-17")
        deploy = {key: review[key] for key in ("label", "source_url", "source_name", "refs")}
        deploy.update(task_id="web-deploy", title="Web release", stage="waiting", state="Ravi: deploys PR 7", next_step="Ask on Thursday.")
        self.assertEqual(self.brief(1, work=[deploy])[0], ["Review PR 7"])

    def test_snoozed_action_comes_back_next_to_an_action_that_can_be_the_same(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        titles, page, _ = self.brief(1, dict(PLAN, task_id="asha-budget", title="Reply to Asha on the budget"))
        self.assertEqual(titles, ["Reply to Asha on the budget", "Reply to Asha on the plan"])
        self.assertIn("On 16 Mar you marked this to see later: Reply to Asha on the plan. It can be the same task.", page)

    def test_snoozed_action_comes_back_next_to_an_action_of_its_thread_that_opens_again(self):
        budget = dict(PLAN, task_id="asha-budget", title="Reply to Asha on the budget")
        for closed in ([], [{"task_id": "asha-budget", "why": "Asha took it back."}]):
            with self.subTest(closed=closed):
                self.brief(0, PLAN, budget)
                self.mark("rollout-plan", "done")
                self.mark("asha-budget", "snoozed", "2026-03-17")
                titles, page, _ = self.brief(1, dict(PLAN, reopened={"on": "2026-03-17", "why": "Asha asks again"}), closed=closed)
                self.assertEqual(titles, ["Reply to Asha on the plan"] + ([] if closed else ["Reply to Asha on the budget"]))
                self.assertIn("Open again, 17 Mar</span>Asha asks again", page)
                self.assertEqual("but it is closed: Reply to Asha on the budget. Asha took it back." in page, bool(closed))

    def test_page_says_when_the_clicks_cannot_be_read(self):
        for damaged in ("", "[]", '{"rollout-plan": {}}'):
            with self.subTest(damaged=damaged):
                self.brief(0, PLAN, PRICES)
                self.mark("rollout-plan", "snoozed", "2026-03-17")
                marks_file = self.box.read("out/.marks.json")
                self.box.write("out/.marks.json", damaged)
                page = self.brief(1, PRICES)[1]
                self.assertIn("so a snoozed action can be missing here", page.partition("<h2>My work")[0])
                self.assertIn('<p class="marked">Reply to Asha on the plan <a', page)
                self.box.write("out/.marks.json", marks_file)
                self.assertEqual(self.brief(2, PRICES)[0], ["Send Ravi the prices", "Reply to Asha on the plan"])

    def test_empty_list_does_not_hide_that_something_is_missing(self):
        self.brief(0, PLAN)
        self.assertIn("Nothing needs you today. The end of the page names what was on your last one.", self.brief(1)[1])
        self.assertIn("Nothing needs you today. Enjoy the quiet.", self.brief(2)[1])
        self.box.write("out/.marks.json", "[]")
        self.assertNotIn("Nothing needs you today", self.brief(3)[1])

    def test_damaged_old_brief_does_not_switch_the_marks_off(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        for name in ("brief.json", "scan.json"):
            self.box.write("out/2026-03-09/" + name, "")
        self.box.write("out/2026-03-09/index.html", "old")
        self.assertEqual(self.brief(1, PLAN)[0], [])

    def test_install_moves_clicks_that_cannot_be_read_and_keeps_them(self):
        self.brief(0, PLAN)
        self.box.write("out/.marks.json", "{")
        self.box.command("launchctl", "#!/bin/bash\nexit 0\n")
        done = self.box.run("install", "09:30")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("could not be read. They are now in", done.stderr)
        self.assertEqual((self.box.read("out/.marks-damaged.json"), self.box.exists("out/.marks.json")), ("{", False))
        self.mark("rollout-plan", "done")
        self.assertEqual(self.brief(1, PLAN)[0], [])

    def test_done_on_an_action_that_was_not_checked_opens_again_for_an_ask_of_the_missed_days(self):
        self.brief(0, PLAN)
        page = self.brief(1, dict(PLAN, not_checked=True), gaps=["Slack: the search failed"])[1]
        self.assertIn(NOT_CHECKED, page)
        self.mark("rollout-plan", "done")
        titles, _, told = self.brief(2, dict(PLAN, reopened={"on": "2026-03-16", "why": "Asha asked again on Monday"}))
        self.assertEqual((titles, told[0]["page_from"]), (["Reply to Asha on the plan"], "2026-03-16 10:00"))

    def test_done_action_that_comes_back_unchecked_says_both(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        page = self.brief(7, dict(PLAN, not_checked=True), gaps=["Slack: the search failed"])[1]
        self.assertIn(NOT_CHECKED, page)
        self.assertIn("On 16 Mar you marked this as done: Reply to Asha on the plan. It can be the same task.", page)

    def test_actions_of_a_source_that_fails_stay_until_a_brief_checks_them(self):
        self.brief(0, PLAN, PRICES)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        for day in (1, 2):
            titles, page, told = self.brief(day, dict(PLAN, not_checked=True), dict(PRICES, not_checked=True), gaps=["Slack: the login has expired"])
            self.assertEqual((titles, len(told), page.count(NOT_CHECKED)), (["Reply to Asha on the plan", "Send Ravi the prices"], 1, 2))
        page, told = self.brief(3, PLAN, PRICES, caught_up=["Slack"])[1:]
        self.assertEqual((len(told), NOT_CHECKED in page), (1, False))
        self.assertEqual(self.brief(4, PLAN, PRICES)[2], [])

    def test_undo_on_the_page_that_shows_the_action_keeps_it(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        self.mark("rollout-plan", "open", hours=2)
        self.assertEqual(marks.on_page(self.box.path("out"), self.box.day()), {})
        titles, page, told = self.brief(1, PLAN)
        self.assertEqual((titles, [mark["show_now"] for mark in told]), (["Reply to Asha on the plan"], ["asked for again"]))
        self.assertNotIn("did not check this again", page)
        self.assertEqual(self.brief(2, PLAN)[2], [])

    def test_tick_counts_from_the_last_brief_that_checked_the_action(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        self.assertIn("did not check this again", self.brief(1)[1])
        self.mark("rollout-plan", "done")
        titles, _, told = self.brief(2, dict(PLAN, reopened={"on": "2026-03-16", "why": "Asha asked again on Monday"}))
        self.assertEqual((titles, told[0]["page_from"]), (["Reply to Asha on the plan"], "2026-03-16 10:00"))

    def test_tick_does_not_hide_news_from_a_source_that_its_page_had_not_read(self):
        review = action("web-31", "Review Ravi's PR", "review", asked_on="2026-03-11")
        self.brief(0, review, gaps=["Slack: the search failed"])
        self.mark("web-31", "done")
        for hours, news in enumerate(({"reopened": {"on": "2026-03-15", "why": "Ravi asks about the new file"}}, {"asked_on": "2026-03-15"})):
            titles, _, told = self.brief(1, dict(review, **news), hours=hours, caught_up=["Slack"])
            self.assertEqual(titles, ["Review Ravi's PR"])
            self.assertEqual((told[0]["page_from"], told[0]["page_missed"]), ("2026-03-16 10:00", {"Slack": "2026-03-13 09:00"}))

    def test_ask_of_the_missed_days_shows_an_action_that_had_no_date(self):
        self.brief(0, PRICES, gaps=["Slack: the search failed"])
        self.mark("price-list", "done")
        self.assertEqual(self.brief(1, dict(PRICES, asked_on="2026-03-15"), caught_up=["Slack"])[0], ["Send Ravi the prices"])

    def test_end_of_the_page_names_each_action_of_the_last_page_that_is_gone(self):
        moved = dict(PRICES, stage="waiting", state="Ravi answers", next_step="Ask on Thursday.")
        moved = {key: moved[key] for key in ("task_id", "label", "title", "stage", "state", "next_step", "source_url", "source_name")}
        self.brief(0, PLAN, PRICES)
        self.assertNotIn("On your last page", self.brief(1, dict(PLAN, title="Answer Asha"), work=[moved])[1])
        page = self.brief(1, dict(PLAN, task_id="asha-plan"), hours=2)[1]
        self.assertIn("On your last page, but not on this one: 1</summary>", page)
        self.assertIn('<p class="marked">Send Ravi the prices <a class="src" href="https://example.com/price-list"', page)
        page = self.brief(2)[1]
        self.assertIn("On your last page, but not on this one: 1</summary>", page)
        self.assertIn('<p class="marked">Reply to Asha on the plan <a', page)
        self.mark("asha-plan", "open")
        self.assertEqual(self.brief(3)[0], ["Reply to Asha on the plan"])

    def test_action_with_the_title_of_another_one_does_not_hide_it(self):
        web, api = (action(name, "Review Ravi's PR", "review", source_url="https://example.com/{}/pr".format(name)) for name in ("web", "api"))
        monday, friday = (action("weekly-report-2026-03-" + day, "Send the weekly report", "pick_up", source_url="https://example.com/report")
                          for day in ("13", "20"))
        ravi, tests = (dict(web, task_id=name) for name in ("ravi-pr", "web-tests"))
        for day, (old, new, gone) in enumerate((
                ([web, api], [api], "web"), ([web], [api], "web"), ([monday], [friday], "weekly-report-2026-03-13"),
                ([web, tests], [ravi], "web-tests"), ([web], [ravi], ""))):
            day *= 2
            with self.subTest([item["task_id"] for item in old + new]):
                self.brief(day, *old)
                page = self.brief(day + 1, *new)[1]
                self.assertEqual(re.findall(r'class="show-again" type="button" data-task="(.*?)"', page), [gone] if gone else [])

    def test_action_whose_snooze_is_over_does_not_stand_for_an_equal_one(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-18")
        self.brief(1, dict(PLAN, task_id="asha-plan", kind="pick_up"))
        titles, page, _ = self.brief(2, PLAN)
        self.assertEqual(titles, ["Reply to Asha on the plan"])
        self.assertIn("On your last page, but not on this one: 1", page)

    def test_id_that_the_agent_uses_for_another_pr_hides_nothing(self):
        web, api = (action("ravi-pr", "Review Ravi's PR", "review", source_url="https://github.com/shop/{}/pull/31".format(name)) for name in ("web", "api"))
        self.brief(0, web)
        for hours in (0, 2):
            titles, page, _ = self.brief(1, api, hours=hours)
            self.assertEqual((titles, "On your last page, but not on this one: 1" in page), (["Review Ravi's PR"], True))
            self.assertIn('href="https://github.com/shop/web/pull/31"', page)
        for day, item, state, until, note in ((2, web, "done", None, "as done"), (3, api, "snoozed", "2026-03-19", "to see later")):
            self.mark("ravi-pr", state, until)
            titles, page, _ = self.brief(day, item)
            self.assertEqual(titles, ["Review Ravi's PR"])
            self.assertIn("you marked this {}: Review Ravi's PR. It can be the same task.".format(note), page)

    def test_id_of_an_action_that_the_user_wants_to_see_on_the_work_of_another_pr_hides_nothing(self):
        self.brief(0, action("ravi-pr", "Review Ravi's PR", "review", source_url="https://github.com/shop/web/pull/31"))
        self.mark("ravi-pr", "snoozed", "2026-03-18")
        self.brief(1)
        page = self.brief(2, work=[work("ravi-pr", "Review Ravi's PR", source_url="https://github.com/shop/api/pull/12")])[1]
        self.assertIn("On your last page, but not on this one: 1", page)
        self.assertIn('href="https://github.com/shop/web/pull/31"', page)

    def test_end_of_the_page_names_work_that_is_gone_and_can_bring_it_back(self):
        search = work("search-index", "Move the search index")
        self.brief(0, PLAN, work=[search, work("image-cache", "Clean the image cache")])
        page = self.brief(1, PLAN, work=[work("image-cache", "Clean the image cache")])[1]
        self.assertIn("On your last page, but not on this one: 1</summary>", page)
        self.assertIn('<p class="marked">Move the search index <a class="src" href="https://example.com/search-index"', page)
        self.mark("search-index", "open")
        titles, page, told = self.brief(2, PLAN)
        self.assertEqual((titles, told[0]["show_now"]), (["Reply to Asha on the plan", "Move the search index"], "asked for again"))
        self.assertIn("The brief did not check this again. You asked for it on 17 Mar.</p><p>Write the last part.</p>", page)
        for day, item, count in ((3, dict(search, not_checked=True), 1), (4, search, 1), (5, search, 0)):
            titles, _, told = self.brief(day, PLAN, work=[item])
            self.assertEqual((titles, len(told)), (["Reply to Asha on the plan"], count))

    def test_end_of_the_page_names_the_item_that_has_the_pr_of_a_task_that_is_gone(self):
        self.brief(0, PLAN, work=[review("web", "web"), review("api", "api"), review("docs", "docs", "web")])
        page = self.brief(1, PLAN, work=[review("open-reviews", "web", "api", "jobs")])[1]
        self.assertIn("On your last page. Another item here has the same PR, ticket or meeting note: 2</summary>", page)
        self.assertRegex(page, r'<p class="marked">Get reviews of api <a class="src" href="https://example.com/api".*?</a> See: Get reviews of web and api and jobs\. <button')
        self.assertIn("On your last page, but not on this one: 1</summary>", page)
        self.assertIn('<p class="marked">Get reviews of docs and web <a class="src"', page)
        self.mark("api", "open")
        self.assertEqual(self.brief(2, PLAN)[2][0]["show_now"], "asked for again")

    def test_task_that_had_two_prs_is_in_another_item_only_when_that_has_both(self):
        for new, joined in ((review("open-reviews", "api", "jobs"), False), (review("open-reviews", "api", "web"), True)):
            self.brief(0, PLAN, work=[review("reviews", "web")])
            self.brief(1, PLAN, work=[review("reviews", "api")])
            page = self.brief(1, PLAN, work=[new], hours=2)[1]
            self.assertEqual("Another item here has the same PR, ticket or meeting note: 1" in page, joined)
            self.assertEqual("On your last page, but not on this one: 1" in page, not joined)

    def test_page_of_an_old_version_without_task_ids_is_not_compared(self):
        self.brief(0, PLAN, PRICES)
        old = json.loads(self.box.read("out/2026-03-16/brief.json"))
        old["todos"] = [{key: value for key, value in item.items() if key != "task_id"} for item in old["todos"]]
        self.box.write("out/2026-03-16/brief.json", json.dumps(old))
        self.assertNotIn("On your last page", self.brief(1)[1])
        for state in ("done", "open"):
            with self.assertRaises(marks.BadMark):
                marks.set_mark(self.box.path("out"), "2026-03-16", "", state)

    def test_each_later_page_of_the_day_names_what_an_earlier_one_lost(self):
        self.brief(0, PLAN)
        for hours in (2, 3):
            self.assertIn("On your last page, but not on this one: 1</summary>", self.brief(0, hours=hours)[1])
        self.mark("rollout-plan", "open")
        self.assertEqual(self.brief(1)[0], ["Reply to Asha on the plan"])

    def test_brief_that_cannot_be_read_does_not_end_a_snooze(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "snoozed", "2026-03-17")
        self.brief(1, PLAN)
        self.box.write("out/2026-03-17/brief.json", "{")
        self.assertEqual(self.brief(2)[0], ["Reply to Asha on the plan"])

    def test_long_snooze_is_kept_until_a_brief_shows_it(self):
        self.brief(0, PLAN, PRICES)
        self.mark("rollout-plan", "snoozed", "2026-06-20")
        self.assertIn("Snoozed until Sat 20 Jun: Reply to Asha on the plan.", self.brief(1, PRICES)[1])
        self.brief(95, PRICES)
        self.mark("price-list", "done", hours=48)
        self.assertEqual(self.brief(98)[0], ["Reply to Asha on the plan"])

    def test_second_brief_of_a_day_keeps_the_marks(self):
        self.brief(0, PLAN, PRICES)
        self.mark("rollout-plan", "done")
        self.mark("price-list", "snoozed", "2026-03-18")
        self.assertEqual(self.brief(0, PLAN, PRICES, hours=2)[0], [])
        self.assertEqual(self.brief(0, PLAN, PRICES, hours=4)[0], [])

    def test_tick_during_a_run_hides_nothing_and_shows_on_the_new_page(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done", hours=24.1)
        self.assertEqual(self.brief(1, PLAN)[0], ["Reply to Asha on the plan"])
        self.assertEqual(marks.on_page(self.box.path("out"), self.box.day()), {"rollout-plan": {"state": "done"}})

    def test_uncertain_match_stays_on_the_page_with_a_note(self):
        review = action("pr-7-review", "Review PR 7", "review", refs=["shop/web#7"])
        self.brief(0, review)
        self.mark("pr-7-review", "done")
        for other in (action("pr-7-review", "Deploy PR 7", "pick_up"), action("web-pr-7", "Look at PR 7 again", "review", refs=["shop/web#7"])):
            with self.subTest(other["title"]):
                titles, page, _ = self.brief(1, other)
                self.assertEqual(titles, [other["title"]])
                self.assertIn("On 16 Mar you marked this as done: Review PR 7. It can be the same task.", page)

    def test_other_action_on_the_same_pr_has_no_note(self):
        self.brief(0, action("pr-7-review", "Review PR 7", "review", refs=["shop/web#7"]))
        self.mark("pr-7-review", "done")
        titles, page, _ = self.brief(1, action("pr-7-deploy", "Deploy PR 7", "pick_up", refs=["shop/web#7"]))
        self.assertEqual(titles, ["Deploy PR 7"])
        self.assertNotIn("you marked this", page)

    def test_work_of_a_done_action_stays_in_my_work(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        waiting = {key: PLAN[key] for key in ("task_id", "label", "source_url", "source_name")}
        waiting.update(title="Rollout plan", stage="waiting", state="Asha: reads it", next_step="Ask on Thursday.")
        self.assertIn("Asha: reads it", self.brief(1, work=[waiting])[1])

    def test_marks_that_cannot_be_read_hide_nothing(self):
        self.brief(0, PLAN)
        self.box.write("out/.marks.json", "{")
        self.assertEqual(self.brief(1, PLAN)[0], ["Reply to Asha on the plan"])
        self.assertIn("marks could not be used", self.box.read("out/{}/run.log".format(self.box.day())))

    def test_done_action_is_forgotten_after_a_month(self):
        self.brief(0, PLAN)
        self.mark("rollout-plan", "done")
        self.assertEqual(len(self.brief(30, PRICES)[2]), 1)
        self.assertEqual(self.brief(31, PRICES)[2], [])

    def test_mark_that_is_not_valid_is_not_saved(self):
        self.brief(0, PLAN)
        for given in (("no-such-task", "done"), ("", "done"), ("rollout-plan", "later"), ("rollout-plan", "snoozed"),
                      ("rollout-plan", "snoozed", "2026-03-16"), ("rollout-plan", "snoozed", "soon")):
            with self.subTest(given), self.assertRaises(marks.BadMark):
                self.mark(*given)
        self.assertFalse(self.box.exists("out/.marks.json"))


if __name__ == "__main__":
    unittest.main()
