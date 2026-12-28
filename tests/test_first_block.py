import datetime as dt
import json
import os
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


def brief(todos, events=(), **extra):
    return dict({"todos": todos, "day": {"calendar_connected": True, "events": list(events)}}, **extra)


def first(todos, events=(), now="09:30", **extra):
    return render.render_first(brief(todos, events, **extra), now)


def shown_meetings(html):
    return re.findall(r'<div class="next-event"[^>]*(?<! hidden)><span class="when">.*?<strong>(.*?)</strong>', html)


class FirstBlockTest(unittest.TestCase):
    def test_three_actions_lead_and_the_rest_follow(self):
        items = [todo(n) for n in range(1, 6)]
        self.assertEqual(re.findall(r"Action \d(?=</h3>)", first(items)), ["Action 1", "Action 2", "Action 3"])
        self.assertEqual(re.findall(r"Action \d(?=</h3>)", render.render_more_todos(brief(items))), ["Action 4", "Action 5"])

    def test_short_list_has_no_second_block(self):
        self.assertEqual(render.render_more_todos(brief([todo(1)])), "")

    def test_reason_shows_and_is_escaped(self):
        self.assertIn('<p class="why">Due &lt;b&gt; 5 PM</p>', first([todo(1, why_now="Due <b> 5 PM")]))

    def test_older_brief_without_a_reason_still_renders(self):
        item = todo(1)
        del item["why_now"]
        self.assertNotIn('class="why"', first([item]))

    def test_next_meeting_skips_past_and_personal_events(self):
        events = [event("09:00", "09:30", "Standup"), event("10:00", "10:30", "Focus", can_plan=False), event("11:00", "11:30", "Review")]
        self.assertEqual(shown_meetings(first([todo(1)], events)), ["Review"])

    def test_meeting_that_is_on_now_is_the_next_one(self):
        self.assertEqual(shown_meetings(first([todo(1)], [event("09:00", "10:00", "Standup")])), ["Standup"])

    def test_no_meeting_left(self):
        html = first([todo(1)], [event("09:00", "09:30", "Standup")])
        self.assertEqual(shown_meetings(html), [])
        self.assertIn('<p class="no-next">No more meetings today.</p>', html)

    def test_calendar_not_connected_does_not_say_that_the_day_is_free(self):
        html = render.render_first({"todos": [todo(1)], "day": {"calendar_connected": False, "events": []}}, "09:30")
        self.assertIn("Calendar is not connected.", html)
        self.assertNotIn("No more meetings", html)

    def test_empty_list_with_a_gap_does_not_say_that_nothing_waits(self):
        self.assertIn("Nothing needs you today", first([]))
        html = first([], gaps=["Slack search failed."])
        self.assertNotIn("Nothing needs you today", html)
        self.assertIn("some sources could not be read", html)

    def test_schema_asks_for_a_reason_on_each_todo(self):
        with open(os.path.join(ROOT, "schema", "brief.schema.json"), encoding="utf-8") as source:
            schema = json.load(source)
        needed = [part.get("required", []) for part in schema["properties"]["todos"]["items"]["allOf"]]
        self.assertIn(["why_now"], needed)
        self.assertEqual(schema["properties"]["todos"]["maxItems"], 10)
        self.assertNotIn("allOf", schema["properties"]["updates"]["items"])


if __name__ == "__main__":
    unittest.main()
