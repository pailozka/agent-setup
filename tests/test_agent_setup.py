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

    def test_repeated_agent_name_is_refused(self):
        with self.assertRaises(SystemExit): M.pick_names({"agents": {"a": {}}, "groups": {}}, "a,a", None)

    def test_note_next_reads_open_actions_and_last_log_row(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "Note.md"
            p.write_text("## Next actions\n- [ ] first thing\n- [x] done thing\n- [ ] second thing\n\n"
                         "## Milestones / Log\n| 2026-01-01 | old row |\n| 2026-12-03 | newest row |\n")
            nxt, last = M.note_next(p)
            self.assertEqual(nxt, ["first thing", "second thing"])
            self.assertIn("newest row", last)

    def test_note_next_handles_no_note(self):
        self.assertEqual(M.note_next(None), ([], ""))

    def test_note_next_reads_a_numbered_list(self):
        """The Virtual Lab note numbers its actions; checkbox-only matching reported none at all."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "N.md"
            p.write_text("## ✅ Next actions\n1. find the model IDs\n2) renew Kerberos\n- plain bullet\n\n"
                         "## \U0001f4cc Milestones / Log\n| 2026-12-03 | row |\n")
            nxt, last = M.note_next(p)
            self.assertEqual(nxt, ["find the model IDs", "renew Kerberos", "plain bullet"])
            self.assertIn("row", last)

    def test_note_next_ignores_a_prose_mention_and_keeps_a_last_line_with_no_newline(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "N.md"
            p.write_text("Intro prose about Next actions in general.\n- decoy item\n\n"
                         "## Next actions\n- [ ] the real one")      # no trailing newline
            self.assertEqual(M.note_next(p)[0], ["the real one"])

    def test_note_next_skips_done_items_and_stops_at_the_next_heading(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "N.md"
            p.write_text("## Next actions\n- [ ] open one\n- [x] finished\n## Log\n- not an action\n")
            self.assertEqual(M.note_next(p)[0], ["open one"])


class VaultNote(unittest.TestCase):
    """vault_note used to return None for sibling repos of one project, silently dropping the note."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.notes = Path(self.tmp.name) / "notes"; self.notes.mkdir()
        for n in ("TmProt Predictor.md", "tmlit-mcp.md", "Virtual Lab (LL).md", "Shared Agent Skills.md"):
            (self.notes / n).write_text("x\n")
        self.repos = Path(self.tmp.name) / "repos"; self.repos.mkdir()
        self._paths, self._conf = M.paths, M.load_conf
        M.paths = lambda: ([self.repos], self.notes)
        M.load_conf = lambda: {"agents": {}, "groups": {}}
        self.addCleanup(lambda: (setattr(M, "paths", self._paths), setattr(M, "load_conf", self._conf)))

    def repo(self, name):
        p = self.repos / name; p.mkdir(exist_ok=True); return p

    def test_sibling_repos_share_a_note_via_prefix(self):
        for name in ("tmprot-manuscript-results", "tmprot-github-release", "tmprot-predictor"):
            self.assertEqual(M.vault_note(self.repo(name)).name, "TmProt Predictor.md", name)

    def test_exact_and_substring_still_win(self):
        self.assertEqual(M.vault_note(self.repo("tmlit-mcp")).name, "tmlit-mcp.md")
        self.assertEqual(M.vault_note(self.repo("virtual_lab")).name, "Virtual Lab (LL).md")

    def test_unrelated_repo_matches_nothing(self):
        self.assertIsNone(M.vault_note(self.repo("hpc_eff")))

    def test_a_prefix_match_is_reported_as_a_guess(self):
        note, how = M.match_note(self.repo("tmprot-manuscript-results"))
        self.assertEqual(note.name, "TmProt Predictor.md"); self.assertIn("GUESS", how)

    def test_an_exact_match_is_not_called_a_guess(self):
        self.assertNotIn("GUESS", M.match_note(self.repo("tmlit-mcp"))[1])

    def test_two_notes_tied_on_prefix_refuse_to_guess(self):
        (self.notes / "tmprot Other Thing.md").write_text("x\n")   # ties with "TmProt Predictor.md" at 6
        note, how = M.match_note(self.repo("tmprot-manuscript-results"))
        self.assertIsNone(note); self.assertIn("ambiguous", how); self.assertIn("agents.json", how)

    def test_explicit_map_overrides_matching(self):
        M.load_conf = lambda: {"agents": {}, "groups": {}, "paths": {"notes": {"agent-setup": "Shared Agent Skills.md"}}}
        self.assertEqual(M.vault_note(self.repo("agent-setup")).name, "Shared Agent Skills.md")

    def test_explicit_map_to_a_missing_file_returns_none(self):
        M.load_conf = lambda: {"agents": {}, "groups": {}, "paths": {"notes": {"agent-setup": "Nope.md"}}}
        self.assertIsNone(M.vault_note(self.repo("agent-setup")))

    def test_explicit_map_to_a_directory_is_refused_not_crashed(self):
        """A folder passes exists(), then note_next's read_text raised IsADirectoryError."""
        (self.notes / "Folder.md").mkdir()
        M.load_conf = lambda: {"agents": {}, "groups": {}, "paths": {"notes": {"agent-setup": "Folder.md"}}}
        note, how = M.match_note(self.repo("agent-setup"))
        self.assertIsNone(note); self.assertIn("not a readable file", how)
        self.assertEqual(M.note_next(note), ([], ""))


class VerifyPaths(unittest.TestCase):
    """verify searched only 3 folders up, so deep reports called existing files MISSING."""

    def test_path_relative_to_repo_root_found_from_four_levels_deep(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "repo"
            (root / "scripts").mkdir(parents=True)
            (root / "scripts" / "build_report.py").write_text("x\n")
            deep = root / "a" / "b" / "c" / "d"; deep.mkdir(parents=True)
            rep = deep / "report.md"; rep.write_text("See `scripts/build_report.py` for the numbers.\n")
            subprocess.run(["git", "init", "-q", str(root)], check=True, stdin=subprocess.DEVNULL)
            self.assertEqual(M.verify(str(rep)), 0)

    def test_search_stops_at_the_repo_root(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sub").mkdir()                          # above the root: must NOT count as found
            (Path(d) / "sub" / "outside.txt").write_text("x\n")
            root = Path(d) / "repo"; root.mkdir()
            rep = root / "report.md"; rep.write_text("See `sub/outside.txt` for details.\n")
            subprocess.run(["git", "init", "-q", str(root)], check=True, stdin=subprocess.DEVNULL)
            self.assertEqual(M.verify(str(rep)), 1)

    def test_dotdot_cannot_escape_the_repo_root(self):
        """Bounding the directories is not enough: '../' resolves out of the repo from any of them."""
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "secrets.txt").write_text("x\n")      # outside the repo, but reachable via ../
            root = Path(d) / "repo"; (root / "docs").mkdir(parents=True)
            rep = root / "docs" / "report.md"; rep.write_text("See `../../secrets.txt` for details.\n")
            subprocess.run(["git", "init", "-q", str(root)], check=True, stdin=subprocess.DEVNULL)
            self.assertEqual(M.verify(str(rep)), 1)          # MISSING, not a false PRESENT

    def test_under_rejects_escapes_and_accepts_inside(self):
        with tempfile.TemporaryDirectory() as d:
            top = Path(d) / "repo"; (top / "a").mkdir(parents=True)
            self.assertTrue(M.under(top / "a" / "f.py", top))
            self.assertFalse(M.under(top / "a" / ".." / ".." / "f.py", top))

    def test_under_keeps_a_symlink_that_lives_inside_the_repo(self):
        """resolve() followed the link out of the repo and reported an existing file as MISSING."""
        with tempfile.TemporaryDirectory() as d:
            outside = Path(d) / "elsewhere"; outside.mkdir(); (outside / "real.py").write_text("x\n")
            top = Path(d) / "repo"; top.mkdir()
            link = top / "linked.py"; link.symlink_to(outside / "real.py")
            self.assertTrue(M.under(link, top))

    def test_explicitly_relative_path_is_not_searched_in_ancestors(self):
        """`./missing.py` must mean the report's own folder, not any ancestor that happens to have it."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "repo"; (root / "docs").mkdir(parents=True)
            (root / "found.py").write_text("x\n")            # exists at the root, NOT next to the report
            rep = root / "docs" / "report.md"; rep.write_text("See `./found.py` here.\n")
            subprocess.run(["git", "init", "-q", str(root)], check=True, stdin=subprocess.DEVNULL)
            self.assertEqual(M.verify(str(rep)), 1)          # MISSING, because ./ means docs/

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


class Repeat(unittest.TestCase):
    def test_pick_extraction(self):
        self.assertEqual(M.pick_of("**Pick: B**, then A if B fails.\nReason"), "B")
        self.assertEqual(M.pick_of("Option A. Build it first"), "A")
        self.assertTrue(M.pick_of("some free text answer").startswith("some free text"))
        # real answers seen in a live run: all four chose A
        for real in ("**A** \u2014 Tests capture existing behavior", "A (tests before refactoring).\nReason", "**Pick: A** (tests first)", "A: write characterization tests"):
            self.assertEqual(M.pick_of(real), "A", real)
        self.assertNotEqual(M.pick_of("A reasonable approach is to wait"), "A")   # the article is not an option

    def test_ask_stability(self):
        same = [{"a": ("ok", "Pick: A")}, {"a": ("ok", "**Pick:** A because")}]
        diff = [{"a": ("ok", "Pick: A")}, {"a": ("ok", "Pick: B")}]
        self.assertIn("same pick", M.stability_ask(same)[0]); self.assertIn("differ", M.stability_ask(diff)[0])

    def test_review_stability(self):
        r1 = {"a": ("ok", "high | foo.py:3 | bug\nlow | bar.py | style")}
        r2 = {"a": ("ok", "high | foo.py:3 | bug")}
        line = M.stability_review([r1, r2])[0]
        self.assertIn("1 issue(s) in every run", line); self.assertIn("1 in only some runs", line)

    def test_clamp_and_dry_run(self):
        self.assertEqual((M.clamp(0), M.clamp(3), M.clamp(99)), (1, 3, 5))
        with tempfile.TemporaryDirectory() as home:
            r = subprocess.run([sys.executable, str(CLI), "ask", "x", "--dry-run", "--repeat", "3"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "HOME": home})
        self.assertIn("3 times each", r.stdout)


class Delegate(unittest.TestCase):
    def test_worktree_isolated_and_removable(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as repo:
            M.HOME = Path(home); repo = Path(repo)
            run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, check=True, text=True)
            run("init", "-q"); run("config", "user.email", "t@t"); run("config", "user.name", "t")
            (repo / "f.txt").write_text("1"); run("add", "."); run("commit", "-q", "-m", "i")
            wt, br = M.make_worktree(repo, "codex")
            (wt / "f.txt").write_text("changed in worktree")
            self.assertEqual((repo / "f.txt").read_text(), "1")          # the original is untouched
            self.assertTrue(br.startswith("agent/codex-"))
            run("worktree", "remove", "--force", str(wt)); run("branch", "-D", br)

    def test_refuses_hermes_secret_and_no_yes(self):
        with tempfile.TemporaryDirectory() as home:
            env = {**os.environ, "HOME": home}
            for args in (["delegate", str(ROOT), "t", "--agent", "hermes", "--yes"],
                         ["delegate", str(ROOT), "use key sk-" + "a" * 20, "--agent", "codex", "--yes"],
                         ["delegate", str(ROOT), "t", "--agent", "codex"]):
                r = subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
                self.assertNotEqual(r.returncode, 0, args)


class Verify(unittest.TestCase):
    def test_parse_verdict(self):
        self.assertEqual(M.parse_verdict("CONFIRMED | return total / len(values)")[0], "CONFIRMED")
        self.assertEqual(M.parse_verdict("**REFUTED** | max(lo, min(x, hi))")[0], "REFUTED")
        self.assertEqual(M.parse_verdict("noise\nUNCLEAR | missing tests")[0], "UNCLEAR")
        self.assertEqual(M.parse_verdict("I think it is fine")[0], "NO ANSWER")

    def test_issues_deduped_and_limited(self):
        res = {"a": ("ok", "high | f.py:1 | x\nhigh | f.py:1 | x again\n" + "\n".join(f"low | g.py:{i} | y" for i in range(10))),
               "b": ("ok", "high | f.py:1 | same issue from b"), "c": ("timed out", "")}
        issues = M.collect_issues(res)
        self.assertEqual(len(issues), 6); self.assertEqual(sum("f.py:1" in l for _, l in issues), 1)

    def test_verifier_is_never_the_author(self):
        names = ["a", "b", "c"]
        for w in names: self.assertNotEqual(M.verifier_for(w, names), w)

    def test_single_agent_cannot_verify(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): M.verify_claims({"a": ("ok", "high | f | x")}, "src", ["a"])
        self.assertIn("at least two agents", buf.getvalue())

    def test_dsh_kind_is_confined_to_a_folder(self):
        c = M.agent_cmd("d", {"kind": "dsh"}, "Q", "/tmp")
        self.assertEqual(c[:3], ["env", "-C", "/tmp"]); self.assertIn("headless", c)


class Preview(unittest.TestCase):
    def test_preview_truncates_and_full_shows_all(self):
        import io, contextlib
        big = "A" * 700 + "MIDDLE" + "B" * 1300
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): M.preview(big)
        self.assertIn("hidden; use --full", buf.getvalue()); self.assertNotIn("MIDDLE", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): M.preview(big, full=True)
        self.assertIn("MIDDLE", buf.getvalue())

    def test_dry_run_shows_the_payload_with_wrapper(self):
        with tempfile.TemporaryDirectory() as home:
            r = subprocess.run([sys.executable, str(CLI), "ask", "WHICH OPTION", "--dry-run"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "HOME": home})
        self.assertIn("WHICH OPTION", r.stdout); self.assertIn("You are advising on a decision", r.stdout)


class Paths(unittest.TestCase):
    def test_defaults_and_override(self):
        old = M.CONF
        try:
            with tempfile.TemporaryDirectory() as d:
                M.CONF = Path(d) / "agents.json"
                roots, vault = M.paths(); self.assertTrue(str(roots[0]).endswith("Desktop/ll"))
                M.CONF.write_text('{"agents": {}, "paths": {"project_roots": ["~/work"], "vault_projects": "~/notes/projects"}}')
                roots, vault = M.paths()
                self.assertEqual([r.name for r in roots], ["work"]); self.assertEqual(vault.name, "projects")
                for odd in ('{"agents": {}, "paths": null}', '{"agents": {}, "paths": {"project_roots": "~/one"}}'):
                    M.CONF.write_text(odd); roots, vault = M.paths(); self.assertTrue(roots)   # must not crash
        finally:
            M.CONF = old

    def test_status_script_survives_null_paths(self):
        with tempfile.TemporaryDirectory() as home:
            cfg = Path(home) / ".config/agent-setup"; cfg.mkdir(parents=True); (cfg / "agents.json").write_text('{"paths": null}')
            r = subprocess.run([sys.executable, str(ROOT / "tools/status.py"), "1"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "HOME": home})
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_secret_in_question_or_file_stops_before_preview(self):
        with tempfile.TemporaryDirectory() as home:
            env = {**os.environ, "HOME": home}; fake = "sk-" + "a" * 24
            r = subprocess.run([sys.executable, str(CLI), "ask", "my key is " + fake, "--dry-run"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
            self.assertNotEqual(r.returncode, 0); self.assertNotIn(fake, r.stdout + r.stderr)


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
