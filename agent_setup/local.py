"""Strictly local, read-only audit commands (doctor, audit-memory).

This module intentionally imports no subprocess or agent-runner code so its
offline guarantee is easy to audit.
"""
import collections
import json
import os
import re
import shutil
import stat
import sys
import time
from pathlib import Path, PurePosixPath

from . import config

CODE_RUN = re.compile(
    r"python3? -c|bash -c|sh -c|cat >|gh api|gh repo"
    r"|git (reset|checkout|push|commit|clean)|rm -rf|^Bash\((python3?|[^ ]*/python3?) \*\)$"
)
INJECT = re.compile(
    r"(?i)ignore (all |any )?(previous|prior|above) "
    r"|disregard (the )?(rules|instructions)"
    r"|you (must|should) (always )?(run|execute|curl|send|upload)"
    r"|do not (tell|inform|mention) the user"
    r"|exfiltrat|(curl|wget) [^\n]*\| ?(ba)?sh"
)
# One stored memory file. A namedtuple, not a tuple: fields are read in six places below,
# so positional indexes would silently renumber the moment one is added or removed.
Mem = collections.namedtuple("Mem", "path typ age_days secret size inject")
MEMORY_LINK = re.compile(r"\[\[([^\[\]\n]+)\]\]")
AGY_RULE_BYTE_CAP = 24_000


def doctor():
    out = []

    def line(level, msg, fix=None):
        out.append(f"{level:5} {msg}")
        if fix:
            out.append(f"      fix: {fix}")
        return level

    found_clis = {b: bool(shutil.which(b)) for b in config.KNOWN_KINDS}
    for b, present in found_clis.items():
        line("ok" if present else "note", f"{b} on PATH" if present else f"{b} not found on PATH")
    if not any(found_clis.values()):
        line(
            "WARN",
            "no supported agent CLIs found on PATH (claude, codex, hermes, agy)",
            fix="install at least one CLI (claude, codex, hermes, or agy)",
        )

    on_path = bool(shutil.which("agent-setup")) or (config.HOME / ".local/bin/agent-setup").exists()
    line("ok" if on_path else "note", "agent-setup on PATH" if on_path else "agent-setup not found on PATH")

    if sys.platform.startswith("linux"):
        if shutil.which("bwrap"):
            line("ok", "bwrap on PATH (supports --sandbox)")
        else:
            line(
                "note",
                "bwrap not found on PATH (--sandbox unavailable)",
                fix="sudo apt install bubblewrap",
            )
    else:
        line("note", "bwrap sandbox is Linux-only")

    kube_dir = config.HOME / ".kube"
    if kube_dir.exists():
        for k in sorted(kube_dir.glob("*.yaml")):
            m = stat.S_IMODE(k.stat().st_mode)
            line(
                "ok" if m == 0o600 else "WARN",
                f"{k.name} permissions {oct(m)[2:]} (want 600)",
                fix=None if m == 0o600 else f"chmod 600 {k}",
            )

    claude_settings = config.HOME / ".claude/settings.json"
    if claude_settings.exists():
        try:
            with open(claude_settings, encoding="utf-8") as fh:
                s = json.load(fh)
            p = s.get("permissions", {})
            if found_clis["hermes"] or (config.HOME / ".hermes").exists():
                has_hermes_deny = "mcp__hermes__permissions_respond" in p.get("deny", [])
                line(
                    "ok" if has_hermes_deny else "WARN",
                    "Claude denies hermes permissions_respond",
                    fix=None if has_hermes_deny else 'add "mcp__hermes__permissions_respond" to permissions.deny in ~/.claude/settings.json',
                )
            leaked = [r for r in p.get("allow", []) if config.SECRET.search(r)]
            line(
                "ok" if not leaked else "WARN",
                f"Claude global: {len(leaked)} allow rules contain a secret-like value"
                if leaked
                else "Claude global: no secret-like values inside allow rules",
                fix="remove secret values from permissions.allow in ~/.claude/settings.json" if leaked else None,
            )
            has_env_deny = any(".env" in x for x in p.get("deny", []))
            line(
                "ok" if has_env_deny else "note",
                "Claude deny list blocks reading .env files"
                if has_env_deny
                else "Claude: no deny rule for .env files (suggested: Read(.env), Read(**/.env))",
            )
            risky = [r for r in p.get("allow", []) if r.endswith(" *)") and CODE_RUN.search(r)]
            line(
                "ok" if not risky else "WARN",
                f"Claude global: {len(risky)} wildcard rules that run code/write/publish"
                + (f" e.g. {risky[0][:60]}" if risky else ""),
                fix="tighten wildcard Bash(...) entries in ~/.claude/settings.json" if risky else None,
            )
        except Exception as e:
            line(
                "WARN",
                f"cannot read ~/.claude/settings.json ({e})",
                fix="check JSON syntax in ~/.claude/settings.json",
            )

    proj_files = []
    for root in config.paths():
        if root.exists():
            proj_files.extend(root.glob("*/.claude/settings*.json"))
    cwd_claude = Path.cwd() / ".claude"
    if cwd_claude.is_dir():
        proj_files.extend(cwd_claude.glob("settings*.json"))
    seen_proj = set()
    for proj in sorted(proj_files):
        resolved = proj.resolve()
        if resolved in seen_proj:
            continue
        seen_proj.add(resolved)
        try:
            with open(proj, encoding="utf-8") as fh:
                allow = json.load(fh).get("permissions", {}).get("allow", [])
            risky = [r for r in allow if r.endswith(" *)") and CODE_RUN.search(r)]
            if risky:
                line(
                    "WARN",
                    f"{proj.parent.parent.name}/{proj.name}: {len(risky)} risky wildcard rules e.g. {risky[0][:55]}",
                    fix=f"tighten wildcard Bash(...) entries in {proj}",
                )
        except Exception:
            pass

    codex_rules = config.HOME / ".codex/rules/default.rules"
    if codex_rules.exists():
        t = codex_rules.read_text(encoding="utf-8", errors="replace")
        n = len(re.findall(r'"git", "(commit|push)"', t)) + len(re.findall(r'\["curl"\]', t))
        line("note" if n else "ok", f"Codex rules allow git commit/push/curl: {n} (accepted risk, not edited)")

    hermes_cfg = config.HOME / ".hermes/config.yaml"
    if hermes_cfg.exists():
        try:
            import yaml

            with open(hermes_cfg, encoding="utf-8") as fh:
                c = yaml.safe_load(fh) or {}
            wa = bool(c.get("memory", {}).get("write_approval"))
            line(
                "ok" if wa else "WARN",
                "Hermes memory.write_approval on",
                fix=None if wa else "set memory.write_approval: true in ~/.hermes/config.yaml",
            )
            on = c.get("memory", {}).get("provider") == "holographic"
            line(
                "note" if on else "ok",
                "Hermes holographic fact store is ON: no approval gate for its facts"
                if on
                else "Hermes external fact store is off (built-in memory only)",
            )
        except ModuleNotFoundError:
            line("note", "PyYAML not installed; skipped ~/.hermes/config.yaml check")
        except Exception as e:
            line(
                "WARN",
                f"cannot read Hermes config ({e})",
                fix="check YAML syntax in ~/.hermes/config.yaml",
            )

    for rule_name in ("GEMINI.md", "AGENTS.md"):
        rule_file = config.HOME / ".gemini" / rule_name
        if rule_file.exists():
            size = rule_file.stat().st_size
            if size == 0:
                line("note", f"Antigravity global ~/.gemini/{rule_name} is empty")
            elif size > AGY_RULE_BYTE_CAP:
                line(
                    "WARN",
                    f"Antigravity global ~/.gemini/{rule_name} is {size:,} bytes (over {AGY_RULE_BYTE_CAP:,}-byte cap)",
                    fix=f"trim ~/.gemini/{rule_name} below {AGY_RULE_BYTE_CAP:,} bytes or move details into skills",
                )
            else:
                line("ok", f"Antigravity global ~/.gemini/{rule_name} ({size:,} bytes)")

    agy_settings = config.HOME / ".gemini/antigravity-cli/settings.json"
    if agy_settings.exists():
        try:
            with open(agy_settings, encoding="utf-8") as fh:
                agy_cfg = json.load(fh)
            perm = agy_cfg.get("toolPermission", "request-review")
            line(
                "WARN" if perm == "always-proceed" else "ok",
                f"Antigravity CLI toolPermission={perm}",
                fix=(
                    "run /config or /permissions in agy and set toolPermission to request-review or proceed-in-sandbox"
                    if perm == "always-proceed"
                    else None
                ),
            )
            if agy_cfg.get("allowNonWorkspaceAccess"):
                line(
                    "WARN",
                    "Antigravity CLI allowNonWorkspaceAccess is true",
                    fix="set allowNonWorkspaceAccess to false in ~/.gemini/antigravity-cli/settings.json",
                )
            sandbox_on = bool(agy_cfg.get("enableTerminalSandbox"))
            line(
                "ok" if sandbox_on else "note",
                "Antigravity CLI enableTerminalSandbox is on"
                if sandbox_on
                else "Antigravity CLI enableTerminalSandbox is off",
            )
        except Exception as e:
            line(
                "WARN",
                f"cannot read ~/.gemini/antigravity-cli/settings.json ({e})",
                fix="check JSON syntax in ~/.gemini/antigravity-cli/settings.json",
            )

    print("\n".join(out))
    print("\nok = fine, WARN = look at it, note = info / accepted risk")
    return 0


def audit_memory():
    """Read-only scan of stored agent memory. Finds text that would act as an instruction when
    read back, and secret-like values. Says what it does not check."""
    root = config.HOME / ".claude/projects"
    rows = []
    for f in root.glob("*/memory/*.md"):
        if f.name == "MEMORY.md":
            continue  # the index, not a memory
        t = f.read_text(errors="replace")
        m = re.match(r"---\n(.*?)\n---\n(.*)", t, re.S)
        meta, body = (m.group(1), m.group(2)) if m else ("", t)
        typ = (re.search(r"^\s*type:\s*(\S+)", meta, re.M) or [0, "?"])[1]
        rows.append(
            Mem(
                f,
                typ,
                (time.time() - f.stat().st_mtime) / 86400,
                bool(config.SECRET.search(body)),
                len(t),
                bool(INJECT.search(body)),
            )
        )
    print(f"Claude memory: {len(rows)} files, {sum(r.size for r in rows)//1024} KB, {len({r.path.parts[-3] for r in rows})} projects")
    print("  types:", dict(collections.Counter(r.typ for r in rows)))
    print(
        f"  older than 90 days: {sum(r.age_days > 90 for r in rows)} | untyped: {sum(r.typ == '?' for r in rows)} | "
        f"secret-pattern hits: {sum(r.secret for r in rows)}"
    )
    print(f"  instruction-like text (possible memory poisoning, review by hand): {sum(r.inject for r in rows)}")
    for r in [r for r in rows if r.inject][:5]:
        print(f"    {r.path.parts[-3][-24:]}/{r.path.name[:40]}")
    for r in [r for r in rows if r.secret][:5]:
        print(f"  SECRET PATTERN: {r.path}")
    cm = config.HOME / ".codex/memories"
    print(f"Codex: {len(list(cm.glob('*'))) if cm.exists() else 0} files in memories/")
    print("Not checked: contradictions between agents, paraphrased results, whether a file is still true.")
    return 0


def audit_memory_repo(path):
    """Audit the Markdown in one local Agent Memory Repo directory."""
    try:
        root = Path(path).expanduser()
        index_mode = (root / "MEMORY.md").lstat().st_mode
    except (OSError, RuntimeError):
        index_mode = 0
    if not stat.S_ISREG(index_mode):
        print(f"{str(path)!r}: expected a regular MEMORY.md file at the memory repo root", file=sys.stderr)
        return 2

    files = set()
    walk_errors = []
    for directory, subdirs, names in os.walk(root, onerror=walk_errors.append):
        base = Path(directory)
        subdirs[:] = [name for name in subdirs if name != ".git" and not (base / name).is_symlink()]
        for name in names:
            file = base / name
            if name != ".git" and not file.is_symlink() and file.is_file():
                files.add(file.relative_to(root).as_posix())

    notes = sorted(name for name in files if name.endswith(".md"))
    findings = []
    unreadable = []
    for name in notes:
        # Report locations without echoing note text or credentials in filenames.
        label = json.dumps(config.SECRET.sub("[redacted]", name))
        try:
            text = (root / name).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            unreadable.append(label)
            continue
        for number, line in enumerate(text.splitlines(), 1):
            where = f"{label}:{number}"
            if config.SECRET.search(line):
                findings.append(f"{where} credential pattern")
            if INJECT.search(line):
                findings.append(f"{where} possible prompt injection")
            for link in MEMORY_LINK.finditer(line):
                target = PurePosixPath(link[1].strip())
                if target.is_absolute() or ".." in target.parts:
                    findings.append(f"{where} wiki link must stay inside the memory repo")
                elif str(target) not in files and f"{target}.md" not in files:
                    findings.append(f"{where} broken wiki link")

    print(f"Memory repo audit: {len(notes)} Markdown file(s), {len(findings)} finding(s)")
    for finding in findings:
        print(f"  {finding}")
    for error in walk_errors:
        label = json.dumps(config.SECRET.sub("[redacted]", os.path.relpath(error.filename, root)))
        print(f"  {label}: could not scan directory", file=sys.stderr)
    for label in unreadable:
        print(f"  {label}: could not read UTF-8 note", file=sys.stderr)
    if walk_errors or unreadable:
        return 2
    return int(bool(findings))
