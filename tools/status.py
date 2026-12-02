#!/usr/bin/env python3
"""Read-only morning status: repos active in the last N days -> branch, changed files, newest handoff, first open vault action."""
import re, shlex, subprocess, sys, time
from pathlib import Path

DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
import json
try: _cfg = json.load(open(Path.home() / ".config/agent-setup/agents.json")).get("paths")
except Exception: _cfg = None
_cfg = _cfg if isinstance(_cfg, dict) else {}
ROOTS = [Path(x).expanduser() for x in _cfg.get("project_roots", ["~/Desktop/ll", "~/Desktop/cesnet"])]
NOTES = Path(_cfg.get("vault_projects", "~/vaults/ll-pc/01 Projects")).expanduser()

def git(repo, *a):
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""

def norm(s): return re.sub(r"[^a-z0-9]", "", s.lower())

notes = {norm(p.stem): p for p in NOTES.glob("*.md")} if NOTES.exists() else {}

# repo folder -> vault note, where the names differ
ALIASES = {
    "tmprot-manuscript-results": "TmProt Predictor",
    "tmprot-github-release": "TmProt Predictor",
    "tmprot-huggingface": "TmProt Predictor",
    "hpc_eff": "ThrottlePoint Wattnet",
    "virtual_lab": "Virtual Lab (LL)",
    "global-skills-mcp": "Shared Agent Skills",
}

SEEN = {}

def first_action(repo):
    n = norm(ALIASES.get(repo.name, repo.name))
    note = notes.get(n) or next((p for k, p in notes.items() if n in k or k in n), None)
    if not note: return "no vault note matched"
    if note.stem in SEEN: return f"same note as {SEEN[note.stem]}"
    SEEN[note.stem] = repo.name
    txt = note.read_text(errors="ignore")
    m = re.search(r"Next actions.*?\n((?:.*\n)*?)(?=\n## |\Z)", txt)
    for line in (m.group(1) if m else txt).splitlines():
        if re.match(r"\s*- \[ \]", line):
            return re.sub(r"\s*- \[ \]\s*", "", line)[:95]
    return "no open action"

rows, cutoff = [], time.time() - DAYS * 86400
for root in ROOTS:
    for repo in sorted(root.glob("*")):
        if not (repo / ".git").exists(): continue
        ts = git(repo, "log", "-1", "--format=%ct")
        if not ts or int(ts) < cutoff: continue
        hs = sorted((repo / ".claude" / "handoffs").glob("*.md"), key=lambda p: p.stat().st_mtime) if (repo / ".claude" / "handoffs").exists() else []
        rows.append((int(ts), repo.name, git(repo, "branch", "--show-current") or "?",
                     len(git(repo, "status", "--short").splitlines()),
                     hs[-1].name[:42] if hs else "-", repo))
for ts, name, br, dirty, h, repo in sorted(rows, key=lambda r: r[0], reverse=True):
    act = first_action(repo)
    print(f"{name}  [{br}]  changed={dirty}  last={time.strftime('%m-%d', time.localtime(ts))}\n   handoff: {h}\n   next: {act}\n   run:  agent-setup start {shlex.quote(str(repo))}")
print(f"\n{len(rows)} repos with commits in the last {DAYS} days. Read-only.")
