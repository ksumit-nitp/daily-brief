import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")
sys.path.insert(0, BIN)
import profiles

loader = importlib.machinery.SourceFileLoader("brief_setup", os.path.join(BIN, "setup"))
spec = importlib.util.spec_from_loader("brief_setup", loader)
setup = importlib.util.module_from_spec(spec)
loader.exec_module(setup)

FOUND = {"Name": "Asha Rao", "Email": "asha@example.com", "Time zone": "Asia/Kolkata"}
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
- GitHub login: asha (organisation: Example)
- Desk: 4

## My own section

Keep me.

## Top projects (most important first)

1. Checkout: new API

## Notes

One.

## Notes

Two.
"""


def answer(ask, *answers, login="asha"):
    """Run a set of questions. Return the profile and the text that the user saw."""
    seen = []

    def typed(prompt):
        seen.append(prompt)
        return next(replies)

    replies = iter(answers)
    with mock.patch("builtins.input", side_effect=typed), mock.patch("builtins.print", side_effect=lambda *a: seen.extend(map(str, a))), \
            mock.patch.object(setup, "github_login", return_value=login):
        profile = ask()
    assert next(replies, None) is None, "some answers were not used"
    return profile.text(), "\n".join(seen)


def interview(text, *answers, found=FOUND, login="asha"):
    return answer(lambda: setup.interview(text, found), *answers, login=login)


class InterviewTest(unittest.TestCase):
    def test_new_profile_takes_one_check_and_six_questions(self):
        got, seen = interview("", "", "Engineer", "1", "Slack, GitHub", "U01ABCDEF", "Checkout: new API", "Search", "", "Ravi: owns search", "", "")
        self.assertEqual(got, setup.INTRO + """
## Me

- Name: Asha Rao
- Email: asha@example.com
- Time zone: Asia/Kolkata
- Role: Engineer
- Work: hands-on work
- Tools: Slack, GitHub
- Slack user ID: U01ABCDEF
- GitHub login: asha

## Top projects (most important first)

1. Checkout: new API
2. Search

## People I work with

- Ravi: owns search
""")
        self.assertEqual([number for number in range(1, 9) if "{} of 6. ".format(number) in seen], [1, 2, 3, 4, 5, 6])
        self.assertIn("gh is signed in as asha", seen)

    def test_one_screen_shows_what_was_found_and_can_be_corrected(self):
        got, seen = interview("", "e", "Asha R", "", "Europe/Berlin", "Engineer", "1", "gmail", "", "", "")
        self.assertIn("Is this you?\n  Name       Asha Rao\n  Email      asha@example.com\n  Time zone  Asia/Kolkata\n", seen)
        self.assertIn("- Name: Asha R\n- Email: asha@example.com\n- Time zone: Europe/Berlin\n", got)

    def test_identity_that_was_not_found_is_asked(self):
        got, seen = interview("", "Asha", "", "", "Engineer", "1", "gmail", "", "", "", found={"Time zone": "Asia/Kolkata"})
        self.assertIn("Email      none", seen)
        self.assertIn("- Name: Asha\n- Time zone: Asia/Kolkata\n", got)
        self.assertNotIn("Email", got)

    def test_account_details_are_asked_only_for_the_chosen_tools(self):
        got, seen = interview("", "", "Designer", "1", "gmail, calendar", "", "", "")
        self.assertIn("- Tools: Gmail, Google Calendar\n", got)
        for name in ("Slack:", "GitHub:", "Notion:"):
            self.assertNotIn(name, seen)

    def test_github_login_is_asked_when_gh_does_not_know_it(self):
        got, seen = interview("", "", "Engineer", "1", "github", "@asha", "", "", "", login="")
        self.assertIn("run gh auth login", seen)
        self.assertIn("- GitHub login: asha\n", got)

    def test_notion_board_is_asked_once(self):
        got, _ = interview("", "", "Engineer", "1", "notion", "notes", "https://www.notion.so/x", "", "", "")
        self.assertIn("## Where my work is tracked\n\n- Notion task board: https://www.notion.so/x\n", got)
        again, seen = interview(got, "", "", "", "", "", "", "")
        self.assertEqual(again, got)
        self.assertNotIn("Notion: the link", seen)

    def test_slack_handle_replaces_a_wrong_id(self):
        got, _ = interview(OLD, "", "", "", "", "@asha.rao", "", "", "")
        self.assertIn("- Slack handle: @asha.rao\n- GitHub login", got)
        self.assertNotIn("Slack user ID", got)

    def test_enter_keeps_everything(self):
        got, seen = interview(OLD, "", "", "", "", "", "", "", "")
        self.assertEqual(got, OLD)
        self.assertNotIn("For your role", seen)

    def test_edit_keeps_custom_text(self):
        got, _ = interview(OLD, "", "Senior engineer", "", "", "", "a", "Search", "", "", "")
        self.assertEqual(got, OLD.replace("Role: Engineer", "Role: Senior engineer").replace("new API\n", "new API\n2. Search\n"))

    def test_role_decides_the_extra_question(self):
        start = ["", None, "", "gmail", "", ""]
        for role, added in (("Engineering manager", [profiles.FOLLOWED]), ("Product manager", [profiles.OWNED]),
                            ("Head of product", [profiles.FOLLOWED, profiles.OWNED])):
            with self.subTest(role):
                extra = [line for _ in added for line in ("Ravi: search", "")]
                got, seen = interview("", *[role if line is None else line for line in start], *extra, "")
                self.assertEqual(seen.count("For your role. "), len(added))
                self.assertEqual([name for name in (profiles.FOLLOWED, profiles.OWNED) if "## {}\n\n- Ravi: search\n".format(name) in got], added)

    def test_chosen_kind_of_work_decides_the_rules(self):
        for role, chosen, saved, rules in (("Squad person", "2.", "lead people", ["lead"]), ("Squad person", "3 and 1, ", "hands-on work, own a product", ["product"]),
                                           ("Squad person", "2 3", "lead people, own a product", ["lead", "product"]), ("Product manager", "2", "lead people", ["lead"]),
                                           ("Engineering manager", "", "lead people", ["lead"]), ("Head of product", "", "lead people, own a product", ["lead", "product"]),
                                           ("Ads Manager", "1", "hands-on work", [])):
            with self.subTest(role=role, chosen=chosen):
                extra = [line for _ in rules for line in ("Ravi: search", "")]
                got, _ = interview("", "", role, chosen, "gmail", "", "", *extra, "")
                self.assertIn("- Work: {}\n".format(saved), got)
                self.assertEqual(profiles.roles(got), rules)

    def test_unknown_title_needs_a_choice(self):
        wrong = ["4", "1 4", "12", "1, 2 and hiring", "2 hiring", "own a product or its launches", ",", "1:1s"]
        got, seen = interview("", "", "Squad person", "", "-", *wrong, "1", "gmail", "", "", "")
        self.assertIn("- Role: Squad person\n- Work: hands-on work\n", got)
        self.assertEqual((seen.count("This answer is necessary."), seen.count("Type only the numbers")), (2, len(wrong)))

    def test_new_title_adds_its_kind_of_work_to_the_suggestion(self):
        text = OLD.replace("Work: APIs", "Work: hands-on work")
        got, _ = interview(text, "", "Engineering manager", "", "", "", "", "", "Ravi: search", "", "")
        self.assertIn("- Work: hands-on work, lead people\n", got)
        again, _ = interview(got, "", "Senior engineering manager", "", "", "", "", "", "", "")
        self.assertIn("- Work: hands-on work, lead people\n", again)

    def test_answer_for_a_role_is_asked_again_after_a_role_change(self):
        text = OLD + "\n## {}\n\n- Ravi: search\n".format(profiles.FOLLOWED)
        got, _ = interview(text, "", "", "", "", "", "", "", "r", "Mira: billing", "", "")
        self.assertEqual(got, text.replace("Ravi: search", "Mira: billing"))

    def test_dash_takes_the_rules_of_a_role_away(self):
        for start, role in (("", "Account manager"), (OLD + "\n## {}\n\n- Ravi: search\n".format(profiles.FOLLOWED), "Engineer")):
            with self.subTest(role):
                got, seen = interview(start, "", role, "", "gmail", "", "", "-", "")
                self.assertIn("For your role. ", seen)
                self.assertIn("## {}\n\n- none\n".format(profiles.FOLLOWED), got)
                self.assertEqual(profiles.roles(got), [])
        again, seen = interview(got, *[""] * 7)
        self.assertEqual(again, got)
        self.assertNotIn("For your role. ", seen)

    def test_new_choice_of_a_role_wins_over_an_older_none(self):
        text = OLD.replace("Work: APIs", "Work: hands-on work") + "\n## {}\n\n- none\n".format(profiles.FOLLOWED)
        got, seen = interview(text, "", "", "1, 2", *[""] * 6)
        self.assertIn("For your role. ", seen)
        self.assertEqual(profiles.roles(got), ["lead"])

    def test_dash_clears_a_list_and_an_empty_replacement_keeps_it(self):
        self.assertNotIn("Top projects", interview(OLD, "", "", "", "", "", "-", "", "")[0])
        self.assertEqual(interview(OLD, "", "", "", "", "", "r", "", "", "")[0], OLD)

    def test_cleared_answer_does_not_come_back(self):
        found = dict(FOUND, **{"Meeting notes": "~/meetings"})
        self.assertIn("- Meeting notes: ~/meetings\n", interview("", "", "Engineer", "1", "gmail", "", "", "", found=found)[0])
        text = OLD.replace("- Email: asha@example.com\n", "").replace("- GitHub login: asha (organisation: Example)\n", "")
        self.assertEqual(interview(text, *[""] * 8, found=found)[0], text)

    def test_profile_without_a_last_line_break_or_me_section_is_kept(self):
        got, _ = interview("- Name: Asha\n- Role: Engineer\n- Tools: Gmail", "", "Engineering manager", "", "gmail", "", "", "Ravi: search", "", "")
        self.assertIn("- Tools: Gmail\n\n## Me\n\n- Name: Asha Rao\n", got)
        self.assertEqual(profiles.roles(got), ["lead"])


class DetectTest(unittest.TestCase):
    def test_email_is_the_one_of_the_claude_account(self):
        for account, git, expected in (('{"email": "asha@example.com"}', "asha@home.example", "asha@example.com"),
                                       ("", "asha@example.com", "asha@example.com"),
                                       ("{}", "1+asha@users.noreply.github.com", "")):
            with self.subTest(account=account, git=git), mock.patch.object(setup, "run", side_effect=lambda *c: account if c[0] == "claude" else git):
                self.assertEqual(setup.work_email(), expected)


class MoreTest(unittest.TestCase):
    def test_more_asks_the_optional_answers(self):
        got, _ = answer(lambda: setup.more_questions(OLD), "Payments", "DeployBot", "Tasks: https://example.com", "", "On-call", "", "", "",
                        "Review channel: #pay-prs", "", "Digests", "")
        self.assertIn("- Desk: 4\n- Team: Payments\n- Deploy confirmation: DeployBot\n", got)
        for section in ("Where my work is tracked\n\n- Tasks: https://example.com", "Owned duties\n\n- On-call",
                        "Slack channels to watch\n\n- Review channel: #pay-prs", "Ignore\n\n- Digests"):
            self.assertIn("## {}\n".format(section), got)
        self.assertIn("Keep me.", got)
        self.assertIn("One.", got)

    def test_enter_keeps_everything(self):
        self.assertEqual(answer(lambda: setup.more_questions(OLD), *[""] * 8)[0], OLD)


class CheckTest(unittest.TestCase):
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
            self.assertEqual(profiles.get_field("- Meeting notes: " + folder, "Meeting notes"), folder)

    def test_rejects_bad_values(self):
        for key, value in (("Email", "asha"), ("Tools", "Jira"), ("Task board", "notion.so/x")):
            value, error = setup.clean(key, value)
            self.assertEqual(value, "")
            self.assertTrue(error)

    def test_slack_answer_is_an_id_or_a_handle(self):
        self.assertEqual([setup.clean("Slack", given)[0] for given in ("U01ABCDEF", "asha", "@usha1234", "usha1234")], ["U01ABCDEF", "@asha", "@usha1234", "@usha1234"])
        self.assertEqual(setup.clean("Slack", "U0000000 (workspace: example.slack.com)")[0], "U0000000 (workspace: example.slack.com)")


if __name__ == "__main__":
    unittest.main()
