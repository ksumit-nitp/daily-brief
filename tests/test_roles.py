import os
import re
import sys
import unittest

from sandbox import REPO, Sandbox

sys.path.insert(0, os.path.join(REPO, "bin"))
import profiles

LEAD, PRODUCT = "# The user leads people", "# The user owns decisions and launches"


class RolesTest(unittest.TestCase):
    def test_role_and_work_decide_the_rules(self):
        for expected, titles in (
                ([], ("Backend engineer", "Backend engineer, Ads group", "Principal engineer, product platform", "Product designer", "Customer support")),
                (["lead"], ("EM", "Sr. EM", "SDM", "AVP Engineering", "CTO", "Co-founder", "Tech lead", "Engineering manager II", "Head of product engineering", "Engineering Mgr", "TL", "CISO")),
                (["product"], ("PM", "Senior PM", "PO", "Product owner", "Product marketing manager", "Technical program manager")),
                (["lead", "product"], ("CPO", "GPM", "Group PM", "Group product manager", "Senior Manager - Product", "Product Head", "Product Director",
                                       "Director of product", "VP Product", "Chief product officer"))):
            for title in titles:
                with self.subTest(title):
                    self.assertEqual(profiles.roles_of(title, ""), expected)

    def test_work_decides_the_rules_when_the_title_does_not(self):
        for expected, works in (
                ([], ("build features, answer the team on Slack, run planning meetings", "manage weekly sales reports", "mentor junior engineers",
                      "run product tests", "own the product catalog service")),
                (["lead"], ("People management, hiring, delivery", "lead a team of five engineers")),
                (["product"], ("plan launches", "own the checkout product", "own a product or its launches", "write PRDs"))):
            for work in works:
                with self.subTest(work):
                    self.assertEqual(profiles.roles_of("Engineer", work), expected)

    def test_chosen_kind_of_work_wins_over_the_title(self):
        for work, expected in (("hands-on work", []), ("Lead people, hiring", ["lead"]), ("hands-on work, own a product", ["product"]),
                               ("hiring", ["lead", "product"]), ("own a product area, write specs", ["lead", "product"])):
            with self.subTest(work):
                self.assertEqual(profiles.roles_of("Head of product", work), expected)

    def test_section_of_the_profile_also_brings_its_rules(self):
        text = "## Me\n\n- Role: Engineer\n\n## {}\n\n{}"
        self.assertEqual(profiles.roles(text.format(profiles.FOLLOWED, "- Ravi: search\n")), ["lead"])
        self.assertEqual(profiles.roles(text.format(profiles.OWNED, "\n")), [])

    def test_none_in_the_section_takes_the_rules_away(self):
        text = "## Me\n\n- Role: Account manager\n\n## {}\n\n{}".format(profiles.FOLLOWED, "{}")
        self.assertEqual(profiles.roles(text.format("")), ["lead"])
        for none in ("none", "None", "nobody", "N/A", "-"):
            self.assertEqual(profiles.roles(text.format("- {}\n".format(none))), [], none)
        self.assertEqual(profiles.roles(text.format("- Noah: search\n")), ["lead"])
        with open(os.path.join(REPO, "config", "profile.example.md"), encoding="utf-8") as example:
            self.assertEqual(profiles.roles(example.read()), [])

    def test_role_in_the_me_section_wins_over_an_older_line(self):
        text = "- Role: Engineering manager\n\n## Notes\n\nOne.\n"
        self.assertEqual(profiles.roles(text), ["lead"])
        self.assertEqual(profiles.roles(text + "\n## Me\n\n- Role: Engineer\n"), [])


class PromptTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)

    def prompt(self, role):
        self.box.write("config/profile.md", "# Profile\n\n## Me\n\n- Name: Asha Rao\n- Role: {}\n".format(role))
        self.assertEqual(self.box.run("run-brief", "--force").returncode, 0)
        return self.box.stub("prompt")

    def test_run_gets_only_the_rules_of_the_role(self):
        for role, rules in (("Backend engineer", []), ("Tech lead", [LEAD]), ("Product manager", [PRODUCT]), ("Head of product", [LEAD, PRODUCT])):
            with self.subTest(role):
                prompt = self.prompt(role)
                self.assertEqual([title for title in (LEAD, PRODUCT) if title in prompt], rules)
                self.assertLess(max([prompt.index(title) for title in rules] + [0]), prompt.index("\n# Profile\n"))

    def test_rules_and_setup_use_the_same_section_names(self):
        for role, heading in profiles.ROLE_SECTIONS.items():
            rules = " ".join(self.box.read("prompt/{}.md".format(role)).split())
            self.assertIn("`{}`".format(heading), rules)
            self.assertIn("## {}\n".format(heading), self.box.read("config/profile.example.md"))
            self.assertTrue(re.search(r"^# The user ", self.box.read("prompt/{}.md".format(role)), re.M))


if __name__ == "__main__":
    unittest.main()
