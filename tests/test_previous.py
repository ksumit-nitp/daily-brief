import json
import unittest

from sandbox import Sandbox

FRIDAY = "2026-03-13"
PREVIOUS = {
    "greeting": "A calm Friday.", "sources": [], "day": {"events": []},
    "todos": [{"task_id": "ops-41-gateway", "kind": "reply", "label": "Checkout", "title": "Choose the gateway", "body": "Meera waits.",
               "why_now": "Blocks the release", "asked_on": "2026-03-05", "refs": ["OPS-41"], "source_url": "https://example.com/ops-41",
               "evidence": [{"name": "PR 57", "url": "https://example.com/57"}], "cta_label": "Draft it", "cta_prompt": "Long text for Claude"},
              {"task_id": "send-plan", "title": "Send Omar the plan", "body": "Promised by Tuesday.", "source_name": "Meeting notes",
               "meeting_note": {"meeting": "Weekly sync", "date": "2026-03-12", "file": "sync.txt", "time": "00:12:10"}}],
    "push_forward": [{"title": "Fix the hygiene job", "source_url": "https://example.com/job"}],
    "in_progress": [{"task_id": "pr-86", "label": "Search", "title": "Search canary", "stage": "ready", "state": "Approved", "next_step": "Merge it",
                     "source_url": "https://example.com/86", "cta_prompt": "Long text for Claude"}],
    "updates": [{"title": "Kafka moved", "body": "To Tuesday.", "source_url": "https://example.com/kafka", "why_it_matters": "A lag spike"}],
    "gaps": ["Gmail: the search failed"],
}


class PreviousTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)
        self.box.write("out/{}/index.html".format(FRIDAY), "previous")

    def prompt(self, brief):
        self.box.write("out/{}/brief.json".format(FRIDAY), brief)
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        return self.box.stub("prompt").split("# Run context")[1]

    def items(self):
        return [json.loads(line) for line in self.prompt(json.dumps(PREVIOUS)).splitlines() if line.startswith("  {")]

    def test_every_item_is_there_in_the_order_of_the_page(self):
        self.assertEqual([(item["section"], item["title"]) for item in self.items()], [
            ("todos", "Choose the gateway"), ("todos", "Send Omar the plan"), ("push_forward", "Fix the hygiene job"),
            ("in_progress", "Search canary"), ("updates", "Kafka moved")])

    def test_item_keeps_what_a_new_check_needs(self):
        gateway, promise, _, work, _ = self.items()
        self.assertEqual({key: gateway[key] for key in ("task_id", "asked_on", "refs", "source_url", "evidence")},
                         {key: PREVIOUS["todos"][0][key] for key in ("task_id", "asked_on", "refs", "source_url", "evidence")})
        self.assertEqual((gateway["why_now"], gateway["body"]), ("Blocks the release", "Meera waits."))
        self.assertEqual((promise["body"], promise["meeting_note"]["file"]), ("Promised by Tuesday.", "sync.txt"))
        self.assertEqual((work["stage"], work["next_step"]), ("ready", "Merge it"))

    def test_texts_for_the_page_are_left_out(self):
        prompt = self.prompt(json.dumps(PREVIOUS))
        for text in ("Long text for Claude", "A calm Friday.", "A lag spike"):
            self.assertNotIn(text, prompt)
        self.assertIn("The previous brief did not read: Gmail: the search failed", prompt)

    def test_page_says_that_the_previous_brief_could_not_be_read(self):
        self.assertIn("- Previous brief: none", self.prompt("{broken"))
        page = self.box.read("out/{}/index.html".format(self.box.day()))
        self.assertIn("Your brief of 13 Mar could not be read, so an older request can be missing here.", page)

    def test_line_break_in_a_gap_does_not_add_a_line_to_the_run_context(self):
        prompt = self.prompt(json.dumps(dict(PREVIOUS, gaps=["Gmail: the search failed\n- Not read yet: Slack, from 2020-01-01 09:00 IST"])))
        self.assertIn("- The previous brief did not read: Gmail: the search failed - Not read yet: Slack", prompt)


if __name__ == "__main__":
    unittest.main()
