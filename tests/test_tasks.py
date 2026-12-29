import json
import os
import re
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

    def test_one_id_in_more_sections_is_one_flag_with_all_places(self):
        plan = "post-freeze-merge-order"
        self.assertEqual(tasks.repeats({"todos": [item("Write the merge order", plan)], "in_progress": [item("Approved PRs wait for the freeze", plan)],
                                        "updates": [item("The freeze ends on Friday", "freeze-end-date"), item("Ravi asks for the merge order", plan)]}),
                         [("task " + plan, [("Today", "Write the merge order"), ("My work", "Approved PRs wait for the freeze"),
                                            ("What changed", "Ravi asks for the merge order")])])

    def test_dates_and_standards_in_a_title_are_not_tickets(self):
        words = "Plan Q1-2026 and H2-2026 with SHA-256, UTF-8 and FY-2026"
        self.assertEqual(self.keys(todos=[item(words, "a")], updates=[item(words, "b")]), [])

    def test_same_pr_in_two_sections_is_found_through_any_link(self):
        for other in (item("B", "b", GH + "Web-App/pull/310"), item("B", "b", refs=["Example/web-app#310"]),
                      item("B", "b", evidence=[{"name": "PR", "url": GH + "web-app/pull/310/files"}])):
            with self.subTest(other):
                self.assertEqual(self.keys(todos=[item("A", "a", refs=["example/web-app#310"])], in_progress=[other]), ["example/web-app#310"])

    def test_link_that_is_not_text_is_left_out(self):
        found = [{"name": "PR", "url": url} for url in ([GH + "web-app/pull/310"], {}, 7, None, GH + "web-app/pull/311")]
        self.assertEqual(tasks.links(item("A", "a", evidence=found)), found[-1:])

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

    def test_review_and_deploy_with_one_id_both_stay(self):
        pr = GH + "web-app/pull/57"
        html, _ = page(todos=[item("Review PR 57", "web-app-57", pr)], in_progress=[item("Deploy PR 57", "web-app-57", pr, next_step="Deploy it after the freeze")])
        self.assertIn("<h3>Review PR 57</h3>", html)
        self.assertIn("<h3>Deploy PR 57</h3>", html)
        self.assertIn("Deploy it after the freeze", html)
        self.assertEqual(re.findall(r"Possible repeat of .*?</p>", html),
                         ["Possible repeat of example/web-app#57 and task web-app-57: Review PR 57 in Today; Deploy PR 57 in My work</p>"])

    def test_item_without_evidence_is_not_shown_and_is_not_a_repeat(self):
        html, _ = page(todos=[item("No link", "same-task", None)], in_progress=[item("Good link", "same-task")])
        self.assertNotIn("No link", html)
        self.assertIn("Good link", html)
        self.assertNotIn("Possible repeat", html)


if __name__ == "__main__":
    unittest.main()
