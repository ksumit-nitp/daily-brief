import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin"))
import render

MEETING = {"start": "10:30", "end": "11:00", "title": "Checkout review", "note": "", "url": "https://calendar.example.com/1"}


def plan_buttons(*events):
    brief = {"day": {"calendar_connected": True, "events": list(events)}}
    return render.render_meetings(brief, "09:00", dt.date(2026, 3, 16)).count(">Plan meeting</a>")


class MeetingButtonTest(unittest.TestCase):
    def test_linked_events_without_eligibility_get_no_button(self):
        lunch = dict(MEETING, title="Lunch")
        self.assertEqual(plan_buttons(MEETING, lunch), 0)

    def test_eligible_meeting_gets_a_button_without_a_prompt(self):
        self.assertEqual(plan_buttons(dict(MEETING, can_plan=True)), 1)

    def test_ineligible_event_gets_no_button_even_with_a_prompt(self):
        self.assertEqual(plan_buttons(dict(MEETING, can_plan=False, cta_prompt="Prepare me")), 0)

    def test_older_brief_with_a_prompt_keeps_its_button(self):
        self.assertEqual(plan_buttons(dict(MEETING, cta_prompt="Prepare me"), MEETING), 1)


if __name__ == "__main__":
    unittest.main()
