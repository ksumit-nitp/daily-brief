import json
import os
import re
import subprocess
import time
import unittest

from sandbox import DAY, MONDAY, Sandbox


def stamp(epoch):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(epoch))


class RunStateTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)

    def window_start(self):
        line = next(line for line in self.box.stub("prompt").splitlines() if line.startswith("- Scan window starts:"))
        return line.split(": ", 1)[1][:16]

    def info(self):
        return self.box.run("daily-brief", "info").stdout

    def test_next_scan_starts_when_the_last_published_scan_ended(self):
        first = self.box.now
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        self.box.now += DAY
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        self.assertEqual(self.window_start(), stamp(first))

    def test_failed_render_does_not_move_the_checkpoint(self):
        first = self.box.now
        self.box.run("run-brief")
        template = self.box.read("template/brief.html")
        self.box.now += DAY
        self.box.write("template/brief.html", "$no_such_field")
        self.assertEqual(self.box.run("run-brief").returncode, 1)
        self.box.write("template/brief.html", template)
        self.box.now += DAY
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        self.assertEqual(self.window_start(), stamp(first))

    def test_long_gap_reads_the_whole_lookback_and_says_what_is_missing(self):
        self.box.run("run-brief")
        self.box.now += 21 * DAY
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        self.assertEqual(self.window_start(), stamp(self.box.now - 14 * DAY))
        page = self.box.read("out/{}/index.html".format(self.box.day()))
        self.assertIn("is not in this brief", page)

    def brief_of_day(self, days, *args, **fields):
        """Make the brief of a later day. Return what the agent was told to read again, and the page."""
        self.box.now = MONDAY + days * DAY
        self.box.result(dict(self.box.sample(), **fields))
        self.assertEqual(self.box.run("run-brief", "--force", *args).returncode, 0)
        return (re.findall(r"^- Not read yet: (.+ \d\d:\d\d)", self.box.stub("prompt"), re.M),
                self.box.read("out/{}/index.html".format(self.box.day())))

    def test_failed_source_is_read_again_from_the_first_missed_time(self):
        failed = ["Gmail: the search failed"]
        told, page = self.brief_of_day(0, gaps=failed)
        self.assertEqual(told, [])
        self.assertNotIn("Not fully read since", page)
        told, page = self.brief_of_day(1, gaps=failed)
        self.assertEqual(told, ["Gmail, from 2026-03-13 09:00"])
        self.assertIn("Gmail: the search failed. Not fully read since Fri 13 Mar, 9:00 AM.", page)
        self.box.now = MONDAY + 2 * DAY
        self.assertEqual(self.box.run("run-brief", CLAUDE_EXIT="1").returncode, 1)
        told, page = self.brief_of_day(3, caught_up=["gmail"])
        self.assertEqual(told, ["Gmail, from 2026-03-13 09:00"])
        self.assertNotIn("Gmail: ", page)
        self.assertEqual(self.brief_of_day(4)[0], [])

    def missing(self):
        """What the agent was told about each source that is not read yet: {source: the words of the earlier briefs}."""
        lines = re.findall(r"^- Not read yet: (.+?), from \S+ \S+ \S+?(?:\. Missing: (.+))?$", self.box.stub("prompt"), re.M)
        return {name: json.loads(words) if words else None for name, words in lines}

    def test_next_brief_is_told_which_part_of_a_source_is_missing(self):
        messages = "the messages of 13 March before 08:00 were not read"
        self.brief_of_day(0, gaps=["Slack: " + messages, "Gmail: the search failed"])
        self.brief_of_day(1, gaps=["slack: yesterday's messages were not read"] * 2, caught_up=["Gmail"])
        self.assertEqual(self.missing(), {"Slack": ["2026-03-16: " + messages], "Gmail": ["2026-03-16: the search failed"]})
        self.brief_of_day(2, gaps=["Slack: yesterday's messages were not read"])
        self.assertEqual(self.missing(), {"Slack": ["2026-03-16: " + messages, "2026-03-17: yesterday's messages were not read"]})
        self.brief_of_day(3, caught_up=["Slack"])
        self.assertEqual(self.missing()["Slack"][2:], ["2026-03-18: yesterday's messages were not read"])
        self.brief_of_day(4)
        self.assertEqual(self.missing(), {})

    def test_source_is_read_as_a_whole_after_a_brief_that_did_not_say_what_is_missing(self):
        self.brief_of_day(0, gaps=["Slack: one channel was not read", "Gmail: the search failed"])
        path = "out/{}/scan.json".format(self.box.day())
        scan = json.loads(self.box.read(path))
        self.box.write(path, json.dumps(dict(scan, missing={"Slack": scan["missing"]["Slack"]})))
        self.brief_of_day(1, gaps=["Gmail: the search failed"])
        self.assertEqual(self.missing(), {"Slack": ["2026-03-16: one channel was not read"], "Gmail": None})
        for day in (2, 3):
            self.brief_of_day(day, gaps=["Slack: another channel was not read", "Gmail: the search failed"])
            self.assertEqual(self.missing(), {"Slack": None, "Gmail": None})

    def test_missing_part_of_a_day_that_is_too_old_is_not_asked_for(self):
        for day in (0, 10, 15, 16):
            self.brief_of_day(day, gaps=["Gmail: the search failed"])
        self.assertEqual(self.missing(), {"Gmail": ["2026-03-26: the search failed", "2026-03-31: the search failed"]})
        self.box.now += DAY
        self.box.run("run-brief", BRIEF_MAX_LOOKBACK_DAYS="30")
        self.assertEqual([words[:10] for words in self.missing()["Gmail"]], ["2026-03-16", "2026-03-26", "2026-03-31", "2026-04-01"])

    def test_line_break_in_a_gap_does_not_add_a_line_to_the_run_context(self):
        self.brief_of_day(0, gaps=["Gmail: the search failed\n- Not read yet: Slack, from 2020-01-01 09:00 IST"])
        self.brief_of_day(1)
        self.assertEqual(self.missing(), {"Gmail": ["2026-03-16: the search failed - Not read yet: Slack, from 2020-01-01 09:00 IST"]})

    def test_source_stays_unread_until_a_brief_confirms_it(self):
        self.brief_of_day(0, gaps=["Slack DMs: the search failed", "Notion: 500 of 700 rows read"])
        told, page = self.brief_of_day(1, todos=[], gaps=["Notion: 500 of 700 rows read"], caught_up=["Notion"])
        self.assertEqual(len(told), 2)
        self.assertIn("Slack DMs: not confirmed as read since Fri 13 Mar, 9:00 AM.", page)
        self.assertNotIn("Nothing needs you today", page)
        self.assertEqual(sorted(self.brief_of_day(2)[0]), ["Notion, from 2026-03-13 09:00", "Slack DMs, from 2026-03-13 09:00"])

    def test_page_names_the_days_of_a_source_that_became_too_old(self):
        failed = ["Gmail: the search failed"]
        self.brief_of_day(0, gaps=failed)
        self.brief_of_day(10, gaps=failed)
        told, page = self.brief_of_day(15, caught_up=["Gmail"])
        self.assertEqual(told, ["Gmail, from 2026-03-17 10:00"])
        self.assertIn("Gmail: Fri 13 Mar, 9:00 AM to Tue 17 Mar, 10:00 AM is not in any brief.", page)
        self.assertNotIn("is not in any brief", self.brief_of_day(16)[1])

    def test_since_option_also_applies_to_a_source_that_was_not_read(self):
        self.brief_of_day(0, gaps=["Gmail: the search failed"])
        told, page = self.brief_of_day(20, "--since", "2026-03-10 09:00", caught_up=["Gmail"])
        self.assertEqual(told, ["Gmail, from 2026-03-10 09:00"])
        self.assertNotIn("is not in any brief", page)

    def test_source_that_the_profile_no_longer_names_is_named_once_and_forgotten(self):
        self.tools("Slack, Gmail, Google Drive", notes="Google Drive")
        self.brief_of_day(0, gaps=["Gmail: the search failed", "Slack DMs: the search failed", "Meeting notes: the folder is missing"])
        self.tools("Slack, Google Drive")
        told, page = self.brief_of_day(1)[:2]
        self.assertEqual(told, ["Slack DMs, from 2026-03-13 09:00"])
        for name in ("Gmail", "Meeting notes"):
            self.assertIn(name + ": not read since Fri 13 Mar, 9:00 AM. Your profile does not name it any more.", page)
        self.assertNotIn("does not name it any more", self.brief_of_day(2)[1])

    def test_failed_meeting_notes_are_kept_when_the_profile_does_not_say_where_they_are(self):
        self.tools("Slack, Google Calendar")
        self.brief_of_day(0, gaps=["Meeting notes: the read failed"])
        self.assertEqual(self.brief_of_day(1)[0], ["Meeting notes, from 2026-03-13 09:00"])

    def test_failed_source_is_kept_when_the_last_brief_did_not_know_the_tools(self):
        self.brief_of_day(0, gaps=["Gmail: the search failed"])
        self.tools("Slack, Google Workspace")
        self.assertEqual(self.brief_of_day(1)[0], ["Gmail, from 2026-03-13 09:00"])

    def tools(self, names, notes=""):
        profile = re.sub(r"^- (Tools|Meeting notes):.*\n", "", self.box.read("config/profile.md"), flags=re.M)
        self.box.write("config/profile.md", profile + "- Tools: {}\n".format(names) + ("- Meeting notes: {}\n".format(notes) if notes else ""))

    def test_place_that_was_not_read_is_read_again_without_the_rest_of_its_tool(self):
        self.tools("Slack, Notion")
        names = ["Slack checkout-prs channel", "Slack gmail-migration channel", "Github-alerts channel", "Meetings database"]
        page = self.brief_of_day(0, gaps=[name + ": the read failed" for name in names])[1]
        self.assertIn("Slack checkout-prs channel: the read failed", page)
        self.assertEqual(self.brief_of_day(1)[0], [name + ", from 2026-03-13 09:00" for name in names])

    def test_place_starts_at_the_first_missed_time_of_its_tool(self):
        self.tools("Slack, GitHub")
        for name, start in (("Slack checkout-prs channel", "2026-03-13 09:00"), ("Checkout-prs channel", "2026-03-13 09:00"), ("GitHub checks", "2026-03-16 10:00")):
            with self.subTest(name):
                self.brief_of_day(0, gaps=["Slack: the search failed"])
                self.brief_of_day(1, gaps=[name + ": the read failed"], caught_up=["Slack"])
                self.assertEqual(self.brief_of_day(2)[0], ["{}, from {}".format(name, start)])

    def test_tool_that_the_user_takes_out_of_the_profile_is_forgotten(self):
        self.tools("Slack, Jira")
        self.brief_of_day(0, gaps=["Jira: the connector failed", "Jira checkout board: the read failed", "Slack jira-alerts channel: the read failed"])
        self.tools("Slack")
        self.assertEqual(self.brief_of_day(1)[0], ["Slack jira-alerts channel, from 2026-03-13 09:00"])

    def test_failed_place_is_kept_when_the_profile_names_its_tool_in_another_way(self):
        gap = "GitHub web-app repo"
        for tools in ("Slack, GitHub Enterprise", "Slack; GitHub", "Slack, Gmail and GitHub", "GitHub (organisation: ExampleOrg)", "\n  - Slack\n  - GitHub"):
            with self.subTest(tools):
                self.tools(tools)
                self.brief_of_day(0, gaps=[gap + ": the read failed"])
                self.assertEqual(self.brief_of_day(1)[0], [gap + ", from 2026-03-13 09:00"])

    def test_failed_tool_is_kept_when_only_the_meeting_notes_still_name_it(self):
        self.tools("Slack, Google Drive, Notion")
        self.brief_of_day(0, gaps=["Google Drive: the search failed", "Notion: it is not connected"])
        self.tools("Slack", notes="Google Drive")
        self.assertEqual(self.brief_of_day(1)[0], ["Google Drive, from 2026-03-13 09:00"])

    def test_failed_source_is_kept_when_the_profile_names_only_its_family(self):
        for tools in ("Slack, Google Workspace", "Slack, Google Mail", "Slack, G Suite", "Google"):
            with self.subTest(tools):
                self.tools(tools)
                self.brief_of_day(0, gaps=["Gmail: the search failed", "Google Drive meetings folder: the read failed"])
                told = self.brief_of_day(1)[0]
                self.assertEqual(told, ["Gmail, from 2026-03-13 09:00", "Google Drive meetings folder, from 2026-03-13 09:00"])
                self.assertEqual(self.brief_of_day(2, caught_up=["Gmail"])[0], told)
                self.assertEqual(self.brief_of_day(3)[0], told[1:])

    def test_page_shows_the_scan_window(self):
        self.box.run("run-brief", "--since", "2026-03-12 14:05")
        page = self.box.read("out/{}/index.html".format(self.box.day()))
        self.assertIn("Covers Thu 12 Mar, 2:05 PM to Mon 16 Mar, 10:00 AM", page)

    def test_failed_refresh_keeps_the_published_brief(self):
        self.box.run("run-brief")
        folder = "out/{}/".format(self.box.day())
        files = ("index.html", "brief.json", "run.json", "scan.json")
        before = [self.box.read(folder + name) for name in files]
        os.remove(os.path.join(self.box.stubs, "result"))
        self.assertEqual(self.box.run("run-brief", "--force", CLAUDE_EXIT="1").returncode, 1)
        self.assertEqual([self.box.read(folder + name) for name in files], before)
        self.assertEqual(self.box.run("run-brief", "--render-only").returncode, 0)
        self.assertIn("the last refresh failed", self.info())

    def test_complete_brief_is_kept_when_claude_then_reports_an_error(self):
        self.box.result(self.box.sample(), is_error=True, errors=["Auto mode could not check some actions"])
        done = self.box.run("run-brief", CLAUDE_HOOK='cat "$STUB_DIR/result"; exit 1', BRIEF_ATTEMPTS="2")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.box.stub("runs"), "run\n")
        self.assertTrue(self.box.exists("out/{}/index.html".format(self.box.day())))

    def test_error_without_a_brief_uses_the_next_attempt(self):
        self.box.result(None, is_error=True, result="API error")
        done = self.box.run("run-brief", CLAUDE_HOOK='cat "$STUB_DIR/result"; exit 1', BRIEF_ATTEMPTS="2")
        self.assertEqual(done.returncode, 1)
        self.assertEqual(self.box.stub("runs"), "run\nrun\n")

    def test_failed_publish_restores_the_previous_brief(self):
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        folder = "out/{}/".format(self.box.day())
        old_brief = self.box.read(folder + "brief.json")
        os.unlink(self.box.path("out/latest"))
        os.mkdir(self.box.path("out/latest"))
        sample = self.box.sample()
        sample["greeting"] = "New brief"
        self.box.result(sample)
        self.assertEqual(self.box.run("run-brief", "--force").returncode, 1)
        self.assertEqual(self.box.read(folder + "brief.json"), old_brief)

    def test_result_without_all_sections_is_not_published(self):
        brief = self.box.sample()
        del brief["todos"]
        self.box.result(brief)
        self.assertEqual(self.box.run("run-brief").returncode, 1)
        self.assertFalse(self.box.exists("out/{}/index.html".format(self.box.day())))

    def test_render_publishes_a_brief_whose_render_failed(self):
        template = self.box.read("template/brief.html")
        self.box.write("template/brief.html", "$no_such_field")
        self.box.run("run-brief")
        self.box.write("template/brief.html", template)
        self.assertEqual(self.box.run("run-brief", "--render-only").returncode, 0)
        self.assertTrue(self.box.exists("out/{}/scan.json".format(self.box.day())))
        self.assertEqual(self.box.stub("runs"), "run\n")
        self.assertIn("ready. Run: daily-brief", self.info())

    def test_brief_from_an_older_version_is_a_checkpoint(self):
        old = "out/{}/".format(self.box.day(-3))
        self.box.write(old + "index.html", "old page")
        path = self.box.write(old + "brief.json", "{}")
        os.utime(path, (self.box.now - 3 * DAY, self.box.now - 3 * DAY))
        newer = self.box.write("out/{}/brief.json".format(self.box.day(-1)), "{}")
        os.utime(newer, (self.box.now - DAY, self.box.now - DAY))
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        self.assertEqual(self.window_start(), stamp(self.box.now - 3 * DAY))

    def test_popup_offers_retry_after_a_failed_start(self):
        self.assertEqual(self.box.run("ask", POPUP_ANSWER="Start now", CLAUDE_EXIT="1").returncode, 1)
        self.assertIn("failed", self.info())
        self.assertEqual(self.box.run("ask", POPUP_ANSWER="Retry").returncode, 0)
        self.assertIn("Retry", self.box.stub("popups"))
        self.assertTrue(self.box.exists("out/{}/index.html".format(self.box.day())))
        popups = self.box.stub("popups")
        self.box.run("ask", POPUP_ANSWER="Start now")
        self.assertEqual(self.box.stub("popups"), popups)

    def test_skip_ends_the_popups_for_the_day(self):
        self.box.run("ask", POPUP_ANSWER="Skip today")
        popups = self.box.stub("popups")
        self.box.run("ask", POPUP_ANSWER="Start now")
        self.assertEqual(self.box.stub("popups"), popups)
        self.assertEqual(self.box.stub("runs"), "")

    def test_lock_of_a_dead_run_does_not_block(self):
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.box.write("out/.keep", "")
        os.symlink(str(dead.pid), self.box.path("out/.lock"))
        self.box.write("out/.run-state", "{} running {}\n".format(self.box.day(), self.box.now))
        self.assertIn("failed", self.info())
        self.assertEqual(self.box.run("ask", POPUP_ANSWER="Retry").returncode, 0)
        self.assertTrue(self.box.exists("out/{}/index.html".format(self.box.day())))
        self.assertIn("ready. Run: daily-brief", self.info())

    def test_lock_folder_of_an_older_version_does_not_block(self):
        os.makedirs(self.box.path("out/.lock"))
        self.assertEqual(self.box.run("run-brief").returncode, 0)

    def test_second_run_stops_while_the_first_one_works(self):
        hook = '"$ROOT_UNDER_TEST/bin/run-brief" --force; echo "$?" >"$STUB_DIR/second"; "$ROOT_UNDER_TEST/bin/daily-brief" info >"$STUB_DIR/info"'
        done = self.box.run("run-brief", CLAUDE_HOOK=hook, ROOT_UNDER_TEST=self.box.root)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.box.stub("second"), "1\n")
        self.assertIn("the agent is making it now", self.box.stub("info"))
        self.assertEqual(self.box.stub("runs"), "run\n")

    def test_render_cannot_change_the_page_while_a_refresh_holds_the_lock(self):
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        hook = '"$ROOT_UNDER_TEST/bin/run-brief" --render-only; echo "$?" >"$STUB_DIR/render-status"'
        done = self.box.run("run-brief", "--force", CLAUDE_HOOK=hook, ROOT_UNDER_TEST=self.box.root)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.box.stub("render-status"), "1\n")

    def test_publish_that_a_crash_cut_is_put_back(self):
        first = self.box.now
        self.box.run("run-brief")
        os.rename(self.box.path("out/" + self.box.day()), self.box.path("out/.old-" + self.box.day()))
        self.box.now += DAY
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        self.assertTrue(self.box.exists("out/{}/index.html".format(self.box.day(-1))))
        self.assertEqual(self.window_start(), stamp(first))

    def test_nothing_is_left_behind(self):
        self.box.run("run-brief", CLAUDE_EXIT="1")
        self.box.run("run-brief")
        left = [name for name in os.listdir(self.box.path("out")) if name.startswith((".stage", ".old", ".lock"))]
        self.assertEqual(left, [])
        self.assertFalse(self.box.exists("out/{}/failed".format(self.box.day())))


if __name__ == "__main__":
    unittest.main()
