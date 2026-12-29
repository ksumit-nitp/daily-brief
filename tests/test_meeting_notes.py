import json
import os
import sys
import unittest
import urllib.parse

from sandbox import REPO, Sandbox

sys.path.insert(0, os.path.join(REPO, "bin"))
import render

NOTE = {"meeting": "Checkout sync", "date": "2026-03-13", "time": "00:14:32", "file": "2026-03-13-checkout-sync.txt"}


def promise(**fields):
    return dict({"label": "Checkout", "title": "Send Meera the rollback timings", "body": "The paper waits for them.",
                 "source_name": "Meeting notes"}, **fields)


def page(*items):
    return render.render_in_progress({"in_progress": list(items)})


class EvidenceTest(unittest.TestCase):
    def test_promise_with_no_link_shows_its_meeting_and_time(self):
        html = page(promise(meeting_note=NOTE))
        self.assertIn("Send Meera the rollback timings", html)
        self.assertIn("Checkout sync, Fri 13 Mar, 00:14:32", html)
        self.assertIn('title="2026-03-13-checkout-sync.txt"', html)
        self.assertNotIn('<a class="src"', html)

    def test_summary_without_times_is_evidence_too(self):
        self.assertIn("Checkout sync, Fri 13 Mar<", page(promise(meeting_note={k: v for k, v in NOTE.items() if k != "time"})))

    def test_note_with_a_day_that_does_not_exist_is_evidence_too(self):
        self.assertIn("Checkout sync, 2026-02-30, 00:14:32", page(promise(meeting_note=dict(NOTE, date="2026-02-30"))))

    def test_item_with_no_evidence_is_dropped(self):
        for fields in ({}, {"source_url": "file:///notes.txt"}, {"source_url": "https://[notes"}, {"meeting_note": {}},
                       {"meeting_note": dict(NOTE, meeting="")}, {"meeting_note": dict(NOTE, file="")}, {"meeting_note": "Checkout sync"}):
            with self.subTest(fields):
                self.assertNotIn("Send Meera", page(promise(**fields)))

    def test_link_and_note_both_show(self):
        html = page(promise(source_url="https://example.com/ticket/1", source_name="Jira", meeting_note=NOTE))
        self.assertIn('href="https://example.com/ticket/1"', html)
        self.assertIn("Checkout sync, Fri 13 Mar, 00:14:32", html)

    def test_note_text_is_escaped(self):
        html = page(promise(meeting_note=dict(NOTE, meeting="<script>x</script>", file='"><b>')))
        self.assertNotIn("<script>", html)
        self.assertNotIn('"><b>', html)

    def test_claude_prompt_names_the_meeting(self):
        html = urllib.parse.unquote(page(promise(meeting_note=NOTE, cta_prompt="Draft my message to Meera")))
        self.assertIn("Draft my message to Meera. Source: my notes of Checkout sync, Fri 13 Mar, 00:14:32", html)

    def test_two_promises_of_one_meeting_have_their_own_check_box(self):
        first, second = promise(meeting_note=NOTE), promise(meeting_note=dict(NOTE, time="00:20:00"))
        self.assertNotEqual(render.item_key(first), render.item_key(second))

    def test_different_files_at_the_same_time_get_different_keys(self):
        first = promise(meeting_note=NOTE)
        second = promise(meeting_note=dict(NOTE, file="another-summary.txt"))
        self.assertNotEqual(render.item_key(first), render.item_key(second))

    def test_schema_needs_a_link_or_a_note(self):
        with open(os.path.join(REPO, "schema", "brief.schema.json"), encoding="utf-8") as source:
            schema = json.load(source)
        for part in (schema["definitions"]["item"], schema["properties"]["in_progress"]["items"]):
            self.assertEqual(part["anyOf"], [{"required": ["source_url"]}, {"required": ["meeting_note"]}])
            self.assertNotIn("source_url", part["required"])


class NotesFolderTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)
        self.folder = os.path.join(self.box.base, "my meetings")
        os.mkdir(self.folder)

    def arguments(self, places):
        self.box.write("config/profile.md", self.box.read("config/profile.md") + "- Meeting notes: {}\n".format(places))
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        return self.box.stub("args").splitlines()

    def test_claude_can_read_each_folder_in_the_profile(self):
        given = self.arguments("~/my meetings, Google Drive")
        self.assertEqual(given[given.index("--add-dir") + 1], self.folder)
        self.assertEqual(given.count("--add-dir"), 1)

    def test_missing_folder_is_logged_and_does_not_stop_the_run(self):
        self.assertNotIn("--add-dir", self.arguments("~/no-such-folder"))
        self.assertIn("no-such-folder does not exist", self.box.read("out/{}/run.log".format(self.box.day())))


if __name__ == "__main__":
    unittest.main()
