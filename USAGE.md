# agent-setup: how to use it

A command-line helper that asks several coding agents (Claude Code, Codex, Hermes, or several instances of one) the same thing and compares what they say.
It never commits, never deletes, and sends text out only when you pass `--yes`.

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
| Before committing | `agent-setup diff-review . --yes` | Three agents critique your uncommitted diff (refuses if it matches a secret pattern) |
| Check a text | `agent-setup review FILE --yes` | Up to 5 problems per agent |
| Friday | `agent-setup doctor` and `agent-setup audit-memory` | Permission drift; instruction-like text and secrets in stored agent memory |

You commit yourself. Read the answers side by side: where only one agent raised something, check it against the code or data.

## Commands
- `doctor` tools on PATH, kube file permissions, deny rule for Hermes approvals, risky wildcard rules in every project's settings, Codex git/curl rules, Hermes memory settings.
- `check PROJECT --yes` asks each agent to quote the first bold rules of the project's `AGENTS.md` without opening files. PASS means the rules were loaded, not that they are followed. One retry per agent.
- `ask "QUESTION" --yes`, `review FILE --yes`, `diff-review [DIR] [--range A..B] --yes` send text to the agents in a group.
- `delegate DIR "task" [--agent codex] --yes` runs one agent on a task in a throwaway Git worktree (HEAD only; your uncommitted changes are not copied), then shows the diff. Codex's OS sandbox stops it WRITING outside the worktree, but not reading elsewhere on the machine; Claude gets file tools only; Hermes is refused. It never merges or commits; the command to discard the worktree is printed.
- `--dry-run` on `ask`, `review` and `diff-review` prints the exact payload the agents would receive (wrapper prompt included; `--full` for all of it) and stops, so you see the text before sending. A secret-like value in the text stops the command before anything is shown or sent.
- `--verify` on `review` and `diff-review`: after the agents list issues, a different agent checks each one against the source and answers CONFIRMED, REFUTED or UNCLEAR with a quote. Needs two or more agents; one verifier per issue (max 6). A verifier of the same model family shares blind spots.
- `--repeat N` (1-5) on `ask` and `review` runs everything N times and reports which picks or issues changed between runs.
- `audit-memory` is local and read-only: it scans stored agent memory for instruction-like text (text that would act as an instruction when read back) and secret patterns, and counts files by type and age. It does not judge whether a stored fact is still true — it says so in its own output.
- `log [N]` what was sent where and when (metadata only, never the text).

## Where your projects live
`agents.json` has an optional `paths` block used by `doctor`:
```json
"paths": {"project_roots": ["~/Desktop/ll", "~/Desktop/cesnet"]}
```
Change `project_roots` to the folders that hold your repos. Missing or malformed values fall back to the default.


## Choosing agents
`ask`, `review` and `diff-review` use the `default` group. Pick others with `--group NAME` or `--agents a,b,c`.
Edit `~/.config/agent-setup/agents.json`: an agent is a name plus `kind` (`claude`, `codex`, `hermes`, `custom` with a `cmd` list using `{prompt}`), optional `model` and optional `role`. Kinds: `claude`, `codex`, `hermes`, `dsh` (DeepSeek Harness, headless profile; **not sandboxed by agent-setup**, so use it only on text you trust and keep it out of the default group), `custom`. One Claude install can be three agents with different models and roles (the `claude-trio` group `init` creates). Instances of one model share blind spots, so for important decisions mix vendors: `--agents claude-opus-impl,codex,hermes`.

## Safety rules built in
- Nothing is sent without `--yes`; `--dry-run` shows what would run.
- **What the preview does not cover.** `--dry-run` shows the text this tool hands over, not what an agent opens by
  itself afterwards. Claude runs with no tools at all (`--tools ""`) and Hermes with one toolset, but Codex only gets a
  read-only OS sandbox: that blocks writes, NOT reads, so it can open other files on this machine and send what it
  reads to OpenAI. "Do not use tools" in the prompt is a request, not a lock. How far it reaches is untested, so treat
  a Codex call as having access to your files.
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
