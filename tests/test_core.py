import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from claude_reload import core, flow

PROFILES = [
    {"name": "personal", "command": "personal-claude", "config_dir": "/Users/u/.claude"},
    {"name": "work", "command": "work-claude", "config_dir": "/Users/u/.claude-work"},
]


class FilterArgs(unittest.TestCase):
    def test_keeps_value_and_bool_flags(self):
        argv = ["--model", "sonnet", "--dangerously-skip-permissions", "--effort", "high"]
        self.assertEqual(core.filter_args(argv), argv)

    def test_drops_resume_continue_session(self):
        argv = ["--resume", "abc", "-r", "def", "-c", "--continue", "--session-id", "x", "--fork-session", "--model", "m"]
        self.assertEqual(core.filter_args(argv), ["--model", "m"])

    def test_drops_print_and_from_pr(self):
        self.assertEqual(core.filter_args(["-p", "--print", "--from-pr", "12", "--model", "m"]), ["--model", "m"])

    def test_drops_trailing_prompt(self):
        self.assertEqual(core.filter_args(["--model", "m", "fix it"]), ["--model", "m"])

    def test_prompt_after_bool_flag_dropped(self):
        self.assertEqual(core.filter_args(["--dangerously-skip-permissions", "fix it"]), ["--dangerously-skip-permissions"])

    def test_variadic_add_dir(self):
        argv = ["--add-dir", "a", "b", "--model", "m"]
        self.assertEqual(core.filter_args(argv), argv)

    def test_equals_form(self):
        self.assertEqual(core.filter_args(["--model=m", "--resume=abc", "--session-id=z"]), ["--model=m"])

    def test_bare_resume_picker(self):
        self.assertEqual(core.filter_args(["--resume", "--model", "m"]), ["--model", "m"])

    def test_unknown_long_flag_pair_kept(self):
        self.assertEqual(core.filter_args(["--future-flag", "v"]), ["--future-flag", "v"])

    def test_subagent_style_argv(self):
        argv = ["--settings", "/t/s.json", "--session-id", "sid", "--name", "claude-1", "--model", "sonnet",
                "--permission-mode", "auto", "--append-system-prompt", "long text"]
        self.assertEqual(
            core.filter_args(argv),
            ["--settings", "/t/s.json", "--name", "claude-1", "--model", "sonnet",
             "--permission-mode", "auto", "--append-system-prompt", "long text"],
        )


class SessionId(unittest.TestCase):
    def test_flags(self):
        self.assertEqual(core.session_id_from_argv(["--resume", "abc"]), "abc")
        self.assertEqual(core.session_id_from_argv(["--session-id", "xyz"]), "xyz")
        self.assertEqual(core.session_id_from_argv(["--resume=q"]), "q")

    def test_none(self):
        self.assertIsNone(core.session_id_from_argv(["--model", "m"]))
        self.assertIsNone(core.session_id_from_argv(["--resume", "--model"]))


class FindClaude(unittest.TestCase):
    def test_finds_by_argv0(self):
        procs = [{"argv0": "node", "argv": ["node", "x"], "pid": 1}, {"argv": ["claude", "--model", "m"], "pid": 2}, {"pid": 3}]
        self.assertEqual(core.find_claude_process(procs)["pid"], 2)

    def test_absolute_path(self):
        self.assertEqual(core.find_claude_process([{"argv": ["/usr/bin/claude"], "pid": 5}])["pid"], 5)

    def test_none(self):
        self.assertIsNone(core.find_claude_process([{"argv": ["bash"], "pid": 1}]))
        self.assertIsNone(core.find_claude_process(None))


class ParseEnv(unittest.TestCase):
    def test_present(self):
        text = "claude --model m FOO=1 CLAUDE_CONFIG_DIR=/Users/u/.claude-work BAR=2"
        self.assertEqual(core.parse_config_dir_from_ps(text), "/Users/u/.claude-work")

    def test_absent(self):
        self.assertIsNone(core.parse_config_dir_from_ps("claude FOO=1"))
        self.assertIsNone(core.parse_config_dir_from_ps(""))

    def test_not_substring_of_other_var(self):
        self.assertIsNone(core.parse_config_dir_from_ps("claude X_CLAUDE_CONFIG_DIR=/a"))


class Launcher(unittest.TestCase):
    def test_work(self):
        self.assertEqual(core.launcher_for_config_dir(PROFILES, "/Users/u/.claude-work"), "work-claude")

    def test_unset_is_personal(self):
        self.assertEqual(core.launcher_for_config_dir(PROFILES, None, home="/Users/u"), "personal-claude")

    def test_trailing_slash(self):
        self.assertEqual(core.launcher_for_config_dir(PROFILES, "/Users/u/.claude-work/"), "work-claude")

    def test_unknown(self):
        self.assertIsNone(core.launcher_for_config_dir(PROFILES, "/other"))


class BuildCommand(unittest.TestCase):
    def test_resume(self):
        self.assertEqual(
            core.build_command("work-claude", "sid", ["--model", "m"], True, "/p", "/p"),
            "clear && work-claude --resume sid --model m",
        )

    def test_fresh(self):
        self.assertEqual(core.build_command("work-claude", "sid", ["--model", "m"], False, "/p", "/p"), "clear && work-claude --model m")

    def test_cd_prefix_quoted(self):
        self.assertEqual(
            core.build_command("personal-claude", "s", [], True, "/my dir", "/home"),
            "clear && cd '/my dir' && personal-claude --resume s",
        )

    def test_args_quoted(self):
        self.assertEqual(
            core.build_command("personal-claude", None, ["--append-system-prompt", "a b"], False),
            "clear && personal-claude --append-system-prompt 'a b'",
        )


class ResolvePane(unittest.TestCase):
    def test_context_wins(self):
        ctx = json.dumps({"focused_pane_id": "w1:p2"})
        self.assertEqual(core.resolve_pane(ctx, {"HERDR_PANE_ID": "w9:p9"}), "w1:p2")

    def test_env_fallback(self):
        self.assertEqual(core.resolve_pane("{}", {"HERDR_PANE_ID": "w9:p9"}), "w9:p9")
        self.assertEqual(core.resolve_pane("not json", {"HERDR_PANE_ID": "w9:p9"}), "w9:p9")
        self.assertEqual(core.resolve_pane(None, {"HERDR_PANE_ID": "w9:p9"}), "w9:p9")

    def test_none(self):
        self.assertIsNone(core.resolve_pane(None, {}))


class SpawnRecord(unittest.TestCase):
    def test_kinds(self):
        self.assertTrue(core.is_spawn_record({"kind": "spawn"}))
        self.assertFalse(core.is_spawn_record({"kind": "session"}))
        self.assertFalse(core.is_spawn_record(None))


class DetectLauncherCmdTests(unittest.TestCase):
    def run_detect(self, stdout, returncode=0):
        proc = mock.Mock(stdout=stdout, returncode=returncode)
        with mock.patch.object(flow, "process_env_text", return_value=""), \
                mock.patch.object(flow, "claude_profiles", return_value=[]), \
                mock.patch.object(flow, "tool_env", return_value={}), \
                mock.patch.object(flow, "log"), \
                mock.patch.object(flow.subprocess, "run", return_value=proc):
            return flow.detect_launcher(1, "s1")

    def test_bare_path(self):
        self.assertEqual(self.run_detect("/a/work-claude\n"), "/a/work-claude")

    def test_quoted_with_resume(self):
        self.assertEqual(self.run_detect("'/a/work-claude' --resume s1\n"), "/a/work-claude")

    def test_path_with_space(self):
        self.assertEqual(self.run_detect("'/a b/work-claude' --resume s1\n"), "/a b/work-claude")

    def test_empty_output_aborts(self):
        with self.assertRaises(flow.Abort):
            self.run_detect("")


if __name__ == "__main__":
    unittest.main()
