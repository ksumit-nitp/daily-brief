import glob
import os
import unittest

from sandbox import DAY, Sandbox

LAUNCHCTL = '#!/bin/bash\n[ "$1" = bootstrap ] && echo loaded >>"$STUB_DIR/launchctl.log"\nexit 0\n'


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)
        self.box.command("launchctl", LAUNCHCTL)

    def installed(self):
        jobs = glob.glob(os.path.join(self.box.base, "Library", "LaunchAgents", "*.plist"))
        return bool(jobs), self.box.stub("launchctl.log")

    def test_no_job_without_a_profile(self):
        os.remove(self.box.path("config/profile.md"))
        done = self.box.run("install", "09:30")
        self.assertEqual(done.returncode, 1)
        self.assertEqual(self.installed(), (False, ""))
        self.assertIn("daily-brief setup", done.stderr)
        self.assertTrue(os.path.islink(os.path.join(self.box.base, ".local", "bin", "daily-brief")))

    def test_no_job_with_the_example_profile(self):
        self.box.write("config/profile.md", self.box.read("config/profile.example.md"))
        self.assertEqual(self.box.run("install", "09:30").returncode, 1)
        self.assertEqual(self.installed(), (False, ""))

    def test_job_starts_when_the_profile_is_ready(self):
        self.assertEqual(self.box.run("install", "09:30").returncode, 0)
        self.assertEqual(self.installed(), (True, "loaded\n" * 2))

    def test_new_install_keeps_the_time_and_the_port(self):
        self.box.run("daily-brief", "install", "08:00")
        server = self.box.read("out/.marks-server.json")
        self.assertIn("weekdays from 08:00", self.box.run("daily-brief", "install").stdout)
        self.assertIn("weekdays from 08:00", self.box.run("daily-brief", "info").stdout)
        self.assertEqual(self.box.read("out/.marks-server.json"), server)

    def test_install_says_when_done_and_snooze_cannot_be_saved(self):
        self.assertIn("saved only on the page", self.box.run("install").stderr)
        self.assertIn("only on the page", self.box.run("daily-brief", "info").stdout)

    def test_uninstall_removes_both_jobs(self):
        self.box.run("install")
        self.assertEqual(self.box.run("uninstall").returncode, 0)
        self.assertFalse(self.installed()[0])


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)
        self.profile = self.box.read("config/profile.md")
        os.remove(self.box.path("config/profile.md"))

    def test_popup_waits_for_the_profile_and_keeps_the_day_open(self):
        first = self.box.run("ask", POPUP_ANSWER="Start now")
        self.assertIn("There is no profile", first.stderr)
        self.assertEqual(self.box.run("ask", POPUP_ANSWER="Start now").stderr, "")
        self.assertEqual((self.box.stub("popups"), self.box.stub("runs")), ("", ""))
        self.box.write("config/profile.md", self.profile)
        self.assertEqual(self.box.run("ask", POPUP_ANSWER="Start now").returncode, 0)
        self.assertEqual(self.box.stub("runs"), "run\n")

    def test_notice_shows_again_the_next_day(self):
        self.box.run("ask")
        self.box.now += DAY
        self.assertIn("There is no profile", self.box.run("ask").stderr)

    def test_run_without_a_profile_does_not_start_claude(self):
        self.assertEqual(self.box.run("run-brief").returncode, 1)
        self.assertEqual(self.box.stub("runs"), "")
        self.assertFalse(self.box.exists("out/.lock"))

    def test_runner_reads_the_same_custom_profile_it_checks(self):
        custom = self.box.write("config/custom-profile.md", self.profile)
        self.assertEqual(self.box.run("run-brief", BRIEF_PROFILE=custom).returncode, 0)
        self.assertIn("- Name: Asha Rao", self.box.stub("prompt"))

    def test_info_names_the_problem(self):
        self.assertIn("There is no profile", self.box.run("daily-brief", "info").stdout)


if __name__ == "__main__":
    unittest.main()
