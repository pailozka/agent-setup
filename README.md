# agent-setup

Plan and map for my agents. Local only, no remote. Tool folders stay where each agent expects them.

| What | Where |
|---|---|
| Shared skills (edit here) | `~/.agents/skills` |
| Claude rules, settings | `~/.claude` |
| Hermes config, memory | `~/.hermes` |
| Codex rules, config | `~/.codex` |
| Draft shared memory (not loaded) | `~/agent-memory-draft` |
| Skill discovery MCP (not connected) | `~/Desktop/ll/global-skills-mcp` |
| Morning status script | `~/.agents/skills/morning-status/status.py` |
| Project tracking | vault note `Shared Agent Skills` |

Rules: every change reviewed by me; agents never commit or push; no automatic memory writes.

## Tool: `agent-setup` (on PATH via `~/.local/bin`)
| Command | What it does | Sends data out? |
|---|---|---|
| *(no command)* | where you are: branch, changes, newest handoff, vault note, first open action, then the commands you probably want | no |
| `status [DAYS]` | repos, changed files, newest handoff, first open vault action | no |
| `doctor` | setup health: tools, key files, permission drift in every project | no |
| `check PROJECT --yes` | do Claude, Hermes and Codex load PROJECT's `AGENTS.md`? (asks each to quote its first bold rules; one retry) | yes: the project's rules |
| `review FILE --yes` | same file to the three agents, prints three critiques | yes: the file's text |
| `handoff [DIR] [--write]` | draft a handoff from git state and the vault note; flags a stale one | no |
| `diff-review [DIR] --yes` | the three agents critique your uncommitted diff (refuses on secret patterns) | yes: the diff |
| `audit-memory` | scan agent memory for size, age, numeric-heavy files, secret patterns | no |
| `verify FILE` | referenced paths exist? number paragraphs without a source? | no |
| `trial log/report` | two-week trial counter in `~/.local/state/agent-setup/` | no |
| `ask "Q" --yes` | decision question to the three agents | yes: the question |
| `delegate DIR "task" --yes` | one agent works in a throwaway Git worktree; shows the diff; never merges or commits | yes: the task and the files the agent reads |
| `start [DIR] [--agent auto\|claude\|codex\|hermes]` | start the main agent; auto = Claude, else Codex, else Hermes | no |

`--dry-run` on `check`, `review` and `start` shows what would run. Needs `**bold**` rule phrases in `AGENTS.md` for `check`.

Codex answers inside a read-only OS sandbox, which blocks writes but NOT reads: it can open other files on this machine
and send what it reads to OpenAI (Claude runs with no tools, Hermes with one toolset). The "sends data out" column is
therefore a lower bound for every command that uses Codex, and its real reach is untested.

Limits: Claude's real "usage out" message is a guess (pattern in `LIMIT`); `check` proves the rules were loaded, not that they are followed.

## Repo layout
| Path | What |
|---|---|
| `agent-setup` | the CLI (put it on PATH, e.g. a link in `~/.local/bin`) |
| `tools/status.py` | copy of `~/.agents/skills/morning-status/status.py`, which the CLI calls |
| `agents/` | Claude Code subagents `reviewer.md` and `critic.md` (live in `~/.claude/agents/`) |
| `sync.sh` | copies the live originals here; run before committing |

The originals stay where each tool expects them; this repo holds copies for history and backup.

## Agents are instances, not tools
`agent-setup init` writes `~/.config/agent-setup/agents.json` (outside this repo). An agent is a name plus a CLI kind
(`claude`, `codex`, `hermes` or `custom` with a `cmd` list using `{prompt}`), an optional `model` and an optional `role` text.
The same kind can appear several times, so one Claude Code install can be "claude 1, 2, 3" with different models and roles.

```json
{"agents": {"claude-haiku": {"kind": "claude", "model": "haiku"},
            "claude-skeptic": {"kind": "claude", "model": "sonnet", "role": "You are a skeptical methodologist."},
            "codex": {"kind": "codex"}},
 "groups": {"default": ["claude-haiku", "codex"], "trio": ["claude-haiku", "claude-skeptic", "codex"]}}
```
`agent-setup ask "Q" --group trio --yes` or `--agents claude-haiku,codex`. Copies of one model share blind spots, so their
agreement is weaker evidence than agreement between different vendors; the tool shows each answer and never an average.

## Trust: send log and tests
- Every command that sends text out prints `sending N chars (sha …) to: agents` and appends a metadata line (time, command, agents, size, hash; never the text) to `~/.local/state/agent-setup/sent.log`. Read it with `agent-setup log [N]`. It records attempts, not deliveries, and the hash covers the raw input, not the wrapper prompt.
- `python3 -m unittest discover -s tests` runs the offline tests (no agent CLI is called; HOME is isolated for the safety tests).
