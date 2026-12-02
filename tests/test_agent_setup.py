"""Offline tests for agent-setup: no agent CLI is called and nothing leaves the machine."""
import importlib.machinery, importlib.util, os, subprocess, sys, tempfile, time, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "agent-setup"
loader = importlib.machinery.SourceFileLoader("agent_setup_mod", str(CLI))
spec = importlib.util.spec_from_loader("agent_setup_mod", loader)
M = importlib.util.module_from_spec(spec); loader.exec_module(M)


class Commands(unittest.TestCase):
    def test_claude_instance_has_model_and_role(self):
        c = M.agent_cmd("x", {"kind": "claude", "model": "opus", "role": "ROLE"}, "Q", "/tmp")
        self.assertEqual(c[0], "claude"); self.assertIn("opus", c); self.assertTrue(c[2].startswith("ROLE")); self.assertIn("--tools", c)

    def test_same_kind_twice_gives_two_agents(self):
        conf = {"agents": {"a": {"kind": "claude", "model": "haiku"}, "b": {"kind": "claude", "model": "sonnet"}}, "groups": {}}
        names = M.pick_names(conf, "a,b", None)
        self.assertEqual(names, ["a", "b"])

    def test_codex_is_read_only(self):
        c = M.agent_cmd("codex", {"kind": "codex"}, "Q", "/tmp")
        self.assertIn("read-only", c)

    def test_custom_template(self):
        c = M.agent_cmd("t", {"kind": "custom", "cmd": ["mytool", "--ask", "{prompt}"]}, "HELLO", "/tmp")
        self.assertEqual(c, ["mytool", "--ask", "HELLO"])

    def test_unknown_kind_and_names_exit(self):
        with self.assertRaises(SystemExit): M.agent_cmd("z", {"kind": "nope"}, "Q", "/tmp")
        with self.assertRaises(SystemExit): M.pick_names({"agents": {"a": {}}, "groups": {}}, "missing", None)
        with self.assertRaises(SystemExit): M.pick_names({"agents": {"a": {}}, "groups": {}}, None, "nogroup")


class Safety(unittest.TestCase):
    def test_secret_pattern(self):
        for bad in ("key sk-" + "a" * 20, "ghp_" + "b" * 20, "pass" + "word = hunter2hunter2", "Authorization: Bear" + "er " + "c" * 24):
            self.assertTrue(M.SECRET.search(bad), bad)
        self.assertFalse(M.SECRET.search("a normal sentence about passwords and keys"))

    def test_send_commands_refuse_without_yes(self):
        for args in (["ask", "x"], ["review", str(CLI)], ["diff-review", str(ROOT)], ["check", str(ROOT)]):
            with tempfile.TemporaryDirectory() as home:   # isolated HOME: no real config, no real logs
                r = subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "HOME": home})
            self.assertNotEqual(r.returncode, 0, args)
            self.assertNotIn("sending", r.stderr, args)

    def test_dry_run_sends_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            r = subprocess.run([sys.executable, str(CLI), "ask", "x", "--dry-run"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "HOME": home})
        self.assertEqual(r.returncode, 0); self.assertIn("would send", r.stdout)

    def test_log_records_metadata_not_text(self):
        with tempfile.TemporaryDirectory() as d:
            M.SENT = Path(d) / "sent.log"
            M.log_send("ask", ["a", "b"], "TOP SECRET SENTENCE")
            line = M.SENT.read_text()
            self.assertIn("a,b", line); self.assertIn("chars=19", line); self.assertNotIn("SECRET SENTENCE", line)


    def test_log_failure_does_not_abort(self):
        M.SENT = Path("/proc/forbidden/sent.log")
        M.log_send("ask", ["a"], "text")   # must not raise

    def test_check_logs_once(self):
        self.assertEqual(CLI.read_text().count('log_send("check"'), 1)


class Runtime(unittest.TestCase):
    def test_run_agent_never_raises(self):
        self.assertIn("timed out", M.run_agent(["sleep", "3"], 1)[0])
        self.assertIn("failed to start", M.run_agent(["no-such-command-xyz"], 1)[0])
        self.assertEqual(M.run_agent(["echo", "hi"], 5), ("ok", "hi\n"))

    def test_flow_marks_failures(self):
        with ThreadPoolExecutor(3) as ex:
            futs = {"a": ex.submit(lambda: ("ok", "x")), "b": ex.submit(lambda: ("timed out after 1s", "")),
                    "c": ex.submit(lambda: (False, "exit 1", "x")), "d": ex.submit(lambda: (True, "ok", "x"))}
            time.sleep(0.2)
            self.assertEqual([M.Flow.failed(futs[k]) for k in "abcd"], [False, True, True, False])

    def test_flow_silent_when_not_a_tty(self):
        fl = M.Flow("x", {})
        self.assertFalse(fl.on)

    def test_trial_log_and_report(self):
        with tempfile.TemporaryDirectory() as d:
            M.TRIAL = Path(d) / "t.jsonl"
            M.trial("log", "repeat thing", "repeat", "claude", "p", 14); M.trial("log", "mistake caught", "prevented", "codex", "p", 14)
            self.assertEqual(len(M.TRIAL.read_text().splitlines()), 2)
            with self.assertRaises(SystemExit): M.trial("log", "x", "badtype", "", "", 14)


class Handoff(unittest.TestCase):
    def test_flags_stale_handoff(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); run = lambda *a: subprocess.run(["git", "-C", str(d), *a], capture_output=True, check=True)
            run("init", "-q"); run("config", "user.email", "t@t"); run("config", "user.name", "t")
            (d / "a.txt").write_text("1"); run("add", "."); run("commit", "-q", "-m", "init")
            (d / ".claude/handoffs").mkdir(parents=True); h = d / ".claude/handoffs/2026-01-01-old.md"; h.write_text("old")
            os.utime(h, (time.time() - 3600, time.time() - 3600)); (d / "b.txt").write_text("new")
            import io, contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf): M.handoff(d, False)
            out = buf.getvalue()
            self.assertIn("STALE", out); self.assertIn("b.txt", out); self.assertIn("Decisions made (TODO)", out)


if __name__ == "__main__":
    unittest.main()
