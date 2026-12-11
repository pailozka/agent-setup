# agent-setup: how to use it

A command-line helper for auditing agent memory and comparing answers from Claude Code, Codex, Hermes, and Antigravity (`agy`).
Commands that invoke agents prompt `[y/N]` in an interactive terminal or require `-y` / `--yes` in scripts.

## First time
```
agent-setup init       # detects installed agent CLIs, writes ~/.config/agent-setup/agents.json
agent-setup agents     # lists agents (kind, model, role) and groups
agent-setup doctor     # health check: tools found, risky auto-approvals, memory settings
```
A found CLI is not proof it works. Test with `agent-setup ask "hello" --dry-run`, then one real `ask`.

## A normal day
| When | Command | What you get |
|---|---|---|
| Doubt | `agent-setup ask "Option A or B? ..." --yes` | Each agent's pick, reason, risk and what it could not verify |
| Before committing | `agent-setup dr -v` (or `diff-review . --verify --yes`) | Findings grouped by location, verifier evidence, and review coverage |
| Check a text | `agent-setup review FILE --yes` | Up to 5 problems per agent |
| Check a file against a goal | `agent-setup review login.py --focus "Check Telegram signature validation and token logging" --yes` | Review the source against a specific goal. The goal and file share the size limit and secret screening. |
| Friday | `agent-setup doctor` and `agent-setup audit-memory` | Permission drift; instruction-like text and secrets in stored agent memory |

You commit yourself. Read the answers side by side: where only one agent raised something, check it against the code or data.

## Commands
- `doctor` checks installed CLIs (`claude`, `codex`, `hermes`, `agy`), `bwrap` availability, and configs that exist on your machine (Claude allow/deny rules, Codex rules, Hermes memory settings, Antigravity global rules and CLI settings, kube file permissions), printing a `fix:` line under warnings.
- `check PROJECT [--agents a,b | --group NAME] --yes` asks selected agents to quote the first bold rules of the project's `AGENTS.md` without opening files. PASS means the rules were loaded, not that they are followed. One retry per agent.
- `ask "QUESTION" [-y]`, `review FILE [-y]`, `diff-review [DIR] [--range A..B] [-y]` (alias `dr`) send text to the agents in a group.
- `diff-review` (`dr`) shows who raised each claim and lists reviewer failures under Coverage. Use `--verbose` to see each reviewer's full response. Use `-u` / `--include-untracked` on a working-tree review to include new, non-ignored UTF-8 text files. Check Coverage for any files skipped.
- `delegate DIR "task" [--agent codex] [-y]` runs one agent on a task in a throwaway Git worktree (HEAD only; your uncommitted changes are not copied), then shows the diff. Codex's OS sandbox stops it WRITING outside the worktree, but not reading elsewhere on the machine; Claude gets file tools only; Hermes is refused. It never merges or commits; the command to discard the worktree is printed.
- `--sandbox [bwrap|off]` on `ask`, `review`, and `diff-review` (`dr`) wraps each agent call in a Linux `bubblewrap` (`bwrap`) namespace that mounts `/` read-only and hides `~/.ssh`, `~/.aws`, `~/.kube`, `~/.gnupg`, session transcripts, the target repo/file directory, and paths in `"sandbox_hide"` / `AGENT_SETUP_SANDBOX_HIDE`. Fails closed if `bwrap` is missing or on macOS. Unhidden folders in `$HOME` remain readable unless listed in `sandbox_hide`.
- `--dry-run` on `ask`, `review` and `diff-review` shows the prompt the CLI builds. Add `--full` to see the entire prompt. A configured agent role can add text when the agent launches. A credential pattern in the input stops the command before preview or send.
- Use `-v` / `--verify` to cross-check claims with `"verifiers"` from `agents.json` (if set) or reviewers from the first pass who did not report them. Use `--verifiers NAME[,NAME...]` to assign a separate pool explicitly. Both work on `review` and `diff-review` (`dr`). The scheduler checks up to six claims in severity order and shows the verifier and model-family relationship beside each verdict.
- `--repeat N` (1-5) on `ask` and `review` runs everything N times and reports which picks or issues changed between runs.
- `audit-memory` scans Claude Code project notes for possible prompt injection and credential patterns, and summarizes their age and type. It also counts Codex memory files.
- `audit-memory --repo DIR` checks `MEMORY.md` and nested Markdown notes in a shared memory repo. It reports possible prompt injection, credential patterns, and broken wiki links as file and line numbers. The audit is local and read-only. Exit codes are 0 for no findings, 1 for findings, and 2 for an incomplete scan.
- `log [N]` what was sent where and when (metadata only, never the text).

## Where your projects live
`agents.json` has an optional `paths` block used by `doctor` to scan project-level `.claude/settings*.json` files (defaults to `[]`, plus the current directory if it has `.claude/`):
```json
"paths": {"project_roots": ["~/projects", "~/work"]}
```
Change `project_roots` to the folders that hold your repos. Missing or malformed values fall back to `[]`.


## Choosing agents
`ask`, `review`, `diff-review` and `check` use the `default` group. Pick others with `--group NAME` or `--agents a,b,c`.
Edit `~/.config/agent-setup/agents.json`: an agent is a name plus `kind` (`claude`, `codex`, `hermes`, `agy`, `dsh`, or `custom` with a `cmd` list using `{prompt}`), optional `model`, optional `model_family`, and optional `role`. `dsh` (DeepSeek Harness, headless profile) is **not sandboxed by agent-setup**, so use it only on text you trust and keep it out of the default group. One Claude install can be three agents with different models and roles (the `claude-trio` group `init` creates). Instances of one model share blind spots, so for important decisions mix vendors: `--agents claude-opus-impl,codex,hermes,agy`.

## Safety rules built in
- Commands that invoke agents prompt `[y/N]` in a terminal or require `-y` / `--yes` non-interactively. Use `--dry-run` to preview supported commands.
- **What the preview does not cover.** `--dry-run` shows the text this tool hands over, not what an agent opens by
  itself afterwards. Claude runs with no tools at all (`--tools ""`) and Hermes with one toolset, while Codex
  (`--sandbox read-only`) and Antigravity (`agy -p --disable-slash-commands --sandbox`) restrict writes/shell commands,
  NOT file reads — so without `--sandbox` on Linux (`bwrap`), either can open other files on this machine and send
  what it reads to its provider. "Do not use tools" in the prompt is a request, not a lock. Treat non-`bwrap` Codex
  and `agy` calls as having read access to your files, and list extra private `$HOME` folders in `"sandbox_hide"` or
  `AGENT_SETUP_SANDBOX_HIDE` when using `--sandbox`.
- The send log records each attempt (time, command, agents, size, hash).
- `diff-review` refuses a diff that matches a secret pattern.
- The tool does not commit, push, delete or edit your projects.
- Animation shows only in a real terminal; `NO_COLOR=1` or `AGENT_SETUP_NO_ANIM=1` turns it off.

## Troubleshooting
| Problem | Try |
|---|---|
| An agent shows ✘ or "timed out" | It may be rate-limited or logged out; set `AGENT_SETUP_TIMEOUT=600`, run it by hand once |
| `check` FAIL | Run it again (it retries once); then ask the agent by hand what it was given |
| "unknown group/agent" | `agent-setup agents` lists valid names |
| Hermes answers without your rules | `check` uses project rules; Hermes has no global rules file of its own |

## Limits
Agreement between agents is evidence, not proof. `check` proves loading, not obedience. `--verify` is a heuristic. How far Codex can read beyond the payload is untested (see Safety).
Tests: `python3 -m unittest discover -s tests`.
