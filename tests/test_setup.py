import importlib.machinery
import importlib.util
import os
import tempfile
import unittest
from unittest import mock

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "setup")
loader = importlib.machinery.SourceFileLoader("brief_setup", PATH)
spec = importlib.util.spec_from_loader("brief_setup", loader)
setup = importlib.util.module_from_spec(spec)
loader.exec_module(setup)

FOUND = {"Name": "Asha Rao", "Email": "asha@example.com", "GitHub login": "asha", "Time zone": "Asia/Kolkata", "Tools": ", ".join(setup.TOOLS)}
OLD = """# Profile

## Me

- Name: Asha
- Role: Engineer
- Work: APIs
- Time zone: Asia/Kolkata
- Email: asha@example.com
- Tools: Slack, GitHub
- Slack handle: @asha
- Slack user ID: U0000000 (workspace: example.slack.com)
- GitHub login: asha
- Desk: 4

## My own section

Keep me.

## Top projects (most important first)

1. Checkout: new API
"""


def interview(text, answers):
    with mock.patch("builtins.input", side_effect=answers), mock.patch("builtins.print"):
        return setup.interview(text, FOUND)


class SetupTest(unittest.TestCase):
    def test_new_profile(self):
        got = interview("", ["", "Engineer", "Payments", "Build APIs", "", "", "", "", "asha", "u01abcdef", "", "DeployBot, GitHub Actions",
                             "Checkout: new API", "Search", "", "", "", "Ravi: owns search", "", "#pay", "", ""])
        self.assertEqual(got, setup.INTRO + """
## Me

- Name: Asha Rao
- Role: Engineer
- Team: Payments
- Work: Build APIs
- Time zone: Asia/Kolkata
- Email: asha@example.com
- Tools: Slack, Gmail, GitHub, Notion, Google Drive, Google Calendar
- Slack handle: @asha
- Slack user ID: U01ABCDEF
- GitHub login: asha
- Deploy confirmation: DeployBot, GitHub Actions

## Top projects (most important first)

1. Checkout: new API
2. Search

## People I work with

- Ravi: owns search

## Slack channels to watch

- #pay
""")

    def test_enter_keeps_everything(self):
        self.assertEqual(interview(OLD, [""] * 18), OLD)

    def test_edit_keeps_custom_text(self):
        got = interview(OLD, ["", "Lead"] + [""] * 10 + ["a", "Search", ""] + [""] * 5)
        self.assertEqual(got, OLD.replace("Role: Engineer", "Role: Lead").replace("new API\n", "new API\n\n2. Search\n".replace("\n\n", "\n")))

    def test_skips_questions_for_unused_tools(self):
        got = interview("", ["", "PM", "", "Write specs", "", "", "gmail, calendar", "", "", "", "", "", ""])
        self.assertIn("- Tools: Gmail, Google Calendar\n", got)
        self.assertNotIn("Slack", got)
        self.assertNotIn("GitHub", got)

    def test_check_names_what_is_missing(self):
        self.assertEqual(setup.profile_error(OLD), "")
        self.assertIn("no profile", setup.profile_error(""))
        self.assertIn("no Role", setup.profile_error(OLD.replace("- Role: Engineer\n", "")))
        self.assertIn("still the example", setup.profile_error(OLD.replace("Name: Asha", "Name: Your Name")))

    def test_meeting_notes_places(self):
        with tempfile.TemporaryDirectory() as folder:
            given = "{} , Google Drive".format(folder)
            self.assertEqual(setup.clean("Meeting notes", given), ("{}, Google Drive".format(folder), ""))
        for place in (folder, "~/Documents"):
            self.assertTrue(setup.clean("Meeting notes", place)[1])

    def test_meeting_notes_path_keeps_internal_spaces(self):
        with tempfile.TemporaryDirectory(prefix="meeting  notes ") as folder:
            self.assertEqual(setup.clean("Meeting notes", folder), (folder, ""))
            self.assertEqual(setup.get_field("- Meeting notes: " + folder, "Meeting notes"), folder)

    def test_rejects_bad_values(self):
        for key, value in (("Slack user ID", "asha"), ("Email", "asha"), ("Tools", "Jira")):
            value, error = setup.clean(key, value)
            self.assertEqual(value, "")
            self.assertTrue(error)


if __name__ == "__main__":
    unittest.main()
