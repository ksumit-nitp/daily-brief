import datetime as dt
import json
import os
import pathlib
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bin"))
import render

DAY = dt.date(2026, 3, 16)


def todo(number, **extra):
    return dict({"label": "Checkout", "title": "Action {}".format(number), "body": "Asha waits.", "why_now": "Due today",
                 "source_url": "https://example.com/{}".format(number), "source_name": "Slack"}, **extra)


def event(start, end, title, can_plan=True):
    return {"start": start, "end": end, "title": title, "note": "", "can_plan": can_plan}


def brief(todos=(), events=(), **extra):
    return dict({"todos": list(todos), "day": {"calendar_connected": True, "events": list(events)}}, **extra)


def today(todos=(), events=(), now="09:30", scan=None, **extra):
    return render.render_today(brief(todos, events, **extra), now, DAY, scan or {})


def before_fold(html):
    return re.split('<details class="(?:more|over)', html)[0]


def titles(html):
    return re.findall(r"<h3>(.*?)</h3>", html)


def work(number, label="Checkout", stage="in_progress", **extra):
    return dict({"label": label, "title": "Work {}".format(number), "stage": stage, "state": "State {}".format(number),
                 "next_step": "Next", "source_url": "https://example.com/w{}".format(number), "source_name": "GitHub"}, **extra)


def projects(*items):
    return render.render_in_progress({"in_progress": list(items)})


def shown_meetings(html):
    return re.findall(r'<li class="event is-next"[^>]*><span class="when">.*?<span class="what">(.*?)</span>', html)


def groups(html):
    found = re.findall(r'<details class="more group"><summary>(.*?)<span class="count">(\d+)</span></summary>(.*?)</details>', html)
    return [(name, int(count), titles(rows)) for name, count, rows in found]


class TodayTest(unittest.TestCase):
    def test_three_actions_are_first_and_the_others_are_in_groups(self):
        kinds = ["follow_up", "pick_up", "reply", "pick_up", "reply", "follow_up", "review", "reply"]
        html = today([todo(n, kind=kind) for n, kind in enumerate(kinds, 1)])
        self.assertEqual(titles(before_fold(html)), ["Action 1", "Action 2", "Action 3"])
        self.assertEqual(re.findall(r'<span class="kind">(.*?)</span>', html), ["Follow up", "Pick up", "Reply and confirm"])
        self.assertEqual(groups(html), [("Reply and confirm", 2, ["Action 5", "Action 8"]), ("Review", 1, ["Action 7"]),
                                        ("Pick up", 1, ["Action 4"]), ("Follow up", 1, ["Action 6"])])

    def test_action_without_a_kind_is_not_lost(self):
        self.assertEqual(groups(today([todo(n, kind="dance") for n in range(1, 5)])), [("Other", 1, ["Action 4"])])

    def test_thirty_actions_show_and_the_others_are_not_lost(self):
        html = today([todo(n, kind="reply") for n in range(1, 34)])
        self.assertEqual(groups(html)[0][1], 27)
        self.assertIn('<details class="over"><summary>3 more after the first 30</summary>', html)
        self.assertEqual(len(titles(html)), 33)
        self.assertNotIn("more after", today([todo(n, kind="reply") for n in range(1, 31)]))

    def test_short_list_has_no_fold(self):
        self.assertNotIn("<details", today([todo(n) for n in range(1, 4)]))

    def test_waiting_since_uses_the_date_of_the_ask(self):
        self.assertIn("<span>Waiting since 5 Mar</span>", today([todo(1, asked_on="2026-03-05")]))
        self.assertIn("<span>Waiting since 17 Dec 2025</span>", today([todo(1, asked_on="2025-12-17")]))

    def test_no_waiting_line_for_an_ask_of_today_or_a_bad_date(self):
        for asked_on in (None, "", "2026-03-16", "2026-04-01", "Friday"):
            with self.subTest(asked_on):
                self.assertNotIn("Waiting since", today([todo(1, asked_on=asked_on)]))

    def test_window_and_failed_sources_come_before_the_actions(self):
        noon = int(dt.datetime(2026, 3, 13, 12, 0).timestamp())
        html = today([todo(1)], gaps=["Gmail search <failed>."], scan={"since": noon, "until": noon + 3 * 86400, "previous_end": noon - 86400})
        self.assertIn("Covers Fri 13 Mar, 12:00 PM to Mon 16 Mar, 12:00 PM", html)
        self.assertIn("Thu 12 Mar, 12:00 PM to Fri 13 Mar, 12:00 PM is not in this brief", html)
        self.assertIn("<strong>Not fully checked:</strong> Gmail search &lt;failed&gt;.", html)
        self.assertLess(html.index("Not fully checked"), html.index("<h2>Today</h2>"))

    def test_prompt_has_the_notes_and_the_supporting_links(self):
        note = {"meeting": "Team sync", "date": "2026-03-09", "file": "sync.txt"}
        html = today([todo(1, source_url=None, meeting_note=note, evidence=[{"name": "Doc", "url": "https://example.com/doc"}])])
        self.assertIn("Source: my notes of Team sync, Mon 9 Mar https://example.com/doc", html)

    def test_many_gaps_are_one_line_that_names_each_source(self):
        html = today([todo(1)], gaps=["Gmail: no access.", "Notion: 100 tasks <read>.", "GitHub: old PRs."])
        self.assertIn("<summary><strong>Not fully checked:</strong> Gmail, Notion, GitHub</summary>", html)
        self.assertIn("<p>Notion: 100 tasks &lt;read&gt;.</p>", html)

    def test_meetings_leave_out_personal_events(self):
        html = today([todo(1)], [event("10:00", "10:30", "Standup"), event("14:00", "15:00", "Lunch", can_plan=False)], looking_ahead="Quiet day.")
        self.assertIn("Standup", html)
        self.assertNotIn("Lunch", html)
        self.assertIn('<p class="ahead">Quiet day.</p>', html)

    def test_next_working_day_without_meetings_says_so(self):
        meetings = {"calendar_connected": True, "date": "2026-03-17", "events": [event("13:00", "14:00", "Lunch", can_plan=False)]}
        html = render.render_today({"todos": [todo(1)], "day": meetings}, "20:00", DAY, {})
        self.assertIn('<h4>Meetings, Tue 17 Mar</h4><p class="no-next">No meetings.</p>', html)

    def test_meetings_of_the_next_working_day_name_the_day(self):
        meetings = {"calendar_connected": True, "date": "2026-03-17", "events": [event("08:00", "08:30", "Standup"), event("11:00", "11:30", "Review")]}
        html = render.render_today({"todos": [todo(1)], "day": meetings}, "20:00", DAY, {})
        self.assertIn("<h4>Meetings, Tue 17 Mar</h4>", html)
        self.assertEqual(shown_meetings(html), ["Standup"])
        self.assertIn('data-day="2026-03-17"', html)
        self.assertIn('<p class="no-next" hidden>', html)

    def test_each_work_button_says_that_claude_does_it(self):
        html = today([todo(1, cta_label="Draft the reply"), todo(2), todo(3, cta_label="Ask Claude")]) + projects(work(1, cta_label="Fix the test"))
        labels = re.findall(r'<a class="(cta[ a-z]*)"[^>]*>(.*?)</a>', html)
        self.assertEqual(labels, [("cta", "Draft the reply with Claude"), ("cta", "Start with Claude"), ("cta", "Ask Claude"),
                                  ("cta soft", "Fix the test with Claude")])

    def test_next_meeting_has_its_plan_button(self):
        self.assertIn(">Plan meeting</a>", before_fold(today([todo(1)], [event("10:00", "10:30", "Standup")])))

    def test_reason_shows_and_is_escaped(self):
        self.assertIn('<p class="why"><span>Due &lt;b&gt; 5 PM</span></p>', today([todo(1, why_now="Due <b> 5 PM")]))

    def test_older_brief_without_a_reason_still_renders(self):
        item = todo(1)
        del item["why_now"]
        self.assertNotIn('class="why"', today([item]))

    def test_next_meeting_skips_past_and_personal_events(self):
        events = [event("09:00", "09:30", "Standup"), event("10:00", "10:30", "Focus", can_plan=False), event("11:00", "11:30", "Review")]
        self.assertEqual(shown_meetings(today([todo(1)], events)), ["Review"])

    def test_meeting_that_is_on_now_is_the_next_one(self):
        self.assertEqual(shown_meetings(today([todo(1)], [event("09:00", "10:00", "Standup")])), ["Standup"])

    def test_no_meeting_left(self):
        html = today([todo(1)], [event("09:00", "09:30", "Standup")])
        self.assertEqual(shown_meetings(html), [])
        self.assertIn('<p class="no-next">No more meetings today.</p>', html)

    def test_calendar_not_connected_does_not_say_that_the_day_is_free(self):
        html = render.render_today({"todos": [todo(1)], "day": {"calendar_connected": False, "events": []}}, "09:30", DAY, {})
        self.assertIn("Calendar is not connected.", html)
        self.assertNotIn("No more meetings", html)

    def test_empty_list_with_a_gap_does_not_say_that_nothing_waits(self):
        self.assertIn("Nothing needs you today", today([]))
        gmail = render.render_today({}, "09:30", DAY, {"since": 1773367200, "until": 1773626400, "dropped": {"Gmail": 1773280800}})
        for html in (today([], gaps=["Slack search failed."]), gmail):
            self.assertNotIn("Nothing needs you today", html)
            self.assertIn("not everything could be read", html)


class MyWorkTest(unittest.TestCase):
    def test_items_of_one_project_are_one_group(self):
        html = projects(work(1, "Search"), work(2, "Checkout"), work(3, "search "))
        self.assertEqual(html.count('<details class="project"'), 2)
        self.assertEqual(titles(html), ["Search", "Work 1", "Work 3", "Checkout", "Work 2"])

    def test_only_a_change_or_a_blocker_opens_a_project(self):
        html = projects(work(1, "A"), work(2, "B", changed="Ravi approved it"), work(3, "C", blocker="Tests fail"), work(4, "D", stage="blocked"))
        self.assertEqual(re.findall(r'<details class="project"( open)?><summary><h3>(\w)</h3>', html),
                         [("", "A"), (" open", "B"), (" open", "C"), (" open", "D")])
        self.assertIn('<p class="changed"><span>Changed</span>Ravi approved it</p>', html)
        self.assertIn('<p class="blocker"><span>Blocked by</span>Tests fail</p>', html)

    def test_failed_deploy_opens_its_project(self):
        deploy = {"contains_pr": "yes", "result": "failed", "version": "4c0a91f", "proof": "The tag is the commit", "url": "https://example.com/run"}
        self.assertIn('<details class="project" open>', projects(work(1, stage="ready", deploy=deploy)))
        self.assertNotIn('<details class="project" open>', projects(work(1, stage="ready", deploy=dict(deploy, contains_pr="unknown"))))

    def test_work_that_no_tool_could_open_says_so(self):
        self.assertIn("Not checked today, because its source could not be read.", projects(work(1, blocker="Asha is away", not_checked=True)))
        self.assertNotIn("Not checked today", projects(work(1, blocker="Asha is away")))

    def test_open_project_folds_what_did_not_change(self):
        html = projects(work(1), work(2, blocker="Tests fail"), work(3))
        self.assertEqual(titles(before_fold(html)), ["Checkout", "Work 2"])
        self.assertIn("<summary>2 more</summary>", html)
        self.assertEqual(titles(html), ["Checkout", "Work 2", "Work 1", "Work 3"])

    def test_folded_project_says_where_it_stands(self):
        self.assertIn('<span class="project-state">State 1</span>', projects(work(1)))
        self.assertIn('<span class="project-state">2 ready, 1 waiting</span>',
                      projects(work(1, stage="ready"), work(2, stage="waiting"), work(3, stage="ready")))

    def test_three_projects_are_open_and_blocked_ones_are_first(self):
        html = projects(*[work(n, "P{}".format(n), changed="New") for n in range(1, 5)], work(5, "P5", blocker="Tests fail"))
        self.assertEqual(re.findall(r'<details class="project" open><summary><h3>(\w+)</h3>', html), ["P1", "P2", "P5"])
        self.assertIn('<h3>P4</h3><span class="tag" data-tag="changed">Changed</span>', html)

    def test_open_project_shows_three_items_with_the_blocked_ones_first(self):
        html = projects(*[work(n, changed="New") for n in range(1, 6)], work(6, blocker="Tests fail"))
        self.assertEqual(titles(before_fold(html)), ["Checkout", "Work 6", "Work 1", "Work 2"])
        self.assertEqual(sorted(titles(html)), ["Checkout"] + ["Work {}".format(n) for n in range(1, 7)])

    def test_folded_projects_say_how_many_are_blocked(self):
        html = projects(*[work(n, "P{}".format(n)) for n in range(1, 10)], work(10, "P10", blocker="Tests fail"))
        self.assertIn("<summary>2 more projects, 1 blocked</summary>", html)

    def test_ninth_project_is_folded_and_not_lost(self):
        html = projects(*[work(n, "Project {}".format(n)) for n in range(1, 10)])
        self.assertNotIn("Work 9", before_fold(html))
        self.assertIn("<summary>1 more project</summary>", html)
        self.assertIn("Work 9", html)


class WhatChangedTest(unittest.TestCase):
    def test_update_says_why_it_matters(self):
        html = render.render_updates({"updates": [todo(1, why_it_matters="Your job <reads> it.")]})
        self.assertIn('<p class="matters"><span>Why it matters</span>Your job &lt;reads&gt; it.</p>', html)
        self.assertIn(">More info</a>", html)

    def test_updates_have_no_check_box(self):
        self.assertNotIn("checkbox", render.render_updates({"updates": [todo(1)]}) + projects(work(1)))


def footer(brief, **scan):
    return render.render_footer(brief, None, scan, [], pathlib.Path(ROOT), DAY)


class FooterTest(unittest.TestCase):
    def test_time_is_from_the_start_to_the_end_of_the_run(self):
        self.assertIn("Made by Claude Code in 10.7 min. Covers ", footer({}, since=0, until=1000, finished=1642))

    def test_footer_names_the_model_and_the_effort(self):
        html = footer({}, since=0, until=1000, finished=1060, model="claude-opus-5-6", effort="high")
        self.assertIn("Made by Claude Code with Opus 5.6, high effort, in 1.0 min.", html)

    def test_model_names(self):
        names = {"opus": "Opus", "claude-haiku-5-5-20261001": "Haiku 5.5", "claude-opus-5-6[1m]": "Opus 5.6", "claude-sonnet-5": "Sonnet 5"}
        self.assertEqual({name: render.model_name(name) for name in names}, names)

    def test_reviews_that_are_only_on_github_are_a_count(self):
        self.assertIn(">3 PRs</a> for your review only on GitHub", footer({"github_only_reviews": 3}))
        self.assertIn(">1 PR</a> for your review", footer({"github_only_reviews": 1}))
        self.assertNotIn("for your review", footer({}))

    def test_brief_without_an_end_time_shows_no_time(self):
        self.assertNotIn("Made by", footer({}, since=0, until=1000))


class SchemaTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "schema", "brief.schema.json"), encoding="utf-8") as source:
            self.sections = json.load(source)["properties"]

    def test_actions_have_no_limit_and_updates_have(self):
        self.assertNotIn("maxItems", self.sections["todos"])
        self.assertEqual(self.sections["updates"]["maxItems"], render.UPDATE_COUNT)

    def test_each_section_asks_for_its_reason_and_a_task_id(self):
        self.assertIn({"required": ["task_id", "why_now", "kind"]}, self.sections["todos"]["items"]["allOf"])
        self.assertIn({"required": ["task_id", "why_it_matters"]}, self.sections["updates"]["items"]["allOf"])
        self.assertIn("task_id", self.sections["in_progress"]["items"]["required"])

    def test_page_never_drops_a_link_that_the_schema_accepts(self):
        pattern = self.sections["in_progress"]["items"]["properties"]["source_url"]["pattern"]
        for url, is_link in (("https://example.com", True), ("https://example.com:8443/a?b=[c]#d", True), ("https://example.com?q=1", True),
                             ("https://", False), ("https:///a", False), ("https://[a", False), ("https://a[b/", False), ("http://example.com", False)):
            with self.subTest(url):
                self.assertEqual((bool(re.search(pattern, url)), bool(render.safe_url(url))), (is_link, is_link))

    def test_removed_sections_are_not_asked_for(self):
        self.assertFalse({"push_forward", "priorities"} & set(self.sections))


if __name__ == "__main__":
    unittest.main()
