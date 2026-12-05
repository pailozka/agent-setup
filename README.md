# agent-setup

Ask several coding agents the same question, have a *different* agent check each claim they make,
and keep a record of every byte that left the machine.

A single-file Python CLI (standard library only) that drives Claude Code, Codex and Hermes as
interchangeable workers.

## Why

Three things go wrong when you use a coding agent as a reviewer:

- **One model's answer carries one model's blind spots.** Two instances of the same model agreeing
  is not two opinions; it is the same opinion twice.
- **Agents assert things.** A finding that sounds specific ("this regex misses a blank line") is as
  likely to be invented as true. Acting on it without checking is how you ship a worse bug.
- **You do not know what you sent.** Every agent CLI ships your code to someone else's server, and
  none of them tell you what, how much, or when.

`agent-setup` answers each one with a mechanism rather than a disclaimer: fan the question out to
different vendors, make a second agent verify each issue against the source, and log every send.

## What it does

| Mechanism | How |
|---|---|
| **Fan-out across vendors** | The same prompt goes to every agent in a group, in parallel. Each answer is printed on its own — never averaged, never merged into a consensus. |
| **Cross-check** | `--verify` takes each issue an agent raised and hands it to a *different* agent, which must answer CONFIRMED, REFUTED or UNCLEAR **with a quote from the source**. With only two agents it says so, because then the "verifier" is just the other agent swapping places. |
| **A record of what left** | Nothing is sent without `--yes`. `--dry-run` prints the exact bytes first. Every send appends time, command, agents, size and a SHA to `~/.local/state/agent-setup/sent.log` — metadata only, never your text. |
| **A secret guard that fires first** | Text matching an API-key or token pattern aborts the command *before* the payload is printed or sent. |

## Install

No build, no dependencies. Python 3 and the agent CLIs you already have.

```bash
git clone git@github.com:pailozka/agent-setup.git ~/agent-setup
ln -s ~/agent-setup/agent-setup ~/.local/bin/agent-setup   # must be on PATH

agent-setup init      # detects installed agent CLIs, writes ~/.config/agent-setup/agents.json
agent-setup agents    # lists the agents and groups it found
agent-setup doctor    # health check: tools on PATH, risky auto-approve rules, file permissions
```

`init` only proves a CLI exists on PATH, not that it is logged in. Prove that with one
`agent-setup ask "hello" --dry-run`, then one real send.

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

The honest other half: of roughly fifteen findings across two rounds, about half were wrong or
already handled. Hermes was right about two out of five. **That is the reason `--verify` exists and
the reason each answer is printed separately** — the output is a set of leads to check, not a verdict
to apply.

Look before you send. `--dry-run` prints the literal payload:

```
$ agent-setup diff-review . --range HEAD~1..HEAD --dry-run
would send a 34234-char diff of agent-setup to claude, codex, hermes
--- payload (34496 chars, sha 2889b1f363e2) ---
You are a read-only code reviewer. Do not use tools. Below is a git diff. List at most 5 problems:
bugs, risky changes, missing tests, anything that looks unintended. One line each:
'SEVERITY(high/med/low) | file or hunk | why'. If none, say NONE.

=== DIFF ===
diff --git a/README.md b/README.md
...
... [33596 chars hidden; use --full] ...
--- end payload ---
```

## Commands

| Command | What it does | Sends data out? |
|---|---|---|
| `ask "Q" --yes` | one decision question to every agent; prints each pick, reason, risk and what it could not verify | yes: the question |
| `review FILE --yes` | one file to every agent; up to 5 problems each | yes: the file |
| `diff-review [DIR] [--range A..B] --yes` | every agent critiques your uncommitted diff | yes: the diff |
| `check PROJECT --yes` | do the agents actually *load* a project's `AGENTS.md`? Each must quote its bold rules back without opening files | yes: the project's rules |
| `audit-memory` | scans stored agent memory for instruction-like text (possible memory poisoning), secret patterns, and counts by type and age | no |
| `delegate DIR "task" --yes` | runs one agent on a task in a throwaway Git worktree; shows the diff, never merges or commits | yes: the task, plus whatever the agent reads |
| `doctor` | setup health: tools, permission drift across projects, memory settings | no |
| `init`, `agents`, `log [N]` | config and the send log | no |

Modifiers: `--dry-run` (print the payload instead of sending), `--full` (don't truncate it),
`--verify` on `review`/`diff-review`, `--repeat N` on `ask`/`review` (run N times and report which
answers changed between runs — a cheap check on how stable an opinion is),
`--group NAME` / `--agents a,b,c`.

Day-to-day guide: [USAGE.md](USAGE.md).

## Agents are instances, not tools

An *agent* is a name plus a CLI kind, not a vendor. One Claude Code install can be three agents with
different models and roles, which is how you get a cheap first pass and a skeptical second one from
the same subscription:

```json
{"agents": {"claude-haiku":   {"kind": "claude", "model": "haiku"},
            "claude-skeptic": {"kind": "claude", "model": "sonnet",
                               "role": "You are a skeptical methodologist."},
            "codex":          {"kind": "codex"}},
 "groups":  {"default": ["claude-haiku", "codex"],
             "trio":    ["claude-haiku", "claude-skeptic", "codex"]}}
```

Kinds: `claude`, `codex`, `hermes`, `dsh`, or `custom` with a `cmd` list containing `{prompt}`.
Config lives in `~/.config/agent-setup/agents.json`, outside this repo.

Instances of one model share blind spots, so their agreement is weaker evidence than agreement
across vendors. For anything that matters, mix: `--agents claude-opus-impl,codex,hermes`.

## What the safety guarantees do not cover

`--dry-run` shows the text *this tool* hands over. It cannot show what an agent opens by itself
afterwards. Claude is launched with no tools (`--tools ""`) and Hermes with one toolset, but **Codex
gets a read-only OS sandbox, which blocks writes and not reads** — so a Codex call can open other
files on this machine and send what it reads to OpenAI. "Do not use tools" in a prompt is a request,
not a lock.

The "sends data out" column is therefore a lower bound for every command that uses Codex, and the
real reach is untested. For anything private, use an Anthropic-only group.

Other limits, stated rather than hidden:

- `check` proves the rules were loaded. It does not prove they are followed.
- `--verify` is a heuristic. A verifier from the same model family shares the blind spot.
- The send log records *attempts*, not deliveries, and its hash covers the raw input, not the
  wrapper prompt around it.
- Agreement between agents is evidence. It is not proof.

## Repo layout

| Path | What |
|---|---|
| `agent-setup` | the CLI — 564 lines, one file, standard library only |
| `tests/test_agent_setup.py` | 30 offline tests; no agent CLI is ever called and `HOME` is isolated for the safety tests |
| `agents/` | Claude Code subagents (`reviewer.md`, `critic.md`), copies of the live files in `~/.claude/agents/` |
| `sync.sh` | copies those live files back into the repo |

```bash
python3 -m unittest discover -s tests     # 30 tests, offline, ~2s
```

Known shape problem: the CLI is still one 564-line file. Splitting it is not cosmetic — it would put
the local commands in a module that is *provably unable to send anything*, which one file cannot
offer.
