# agent-setup

A Python CLI that audits agent memory locally and runs parallel reviews with Claude Code, Codex,
Hermes, and Antigravity (`agy`).

## What it does

| Mechanism | How |
|---|---|
| **Memory audit** | Scan Claude Code project memory or a shared Agent Memory Repo for credential patterns and possible prompt injection. The shared repo audit also checks wiki links. |
| **Fan-out across vendors** | The same review input goes to every agent in a group, in parallel. Diff reviews group findings by location, identify the reviewers who raised each claim, and show full responses with `--verbose`. |
| **Cross-check** | `--verify` asks a different agent to check eligible findings against the source. Diff reviews show verdicts and identify findings that received no verdict. |
| **Send preview and log** | Commands that invoke agents require `--yes`. Use `--dry-run` on `ask`, `review`, or `diff-review` to preview the prompt the CLI builds. The send log stores metadata such as time, agent names, input size, and hash. |
| **Credential checks** | `ask`, `review`, and `diff-review` check their input for known credential patterns before preview or send. |

## Install

Python 3 is enough for the local memory audit. Install the agent CLIs you want to use for reviews.

```bash
git clone https://github.com/pailozka/agent-setup.git ~/agent-setup
pipx install ~/agent-setup          # or: uv tool install ~/agent-setup

# Or without pipx (stdlib only, no packaging step):
mkdir -p ~/.local/bin
ln -s ~/agent-setup/agent-setup ~/.local/bin/agent-setup   # must be on PATH

agent-setup init      # detects installed agent CLIs, writes ~/.config/agent-setup/agents.json
agent-setup agents    # lists the agents and groups it found
agent-setup doctor    # health check: tools on PATH, risky auto-approve rules, file permissions
```

`init` checks which CLIs are on PATH. Use `agent-setup ask "hello" --yes` to test a live connection.

## Audit a shared memory repo

```bash
agent-setup audit-memory --repo ~/project-memory
```

Point this at a local directory with a `MEMORY.md` entry file. The audit checks UTF-8 Markdown
notes for credential patterns, possible prompt injection, and broken root-relative wiki links.
Links can point to Markdown notes or regular files. The audit skips symlinks and Git metadata.
Findings show file and line numbers. The audit runs locally and is read-only.

The exit code is 0 for a complete scan with no findings, 1 for a complete scan with findings,
and 2 when the scan is incomplete. See the [Agent Memory Repo format](https://github.com/AgentMemoryRepo/agentmemoryrepo/blob/main/SPEC.md).

## A worked example

This is the run the tool was built for. I had just written eleven fixes to this CLI, tested them,
and believed they were done. Then I sent the diff out:

```bash
$ agent-setup diff-review . --agents codex,hermes --verify --yes
```

**Codex found seven defects in code I had written and tested myself** — three of them bugs I had
introduced earlier in that same session. One of Hermes' findings reversed a fix I had written an
hour before: my containment check called `resolve()`, which follows symlinks, so a real file living
inside the repo was reported missing.

Of roughly fifteen findings across two rounds, about half were wrong or already handled.
Hermes was right about two out of five. Use `--verify` and check the cited lines before applying a finding.

Use `--dry-run` to see the review input before sending.

```
$ agent-setup diff-review . --range HEAD~1..HEAD --dry-run
would send 34234 chars of review input from agent-setup to claude, codex, hermes
--- payload (...) ---
...
=== DIFF ===
diff --git a/README.md b/README.md
...
... [use --full to show the whole review input] ...
--- end payload ---
```

## Commands

| Command | What it does | Sends data out? |
|---|---|---|
| `ask "Q" [-y]` | one decision question to every agent; prints each pick, reason, risk and what it could not verify | yes: the question |
| `review FILE [-y]` | one file to every agent; up to 5 problems each | yes: the file |
| `diff-review [DIR] [--range A..B] [-u] [-v] [-y]` | alias `dr`; groups findings by location and reports reviewer status and skipped files | yes: the diff and opted-in untracked text |
| `check PROJECT [-y]` | do the agents actually *load* a project's `AGENTS.md`? Each must quote its bold rules back without opening files | yes: the project's rules |
| `audit-memory [--repo DIR]` | audits Claude Code project memory by default, or audits the specified shared memory repo | no |
| `delegate DIR "task" [-y]` | runs one agent on a task in a throwaway Git worktree; shows the diff, never merges or commits | yes: the task, plus whatever the agent reads |
| `doctor` | setup health: tools, permission drift across projects, memory settings, actionable `fix:` lines | no |
| `init`, `agents`, `log [N]` | config and the send log | no |

Interactive terminals prompt `[y/N]` before sending; non-interactive scripts require `-y` / `--yes`.
Modifiers: `--dry-run` (print the payload instead of sending), `--full` (don't truncate it),
`-v`/`--verify` on `review`/`diff-review` (uses `"verifiers"` from `agents.json` if configured),
`--sandbox [bwrap|off]` on `ask`/`review`/`diff-review` (Linux `bubblewrap` read-isolation),
`--repeat N` on `ask`/`review` (run N times and report which
answers changed between runs — a cheap check on how stable an opinion is),
`--group NAME` / `--agents a,b,c`.

For a working-tree diff, pass `-u` / `--include-untracked` to include new, non-ignored UTF-8 text files.
The Coverage section lists included and skipped untracked files and any binary changes whose contents were skipped.
Pass `--verbose` to see each diff reviewer's full response.

Day-to-day guide: [USAGE.md](USAGE.md).

## Agents are instances, not tools

An *agent* is a name plus a CLI kind, not a vendor. One Claude Code install can be three agents with
different models and roles, which is how you get a cheap first pass and a skeptical second one from
the same subscription:

```json
{"agents": {"claude-haiku":   {"kind": "claude", "model": "haiku"},
            "claude-skeptic": {"kind": "claude", "model": "sonnet",
                               "role": "You are a skeptical methodologist."},
            "codex":          {"kind": "codex"},
            "agy":            {"kind": "agy"}},
 "groups": {"default": ["claude-haiku", "codex"],
            "trio":    ["claude-haiku", "claude-skeptic", "codex"]},
 "verifiers": ["agy"],
 "sandbox": "bwrap",
 "sandbox_hide": ["~/private-notes"]}
```

Optional top-level `"verifiers": ["agy"]` sets the default verification pool used when `-v` / `--verify` is passed without `--verifiers`. Optional `"sandbox": "bwrap"` enables Linux `bubblewrap` read-isolation by default, and `"sandbox_hide"` (or colon-separated `AGENT_SETUP_SANDBOX_HIDE`) hides extra folders from sandboxed agents.

Kinds: `claude`, `codex`, `hermes`, `agy`, `dsh`, or `custom` with a `cmd` list containing `{prompt}`.
Config lives in `~/.config/agent-setup/agents.json`, outside this repo.

Instances of one model share blind spots, so their agreement is weaker evidence than agreement
across vendors. For anything that matters, mix: `--agents claude-opus-impl,codex,hermes,agy`.

## Keep a verifier out of the first pass

```bash
agent-setup diff-review . --agents claude,hermes --verifiers codex --dry-run
```

`--verifiers` enables verification and assigns a separate pool for the second pass. In this example,
Claude and Hermes review the diff. Codex receives the source and one claim at a time, including
claims both reviewers raised. If you use `--verify` alone, the original reviewer group is also the
verifier pool. Both options work with `review FILE`.

A verifier never checks a claim it originally reported. The scheduler prefers agents that ran
successfully, then a different model family, then an agent held out of the first pass. Add
`"model_family": "my-family"` to an agent config to identify a custom or overridden backend.
Verdicts show the verifier and the known family relationship.

Verification checks up to six claims, starting with the highest severity. The CLI checks that
a confirmation or refutation cites text found in the source. Read the excerpt to see whether it
supports the verdict. The dry run names the reviewer and verifier pools before any sends.

## What the safety guarantees do not cover

`--dry-run` shows the prompt this tool builds. Individual agent roles can add text, and agents
may open files after launch. Claude is launched with no tools (`--tools ""`) and Hermes with one toolset,
while **Codex (`--sandbox read-only`) and Antigravity (`agy -p --disable-slash-commands --sandbox`)
constrain writes/shell execution, not file reads** — so without `--sandbox`, either can open other files
on this machine and send what it reads to its provider. "Do not use tools" in a prompt is a request, not a lock.

On Linux with `bubblewrap` (`bwrap`), pass `--sandbox` (or set `"sandbox": "bwrap"`) on `ask`, `review`, and `diff-review` to mount `/` read-only, mask `~/.ssh`, `~/.aws`, `~/.kube`, `~/.gnupg`, `~/.claude/projects`, `~/.codex/sessions`, the target repo/file directory, and any `sandbox_hide` / `AGENT_SETUP_SANDBOX_HIDE` paths with empty `tmpfs` mounts while keeping provider network access. Note that unhidden folders in `$HOME` stay readable unless listed in `sandbox_hide` (needed so user-installed CLIs in `~/.local/bin` and `~/.nvm` resolve), and `--sandbox` is Linux-only (macOS fails closed if `bwrap` is requested). For maximum isolation without `bwrap`, use a tool-disabled Claude group (`--agents claude`).

Other limits, stated rather than hidden:

- `check` proves the rules were loaded. It does not prove they are followed.
- `--verify` is a heuristic. A verifier from the same model family shares the blind spot.
- The send log records *attempts*, not deliveries, and its hash covers the raw input, not the
  wrapper prompt around it.
- Agreement between agents is evidence. It is not proof.

## Repo layout

| Path | What |
|---|---|
| `pyproject.toml` | stdlib-only package metadata (`pipx`/`uv tool` entry point) |
| `agent-setup` | thin executable shim for running from a checkout or symlink |
| `agent_setup/config.py` | config loading, secret patterns, `init`, `agents`, `log` |
| `agent_setup/local.py` | strictly offline, read-only audits (`doctor`, `audit-memory`); imports no `subprocess` or runners |
| `agent_setup/runners.py` | agent invocations (`ask`, `review`, `diff-review`, `--verify`, `check`, `delegate`) |
| `agent_setup/cli.py` | `argparse` CLI entry point |
| `tests/test_agent_setup.py` | offline tests with isolated `HOME` for safety and module-isolation checks |
| `agents/` | reusable example Claude Code subagents (`reviewer.md`, `critic.md`) |

```bash
python3 -m unittest discover -s tests
```
