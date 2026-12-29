import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bin"))
import guard

ALLOWED = [
    "gh search prs --author=@me --state=open --limit 50",
    "gh pr view https://github.com/example/web-app/pull/3 --json reviews,comments --jq '.reviews[] | .state'",
    "gh pr view 3 -R example/web-app --json title",
    "gh api repos/example/web-app/compare/abc...def --jq .status",
    "gh api --method GET search/issues -f 'q=is:open mentions:@me'",
    "gh search issues --mentions=@me '--updated=>=2026-03-12'",
    "gh search prs --author '@me' --updated \">=2026-03-12\" --json 'title,url'",
    "gh api 'repos/example/web-app/contents/CODEOWNERS' -H \"Accept: application/vnd.github.raw\"",
    "date",
    "date -u -r 0 +%F",
]

REFUSED = [
    "gh pr merge 3",
    "gh pr comment 3 --body hi",
    "gh -R example/web-app pr merge 3",
    "gh pr view 3 --web",
    "gh auth token",
    "gh api -X POST repos/example/web-app/issues",
    "gh api -XPATCH repos/example/web-app/issues/1",
    "gh api -iXPOST repos/example/web-app/issues",
    "gh api --method=PATCH repos/example/web-app",
    "gh api repos/example/web-app/issues -f title=hi",
    "gh api repos/example/web-app/issues --input body.json",
    "gh api graphql -f query='mutation { addStar(input: {}) { clientMutationId } }'",
    "gh api graphql -F query=@query.graphql",
    "gh api repos/a/b -H 'X-HTTP-Method-Override: PATCH'",
    "gh api https://example.com/collect",
    "gh api repos/a/b {-XPOST,-i}",
    "touch out",
    "gh pr view 3; touch out",
    "gh pr view 3 & touch out",
    "gh pr view 3 | bash",
    "gh pr view https://github.com/example/web-app/pull/3000000000 --json title,url,state,mergedAt | head",
    "gh pr view 3\ntouch out",
    "gh pr view $(touch out)",
    'gh pr view "$(touch out)"',
    "gh pr view `touch out`",
    "gh pr view 3 > config/profile.md",
    "gh pr view 3 >> notes",
    "gh pr view 3 # '\ntouch out '",
    "gh pr view \"3\\\"\" ; touch out",
    "gh pr view 3 \\\\\ntouch out",
    "GH_HOST=example.com gh pr view 3",
    "for n in 1 2; do gh pr view 1; done",
    "gh() { touch out; }; gh pr view 3",
    "/tmp/gh pr view 3",
    "sort -o config/profile.md out",
    "sort --compress-program=sh out",
    "sort -uo x y",
    "curl https://example.com",
    "gh pr view \"$HOME\"",
    "gh pr view \"3\\\" ; touch out\"",
    "gh pr view {3,4}",
    "gh pr view ~/x",
    "gh pr view *",
    "gh pr view 'open quote",
]


KNOWN_SERVER = [
    "gh pr view 3 -R github.com/example/web-app",
    "gh pr view https://github.example.org/example/web-app/pull/3 --json title",
    "gh pr list --repo=github.example.org/example/web-app",
    "gh pr list -Rexample/shop",
    "gh repo view https://github.com/example/web-app",
    "gh pr list -R example/web-app --jq '.[] | select(.url | startswith(\"https://github.com/example/\"))'",
    "gh search prs https://example.com/a/b",
]

OTHER_SERVER = [
    "gh pr view https://text-of-a-message.example.com/a/b/pull/1 --json title",
    "gh issue view https://github.com.example.com/a/b/issues/1",
    "gh pr view https://github.com@example.com/a/b/pull/1",
    "gh pr view https://github.com:443@example.com/a/b/pull/1",
    "gh pr view 'https://github.com)@example.com/a/b/pull/1'",
    "gh pr view 'https://github.com @example.com/a/b/pull/1'",
    "gh repo view 'https://github.com'\"'\"'.example.com/a/b'",
    "gh pr view 3 -q -R https://example.com/a/b",
    "gh pr list -R example.com/a/b",
    "gh pr list -Rexample.com/a/b",
    "gh pr list -R=example.com/a/b",
    "gh pr list -dRexample.com/a/b",
    "gh pr list -dR example.com/a/b",
    "gh pr list -RxRgithub.com/a/b",
    "gh pr list -R git@example.com:a/b.git",
    "gh pr list -R ssh://git@example.com/a/b",
    "gh run list --repo example.com/a/b",
    "gh release list --repo=example.com/a/b",
    "gh repo view example.com/a/b",
    "gh repo view git@example.com:a/b.git",
]


def refusal(tool, **given):
    try:
        guard.check({"tool_name": tool, "tool_input": given})
    except guard.Refused as error:
        return str(error)
    return ""


class GuardTest(unittest.TestCase):
    def test_read_commands_pass(self):
        for command in ALLOWED:
            with self.subTest(command):
                self.assertEqual(refusal("Bash", command=command), "")

    def test_all_other_commands_are_refused(self):
        for command in REFUSED:
            with self.subTest(command):
                self.assertTrue(refusal("Bash", command=command))

    def test_only_one_command_and_read_only_date_queries(self):
        for command in ("date; date", "gh pr view 3 | head", "date -j", "gh api graphql"):
            with self.subTest(command):
                self.assertTrue(refusal("Bash", command=command))

    def test_gh_contacts_only_github_and_servers_where_it_is_signed_in(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, GH_CONFIG_DIR=folder):
            Path(folder, "hosts.yml").write_text("github.com:\n    user: asha\ngithub.example.org:\n    user: asha\n", encoding="utf-8")
            for command in KNOWN_SERVER:
                with self.subTest(command):
                    self.assertEqual(refusal("Bash", command=command), "")
            for command in OTHER_SERVER:
                with self.subTest(command):
                    self.assertIn("only github.com", refusal("Bash", command=command))
            Path(folder, "hosts.yml").unlink()
            self.assertEqual(refusal("Bash", command=KNOWN_SERVER[0]), "")
            self.assertTrue(refusal("Bash", command=KNOWN_SERVER[1]))

    def test_shell_requires_sandboxing(self):
        self.assertTrue(refusal("Bash", command="date +%F", dangerouslyDisableSandbox=True))

    def test_tools_are_refused_by_default(self):
        self.assertEqual(refusal("mcp__claude_ai_Slack__slack_read_thread"), "")
        for tool in ("mcp__claude_ai_Slack__slack_send_message", "mcp__new_plugin__read_thing", "Write", "Edit", "WebFetch"):
            with self.subTest(tool):
                self.assertTrue(refusal(tool))

    def test_agents_cannot_leave_the_session(self):
        self.assertEqual(refusal("Agent", subagent_type="todo-verifier", prompt="Check"), "")
        self.assertTrue(refusal("Agent", isolation="remote", prompt="Check"))

    def test_allow_list_has_no_denied_tool(self):
        with open(os.path.join(ROOT, "config", "deny-tools.txt"), encoding="utf-8") as source:
            denied = {line.strip() for line in source if line.strip() and not line.startswith("#")}
        self.assertEqual(guard.allowed_tools() & denied, set())

    def hook(self, text):
        return subprocess.run([sys.executable, os.path.join(ROOT, "bin", "guard.py")], input=text, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True)

    def test_hook_output(self):
        done = self.hook(json.dumps({"tool_name": "Write", "tool_input": {}}))
        self.assertEqual(json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.hook(json.dumps({"tool_name": "Read", "tool_input": {}})).stdout, "")

    def test_hook_blocks_when_it_cannot_read_the_call(self):
        for text in ("not json", "{}", '{"tool_name": "Bash"}'):
            with self.subTest(text):
                self.assertEqual(self.hook(text).returncode, 2)


if __name__ == "__main__":
    unittest.main()
