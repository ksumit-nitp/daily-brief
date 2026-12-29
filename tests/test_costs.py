import json
import unittest

from sandbox import Sandbox


class CostsTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)
        self.folder = "out/{}/".format(self.box.day())

    def add_day(self, day, items, cost, scan=None, log=""):
        self.box.write("out/{}/brief.json".format(day), json.dumps({"todos": [{}] * items, "in_progress": [], "updates": []}))
        self.box.write("out/{}/run.json".format(day), json.dumps({"total_cost_usd": cost}))
        self.box.write("out/{}/scan.json".format(day), json.dumps(scan or {}))
        self.box.write("out/{}/run.log".format(day), log)

    def costs(self):
        return self.box.run("daily-brief", "costs").stdout

    def test_quiet_and_crowded_days_have_their_own_average(self):
        for number, (items, cost) in enumerate([(8, 2), (10, 4), (30, 9), (40, 11)]):
            self.add_day("2026-03-0{}".format(number + 2), items, cost, {"until": 0, "finished": 60 * items})
        shown = self.costs()
        self.assertIn("Quiet days, 20 items or fewer: $3.00 and 9.0 min on average (2 days)", shown)
        self.assertIn("Crowded days, more than 20 items: $10.00 and 35.0 min on average (2 days)", shown)

    def test_few_days_have_one_average(self):
        self.add_day("2026-03-02", 60, 12)
        self.assertIn("All days: $12.00 on average (1 day)", self.costs())

    def test_day_with_odd_files_does_not_hide_the_others(self):
        self.add_day("2026-03-02", 5, 2)
        for number, (name, text) in enumerate([("scan.json", "[1]"), ("scan.json", '{"finished": 5}'), ("run.json", "null"), ("brief.json", "[1]")]):
            day = "2026-03-0{}".format(number + 3)
            self.add_day(day, 5, 4)
            self.box.write("out/{}/{}".format(day, name), text)
        self.add_day("2026-13-45", 5, 4)
        self.assertRegex(self.costs(), r"Mon 02 Mar 2026 +5 +5 +- +\$2\.00")

    def test_time_of_an_older_brief_comes_from_its_log(self):
        self.add_day("2026-03-02", 5, 2, log="23:50:00 Attempt 1: model=opus\n23:58:00 Attempt 1: model=opus\n00:05:30 Brief ready: x\n")
        self.assertRegex(self.costs(), r"Mon 02 Mar 2026 +5 +5 +7\.5 +\$2\.00")

    def test_day_without_a_cost_is_left_out(self):
        self.add_day("2026-03-02", 5, None)
        self.assertIn("There is no brief with a cost yet", self.costs())

    def test_failed_attempt_is_part_of_the_cost(self):
        self.box.result(self.box.sample(), total_cost_usd=1.5)
        first_fails = """if [ "$(grep -c . "$STUB_DIR/runs")" = 1 ]; then echo '{"result": "no brief", "total_cost_usd": 2}'; exit 0; fi"""
        self.assertEqual(self.box.run("run-brief", CLAUDE_HOOK=first_fails, BRIEF_ATTEMPTS="2").returncode, 0)
        self.assertIn("in 0.0 min, for about $3.50. Covers ", self.box.read(self.folder + "index.html"))
        self.assertIn("$3.50", self.costs())


if __name__ == "__main__":
    unittest.main()
