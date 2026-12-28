import json
import os
import subprocess
import sys
import tempfile
import unittest

from sandbox import REPO

sys.path.insert(0, os.path.join(REPO, "bin"))
import tasks

GH = "https://github.com/example/"
NOTE = {"meeting": "Team sync", "date": "2026-03-09", "time": "00:14:32", "file": "2026-03-09-team-sync.txt"}


def item(title, task_id=None, url="https://chat.example.com/1", **extra):
    found = {"label": "Images", "title": title, "body": "Text", "why_now": "Today", "stage": "waiting", "state": "Waiting",
             "next_step": "Next", "source_url": url, "source_name": "Slack"}
    if task_id:
        found["task_id"] = task_id
    return dict(found, **extra)


def names(sections):
    return {name: [entry["title"] for entry in entries] for name, entries in sections.items() if entries}


def page(**sections):
    with tempfile.TemporaryDirectory() as folder:
        source = os.path.join(folder, "brief.json")
        with open(source, "w", encoding="utf-8") as out:
            json.dump(dict({"day": {"calendar_connected": False, "events": []}}, **sections), out)
        script = "import render, sys; render.fetch_painting = lambda *a: False; render.main()"
        done = subprocess.run([sys.executable, "-c", script, source, folder, "--day", "2026-03-16"],
                              env=dict(os.environ, PYTHONPATH=os.path.join(REPO, "bin")), check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        with open(os.path.join(folder, "index.html"), encoding="utf-8") as html:
            return html.read(), done.stderr


class OnePlaceTest(unittest.TestCase):
    def test_gateway_decision_stays_in_today_with_all_its_links(self):
        decision = item("Choose the gateway option for Nina", "ops-41-choose-gateway")
        waiting = item("Merge PR 57 after the gateway", "ops-41-choose-gateway", GH + "image-service/pull/57", source_name="GitHub",
                       evidence=[{"name": "OPS-41", "url": "https://tracker.example.com/browse/OPS-41"}])
        found, _ = tasks.one_place({"todos": [decision], "in_progress": [waiting]})
        self.assertEqual(names(found), {"todos": ["Choose the gateway option for Nina"]})
        self.assertEqual([link["url"] for link in tasks.links(found["todos"][0])],
                         [GH + "image-service/pull/57", "https://tracker.example.com/browse/OPS-41"])

    def test_merge_order_after_the_freeze_is_listed_once(self):
        plan = "post-freeze-merge-order"
        found, _ = tasks.one_place({"todos": [item("Write the merge order", plan)], "in_progress": [item("Approved PRs wait for the freeze", plan)],
                                 "updates": [item("The freeze ends on Friday", "freeze-end-date"), item("Ravi asks for the merge order", plan)]})
        self.assertEqual(names(found), {"todos": ["Write the merge order"], "updates": ["The freeze ends on Friday"]})

    def test_meeting_promise_stays_an_action_with_its_evidence(self):
        promise = item("Fix the usage report", "usage-report-fix")
        note = item("Usage report", "usage-report-fix", None, meeting_note=NOTE)
        found, _ = tasks.one_place({"todos": [promise], "in_progress": [note]})
        self.assertEqual(names(found), {"todos": ["Fix the usage report"]})
        self.assertEqual(found["todos"][0]["meeting_note"], NOTE)

    def test_merged_pr_keeps_its_deploy_state_as_an_action(self):
        deploy = {"contains_pr": "unknown", "result": "succeeded", "url": GH + "jobs/actions/runs/9"}
        html, _ = page(todos=[item("Confirm the release", "jobs-12-live")], in_progress=[item("Jobs 12", "jobs-12-live", deploy=deploy)])
        self.assertIn(">Deploy unknown</span>", html)
        self.assertIn('href="https://github.com/example/jobs/actions/runs/9"', html)

    def test_joined_action_keeps_the_first_ask_date_and_both_deploy_links(self):
        runs = [{"contains_pr": "unknown", "result": "unknown", "url": GH + "jobs/actions/runs/{}".format(n)} for n in (8, 9)]
        found, _ = tasks.one_place({"todos": [item("A", "same", asked_on="2026-03-13", deploy=runs[0])],
                                    "in_progress": [item("B", "same", asked_on="2026-03-05", deploy=runs[1])]})
        self.assertEqual(found["todos"][0]["asked_on"], "2026-03-05")
        self.assertEqual(found["todos"][0]["deploy"], runs[0])
        self.assertIn(runs[1]["url"], [link["url"] for link in tasks.links(found["todos"][0])])

    def test_two_actions_are_never_hidden_even_with_the_same_id(self):
        found, _ = tasks.one_place({"todos": [item("Ask Meera", "launch-text"), item("Fix the test", "launch-text")]})
        self.assertEqual(names(found), {"todos": ["Ask Meera", "Fix the test"]})

    def test_items_without_an_id_stay(self):
        self.assertEqual(names(tasks.one_place({"todos": [item("A")], "in_progress": [item("A")]})[0]), {"todos": ["A"], "in_progress": ["A"]})

    def test_input_is_not_changed(self):
        first = item("A", "same-task")
        tasks.one_place({"todos": [first], "updates": [item("B", "same-task", "https://chat.example.com/2")]})
        self.assertNotIn("evidence", first)


class RepeatsTest(unittest.TestCase):
    def keys(self, **sections):
        return [key for key, _ in tasks.repeats(sections)]

    def test_gateway_decision_with_two_ids_is_flagged(self):
        decision = item("Choose the gateway option for Nina", "choose-gateway", refs=["OPS-41"])
        waiting = item("PR 57 waits", "merge-image-service", GH + "image-service/pull/57", refs=["OPS-41"])
        self.assertEqual(self.keys(todos=[decision], in_progress=[waiting]), ["OPS-41"])

    def test_merge_order_with_two_ids_is_flagged(self):
        pulls = [{"name": "PR", "url": GH + "{}/pull/{}".format(repo, n)} for repo, n in (("web-app", 11), ("jobs", 12))]
        self.assertEqual(self.keys(todos=[item("Write the merge order", "merge-order", evidence=pulls)],
                                   in_progress=[item("Merge jobs 12", "jobs-12", GH + "jobs/pull/12")]), ["example/jobs#12"])

    def test_meeting_promise_with_two_ids_is_flagged(self):
        self.assertEqual(self.keys(todos=[item("Fix the usage report", "report-fix", None, meeting_note=NOTE)],
                                   in_progress=[item("Usage report", "report-work", None, meeting_note=NOTE)]), ["2026-03-09-team-sync.txt 00:14:32"])

    def test_dates_and_standards_in_a_title_are_not_tickets(self):
        words = "Plan Q1-2026 and H2-2026 with SHA-256, UTF-8 and FY-2026"
        self.assertEqual(self.keys(todos=[item(words, "a")], updates=[item(words, "b")]), [])

    def test_same_pr_in_two_sections_is_found_through_any_link(self):
        for other in (item("B", "b", GH + "Web-App/pull/310"), item("B", "b", refs=["Example/web-app#310"]),
                      item("B", "b", evidence=[{"name": "PR", "url": GH + "web-app/pull/310/files"}])):
            with self.subTest(other):
                self.assertEqual(self.keys(todos=[item("A", "a", refs=["example/web-app#310"])], in_progress=[other]), ["example/web-app#310"])

    def test_same_ticket_is_found_in_a_title_a_ref_and_a_tracker_link(self):
        for other in (item("Close OPS-41", "b"), item("B", "b", refs=["OPS-41"]), item("B", "b", "https://tracker.example.com/browse/OPS-41")):
            with self.subTest(other):
                self.assertEqual(self.keys(todos=[item("Decide OPS-41", "a")], updates=[other]), ["OPS-41"])

    def test_same_number_in_another_repo_or_tracker_is_not_a_repeat(self):
        self.assertEqual(self.keys(todos=[item("PAY-12", "a", GH + "web-app/pull/7")], in_progress=[item("OPS-12", "b", GH + "jobs/pull/7")]), [])

    def test_two_actions_on_one_pr_in_one_section_are_not_a_repeat(self):
        pr = GH + "mobile-app/pull/64"
        self.assertEqual(self.keys(todos=[item("Ask Meera", "a", pr), item("Fix the test", "b", pr)]), [])

    def test_repeated_task_is_found_across_sections_and_inside_one(self):
        self.assertEqual(self.keys(todos=[item("A", "Same-Task")], updates=[item("B", "same-task")]), ["task same-task"])
        self.assertEqual(self.keys(todos=[item("A", "same-task"), item("B", "same-task")]), ["task same-task"])


class RepeatPageTest(unittest.TestCase):
    def test_page_and_log_name_a_possible_repeat_and_keep_both(self):
        pr = GH + "mobile-app/pull/64"
        html, log = page(todos=[item("Ask Meera <now>", "ask-meera", pr)], in_progress=[item("Fix the test", "fix-test", pr)])
        self.assertIn("Possible repeat of example/mobile-app#64: Ask Meera &lt;now&gt; in Today; Fix the test in My work", html)
        self.assertIn("possible repeat of example/mobile-app#64", log)
        self.assertIn("<h3>Fix the test</h3>", html)

    def test_page_shows_a_merged_task_once(self):
        html, log = page(todos=[item("Choose the gateway", "gateway")], in_progress=[item("Wait for the gateway", "gateway", GH + "image-service/pull/57", blocker="Nina & OPS-41")])
        self.assertNotIn("<h3>Wait for the gateway</h3>", html)
        self.assertIn("Joined with Choose the gateway: Wait for the gateway (from My work). Blocked by: Nina &amp; OPS-41", html)
        self.assertIn('href="https://github.com/example/image-service/pull/57"', html)
        self.assertNotIn("Possible repeat", html)
        self.assertIn("possible repeat of task gateway", log)

    def test_item_without_evidence_does_not_replace_a_good_one(self):
        html, _ = page(todos=[item("No link", "same-task", None)], in_progress=[item("Good link", "same-task")])
        self.assertNotIn("No link", html)
        self.assertIn("Good link", html)


if __name__ == "__main__":
    unittest.main()
