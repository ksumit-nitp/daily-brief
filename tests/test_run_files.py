import json
import unittest

from sandbox import Sandbox


class RunFilesTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)
        self.folder = "out/{}/".format(self.box.day())

    def test_claude_gets_the_guard(self):
        self.box.run("run-brief", CLAUDE_HOOK='cp "$(grep -A1 -x -e --settings "$STUB_DIR/args" | tail -1)" "$STUB_DIR/settings"')
        hook = json.loads(self.box.stub("settings"))["hooks"]["PreToolUse"][0]
        self.assertEqual(hook["matcher"], "*")
        self.assertIn("bin/guard.py", hook["hooks"][0]["command"])
        self.assertEqual(hook["hooks"][0]["onFailure"], "block")

    def test_unknown_cost_data_does_not_lose_the_brief(self):
        for used in ({"claude-opus-5-6": None}, ["claude-opus-5-6"], None):
            with self.subTest(used=used):
                self.box.result(self.box.sample(), modelUsage=used, total_cost_usd=None)
                self.assertEqual(self.box.run("run-brief", "--force").returncode, 0)

    def test_verifier_gets_only_the_read_tools(self):
        self.box.write("config/allow-tools.local.txt", "mcp__plugin_boards__read_board\n")
        self.box.run("run-brief", CLAUDE_HOOK='cp "$(grep -A1 -x -e --agents "$STUB_DIR/args" | tail -1)" "$STUB_DIR/agents"')
        verifier = json.loads(self.box.stub("agents"))["todo-verifier"]
        for tool in ("Bash", "Read", "ToolSearch", "mcp__claude_ai_Slack__slack_read_thread", "mcp__plugin_boards__read_board"):
            self.assertIn(tool, verifier["tools"])
        self.assertFalse([tool for tool in verifier["tools"] if tool == "Agent" or "send" in tool or "*" in tool])
        self.assertIs(verifier["omitClaudeMd"], True)

    def test_long_run_uses_the_short_cache_and_is_not_compacted(self):
        self.box.run("run-brief", CLAUDE_HOOK='env | grep ^CLAUDE_CODE_ >"$STUB_DIR/env"')
        self.assertIn("CLAUDE_CODE_PROMPT_CACHE_TTL=5m", self.box.stub("env"))
        self.assertIn("CLAUDE_CODE_AUTO_COMPACT_WINDOW=800000", self.box.stub("env"))

    def test_agent_waits_for_the_checks_before_it_hands_in_the_brief(self):
        self.box.run("run-brief", CLAUDE_HOOK='env | grep ^CLAUDE_CODE_ >"$STUB_DIR/env"')
        self.assertIn("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1", self.box.stub("env"))

    def test_refusals_are_in_the_run_log(self):
        call = """settings="$(grep -A1 -x -e --settings "$STUB_DIR/args" | tail -1)"
            guard="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["hooks"]["PreToolUse"][0]["hooks"][0]["command"])' "$settings")"
            echo '{"tool_name": "mcp__plugin__send", "tool_input": {}}' | eval "$guard" >/dev/null"""
        self.assertEqual(self.box.run("run-brief", CLAUDE_HOOK=call).returncode, 0)
        self.assertIn("Guard refused mcp__plugin__send", self.box.read(self.folder + "run.log"))

    def test_broken_guard_stops_the_run(self):
        self.box.write("bin/guard.py", "")
        self.assertEqual(self.box.run("run-brief").returncode, 1)
        self.assertEqual(self.box.stub("runs"), "")

    def test_good_run_keeps_only_what_the_page_needs(self):
        self.box.result(self.box.sample(), result="private text", total_cost_usd=1.5, modelUsage={"claude-sonnet-5-6": {"costUSD": 0.5}, "claude-opus-5-6": {"costUSD": 1}},
                        permission_denials=[{"tool_name": "Write", "tool_input": {"content": "private text"}}])
        self.assertEqual(self.box.run("run-brief").returncode, 0)
        self.assertEqual([self.box.exists(self.folder + name) for name in ("prompt.md", "agents.json", "settings.json")], [False] * 3)
        run = self.box.read(self.folder + "run.json")
        self.assertNotIn("private text", run)
        self.assertEqual(json.loads(run)["denied_tools"], ["Write"])
        self.assertEqual(json.loads(run)["models"], {"claude-sonnet-5-6": 0.5, "claude-opus-5-6": 1})
        self.assertIn("--no-session-persistence", self.box.stub("args"))
        self.assertIn("Made by Claude Code with Opus 5.6, medium effort, in 0.0 min, for about $1.50. Covers ", self.box.read(self.folder + "index.html"))
        self.assertEqual(self.box.run("run-brief", "--render-only").returncode, 0)

    def test_footer_names_the_fallback_model_when_it_made_the_brief(self):
        self.box.result(self.box.sample(), modelUsage={"claude-sonnet-5-6": {}})
        self.box.run("run-brief")
        self.assertIn("with Sonnet 5.6, medium effort,", self.box.read(self.folder + "index.html"))

    def test_view_setting_applies_to_each_page(self):
        self.box.run("run-brief")
        self.assertIn('data-view="compact"', self.box.read(self.folder + "index.html"))
        self.box.write("config/local.env", "BRIEF_VIEW=expanded\n")
        self.box.run("run-brief", "--render-only")
        self.assertIn('data-view="expanded"', self.box.read(self.folder + "index.html"))

    def test_render_retry_also_discards_full_run_data(self):
        template = self.box.read("template/brief.html")
        self.box.write("template/brief.html", "$invalid_template")
        self.box.result(self.box.sample(), result="private text")
        self.assertEqual(self.box.run("run-brief").returncode, 1)
        self.box.write("template/brief.html", template)
        self.assertEqual(self.box.run("run-brief", "--render-only").returncode, 0)
        self.assertFalse(self.box.exists(self.folder + "prompt.md"))
        self.assertNotIn("private text", self.box.read(self.folder + "run.json"))

    def test_old_claude_does_not_start_a_run_without_failure_blocking(self):
        result = self.box.run("run-brief", CLAUDE_VERSION_UNDER_TEST="2.1.294 (Claude Code)")
        self.assertEqual(result.returncode, 1)
        self.assertIn("2.1.295 or later", result.stderr)
        self.assertEqual(self.box.stub("runs"), "")

    def test_run_stops_if_settings_prevent_local_hooks(self):
        result = self.box.run("run-brief", CLAUDE_SKIP_GUARD_STARTUP="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("did not load the read-only hooks", result.stderr)
        self.assertEqual(self.box.stub("runs"), "")

    def test_setting_keeps_all_run_files(self):
        self.box.result(self.box.sample(), result="full text")
        self.box.run("run-brief", BRIEF_KEEP_RUN_FILES="1")
        self.assertTrue(self.box.exists(self.folder + "prompt.md"))
        self.assertIn("full text", self.box.read(self.folder + "run.json"))
        self.assertNotIn("--no-session-persistence", self.box.stub("args"))

    def test_failed_run_keeps_its_files_until_a_good_one(self):
        self.box.run("run-brief", CLAUDE_EXIT="1")
        self.assertTrue(self.box.exists(self.folder + "failed/prompt.md"))
        self.box.run("run-brief")
        self.assertFalse(self.box.exists(self.folder + "failed"))


if __name__ == "__main__":
    unittest.main()
