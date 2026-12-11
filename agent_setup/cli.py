"""CLI entry point for agent-setup."""
import argparse

from . import config, local, runners

DESCRIPTION = """agent-setup: ask several coding agents the same thing, then compare what they say.

  agent-setup ask "QUESTION" --yes           one decision question to every agent; prints each pick and its reason
  agent-setup review FILE --yes              one file to every agent; up to 5 problems each
  agent-setup review FILE --focus "TEXT" --yes  same, judged against a stated review goal
  agent-setup diff-review [DIR] [--range A..B] [-u] [-v] [-y]
                                             every agent critiques your uncommitted diff (alias: dr)
  agent-setup check PROJECT [-y]             do the agents actually load PROJECT's AGENTS.md? (quotes its bold rules back)
  agent-setup audit-memory                   scan stored agent memory for instruction-like text (memory poisoning) and secrets
  agent-setup audit-memory --repo DIR        check a shared memory repo for suspicious text, secrets and broken links
  agent-setup delegate DIR "task" [-y]       run one agent on a task in a throwaway Git worktree; shows the diff, never commits
  agent-setup doctor                         setup health: tools on PATH, risky auto-approve rules, file permissions
  agent-setup init                           detect installed agent CLIs, write ~/.config/agent-setup/agents.json
  agent-setup agents                         list configured agents (kind, model, role) and groups
  agent-setup log [N]                        what was sent where and when (metadata only, never the text)

Commands that invoke agents prompt [y/N] in an interactive terminal or require -y/--yes in scripts.
On ask, review and diff-review (dr), --dry-run previews the prompt that agent-setup builds, and a
matching secret pattern stops the command before preview or send.

-v/--verify on review and diff-review cross-checks findings against the source (uses "verifiers" in
agents.json if configured). Use --verifiers a,b to select the verification team explicitly.
--sandbox [bwrap|off] isolates agent reads on Linux with bubblewrap (hiding SSH/cloud keys, transcripts, and target repo).
--repeat N (1-5) on ask and review runs everything N times and reports which answers changed.

review, ask, diff-review and check accept --group NAME or --agents a,b,c: an "agent" is a named instance
(CLI kind + model + optional role text), so one CLI can be several agents, e.g. group claude-trio.
"""


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="agent-setup",
        description=DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("doctor")
    sub.add_parser("agents")
    sub.add_parser("init")
    lg = sub.add_parser("log")
    lg.add_argument("n", nargs="?", type=int, default=20)

    for name in ("check", "review"):
        c = sub.add_parser(name)
        c.add_argument("path")
        c.add_argument("-y", "--yes", action="store_true")
        c.add_argument("--dry-run", action="store_true")
        c.add_argument("--agents")
        c.add_argument("--group")
        if name == "review":
            c.add_argument("--repeat", type=int, default=1, help="run N times (1-5) and show what changed")
            c.add_argument("-v", "--verify", action="store_true", help="cross-check eligible claims against the source")
            c.add_argument("--verifiers", help="comma-separated verifier agents, implies --verify")
            c.add_argument("--full", action="store_true", help="with --dry-run, show the whole payload")
            c.add_argument("--focus", metavar="TEXT", help="review goal, kept separate from the file (counts toward the size limit)")
            c.add_argument(
                "--sandbox",
                nargs="?",
                const="bwrap",
                default=None,
                choices=("bwrap", "off"),
                help="isolate agent reads with Linux bubblewrap (bwrap) or disable configured sandbox (off)",
            )

    q = sub.add_parser("ask")
    q.add_argument("question")
    q.add_argument("-y", "--yes", action="store_true")
    q.add_argument("--dry-run", action="store_true")
    q.add_argument("--full", action="store_true")
    q.add_argument("--agents")
    q.add_argument("--group")
    q.add_argument("--repeat", type=int, default=1, help="run N times (1-5) and report which answers changed")
    q.add_argument(
        "--sandbox",
        nargs="?",
        const="bwrap",
        default=None,
        choices=("bwrap", "off"),
        help="isolate agent reads with Linux bubblewrap (bwrap) or disable configured sandbox (off)",
    )

    dr = sub.add_parser("diff-review", aliases=["dr"])
    dr.add_argument("dir", nargs="?", default=".")
    dr.add_argument("--range", help="review a Git range instead of working-tree changes")
    dr.add_argument("-y", "--yes", action="store_true")
    dr.add_argument("--dry-run", action="store_true")
    dr.add_argument("--agents")
    dr.add_argument("--group")
    dr.add_argument("-v", "--verify", action="store_true", help="ask a different agent to check each eligible claim")
    dr.add_argument("--verifiers", help="comma-separated verifier agents, implies --verify")
    dr.add_argument("--full", action="store_true", help="with --dry-run, show the whole payload")
    dr.add_argument("-u", "--include-untracked", action="store_true", help="include new UTF-8 text files in the working tree")
    dr.add_argument("--verbose", action="store_true", help="show each reviewer's full response")
    dr.add_argument(
        "--sandbox",
        nargs="?",
        const="bwrap",
        default=None,
        choices=("bwrap", "off"),
        help="isolate agent reads with Linux bubblewrap (bwrap) or disable configured sandbox (off)",
    )

    audit = sub.add_parser("audit-memory")
    audit.add_argument("--repo", metavar="DIR", help="audit a local Agent Memory Repo directory")

    dg = sub.add_parser("delegate")
    dg.add_argument("dir")
    dg.add_argument("task")
    dg.add_argument("--agent", default="codex")
    dg.add_argument("-y", "--yes", action="store_true")
    dg.add_argument("--dry-run", action="store_true")

    a = ap.parse_args(argv)
    if a.cmd is None:
        ap.print_help()
        return 0
    if a.cmd == "doctor":
        return local.doctor()
    if a.cmd == "delegate":
        return runners.delegate(a.dir, a.task, a.agent, a.yes, a.dry_run)
    if a.cmd in ("review", "diff-review", "dr"):
        conf = config.load_conf()
        names = config.pick_names(conf, a.agents, a.group)
        if a.verifiers is not None:
            verifiers = config.pick_names(conf, a.verifiers, None)
            verify = True
        elif a.verify:
            verifiers = config.default_verifiers(conf)
            verify = True
        else:
            verifiers = None
            verify = False
        if a.cmd in ("diff-review", "dr"):
            return runners.diff_review(
                a.dir,
                a.range,
                a.yes,
                a.dry_run,
                names,
                verify,
                a.full,
                include_untracked=a.include_untracked,
                verbose=a.verbose,
                verifiers=verifiers,
                conf=conf,
                sandbox=a.sandbox,
            )
        return runners.review(
            a.path,
            a.yes,
            a.dry_run,
            names,
            runners.clamp(a.repeat),
            verify,
            a.full,
            verifiers=verifiers,
            conf=conf,
            focus=a.focus,
            sandbox=a.sandbox,
        )
    if a.cmd == "audit-memory":
        return local.audit_memory_repo(a.repo) if a.repo is not None else local.audit_memory()
    if a.cmd == "check":
        conf = config.load_conf()
        names = config.pick_names(conf, a.agents, a.group)
        return runners.check(a.path, a.yes, a.dry_run, names, conf=conf)
    if a.cmd == "agents":
        return config.agents_cmd()
    if a.cmd == "log":
        return config.show_log(a.n)
    if a.cmd == "init":
        return config.init_cmd()
    if a.cmd == "ask":
        return runners.ask(
            a.question,
            a.yes,
            a.dry_run,
            config.pick_names(config.load_conf(), a.agents, a.group),
            runners.clamp(a.repeat),
            a.full,
            sandbox=a.sandbox,
        )
    ap.print_help()
    return 1
