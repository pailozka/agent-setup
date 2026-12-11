"""Configuration, constants, and offline metadata helpers for agent-setup."""
import json
import os
import re
import shutil
import sys
from pathlib import Path

HOME = Path.home()
CONF = HOME / ".config/agent-setup/agents.json"
SENT = HOME / ".local/state/agent-setup/sent.log"
TIMEOUT = int(os.environ.get("AGENT_SETUP_TIMEOUT", "300"))
MAX = 40_000

SECRET = re.compile(
    r"(sk-[A-Za-z0-9]{12,}"
    r"|ghp_[A-Za-z0-9]{10,}"
    r"|AKIA[0-9A-Z]{12,}"
    r"|token-[a-z0-9]{5}:[A-Za-z0-9]{20,}"
    r"|(?<![\w-])\d{6,16}:[A-Za-z0-9_-]{30,}(?![\w-])"
    r"|Bearer [A-Za-z0-9._-]{16,}"
    r"|(?i:password|api[_-]?key|secret)\s*[:=]\s*['\"]?[A-Za-z0-9/+_-]{12,})"
)

DEFAULT_PATHS = {"project_roots": []}
DEFAULT_CONF = {
    "agents": {
        "claude": {"kind": "claude"},
        "hermes": {"kind": "hermes", "model": "gpt-oss-120b"},
        "codex": {"kind": "codex"},
        "agy": {"kind": "agy"},
    },
    "groups": {"default": ["claude", "hermes", "codex"]},
}
EXAMPLE_ROLES = {
    "skeptic": "You are a skeptical methodologist. Look for unsupported claims and hidden assumptions.",
    "implementer": "You are a careful implementer. Look for bugs, edge cases and missing tests.",
}
KNOWN_KINDS = ("claude", "codex", "hermes", "agy")


def paths():
    """The folders that hold your repos; configure in the 'paths' block of agents.json."""
    given = load_conf().get("paths")
    cfg = {**DEFAULT_PATHS, **(given if isinstance(given, dict) else {})}
    roots = cfg["project_roots"]
    if not roots:
        return []
    roots = [roots] if isinstance(roots, str) else roots
    return [Path(x).expanduser() for x in roots]


def load_conf():
    try:
        return json.loads(CONF.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_CONF


def pick_names(conf, agents, group):
    if agents is not None:
        names = [x.strip() for x in agents.split(",") if x.strip()]
        if not names:
            sys.exit("select at least one agent")
    elif group:
        if group not in conf.get("groups", {}):
            sys.exit(f"unknown group '{group}'; known: {', '.join(conf.get('groups', {}))}")
        names = conf["groups"][group]
    else:
        names = conf.get("groups", {}).get("default") or list(conf["agents"])
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        sys.exit(
            f"agent(s) named twice: {', '.join(dup)}; for several runs of one model, "
            "add separate entries to agents.json (e.g. claude-b)"
        )
    bad = [n for n in names if n not in conf["agents"]]
    if bad:
        sys.exit(f"unknown agent(s): {', '.join(bad)}; known: {', '.join(conf['agents'])}")
    return names


def default_verifiers(conf):
    raw = conf.get("verifiers")
    if not raw:
        return None
    text = ",".join(str(x) for x in raw) if isinstance(raw, list) else str(raw)
    return pick_names(conf, text, None)


def sandbox_config(conf):
    mode = conf.get("sandbox") or "off"
    if mode not in ("off", "bwrap"):
        sys.exit(f"unknown sandbox mode '{mode}' (use off or bwrap)")
    raw_hide = conf.get("sandbox_hide") or []
    entries = list(raw_hide) if isinstance(raw_hide, list) else [x for x in str(raw_hide).split(",") if x.strip()]
    env_hide = os.environ.get("AGENT_SETUP_SANDBOX_HIDE", "")
    if env_hide:
        entries.extend(x for x in env_hide.split(":") if x)
    return mode, [Path(str(p)).expanduser() for p in entries if str(p).strip()]


def agents_cmd():
    conf = load_conf()
    src = CONF if CONF.exists() else "built-in default (run `agent-setup init` to create a config)"
    print(f"config: {src}")
    for n, sp in conf["agents"].items():
        kind = sp.get("kind", n)
        exe = {"claude": "claude", "codex": "codex", "hermes": "hermes", "agy": "agy", "dsh": "dsh"}.get(kind) or (
            sp.get("cmd") or [""]
        )[0]
        print(
            f"  {n:18} kind={kind:7} model={sp.get('model', '-'):14} "
            f"role={'yes' if sp.get('role') else '-':3} "
            f"{'UNSANDBOXED ' if kind == 'dsh' else ''}"
            f"cli={'found' if exe and shutil.which(exe) else 'MISSING'}"
        )
    for g, m in conf.get("groups", {}).items():
        print(f"  group {g}: {', '.join(m)}")
    verifiers = conf.get("verifiers")
    if verifiers:
        items = verifiers if isinstance(verifiers, list) else [x.strip() for x in str(verifiers).split(",") if x.strip()]
        print(f"  verifiers: {', '.join(items)}")
    sandbox = conf.get("sandbox")
    if sandbox and sandbox != "off":
        print(f"  sandbox: {sandbox}")
    return 0


def init_cmd():
    if CONF.exists():
        print(f"{CONF} exists; not touched. Edit it, or delete it to start over.")
        return agents_cmd()
    have = {k: bool(shutil.which(k)) for k in KNOWN_KINDS}
    conf = {"agents": {}, "groups": {}, "paths": DEFAULT_PATHS}
    for k, ok in have.items():
        if ok:
            conf["agents"][k] = DEFAULT_CONF["agents"][k]
    conf["groups"]["default"] = list(conf["agents"])
    if have["claude"]:
        conf["agents"].update(
            {
                "claude-haiku": {"kind": "claude", "model": "haiku"},
                "claude-sonnet-skeptic": {"kind": "claude", "model": "sonnet", "role": EXAMPLE_ROLES["skeptic"]},
                "claude-opus-impl": {"kind": "claude", "model": "opus", "role": EXAMPLE_ROLES["implementer"]},
            }
        )
        conf["groups"]["claude-trio"] = ["claude-haiku", "claude-sonnet-skeptic", "claude-opus-impl"]
    CONF.parent.mkdir(parents=True, exist_ok=True)
    CONF.write_text(json.dumps(conf, indent=2) + "\n", encoding="utf-8")
    found = ", ".join(k for k, v in have.items() if v) or "(none)"
    print(
        f"wrote {CONF}\nfound CLIs: {found}\n"
        'A found CLI is not proof it works: run `agent-setup ask "hello" --dry-run`, then a real `ask`.'
    )
    return agents_cmd()


def show_log(n):
    if not SENT.exists():
        print("nothing sent yet")
        return 0
    print(f"{SENT} (metadata only, never the text):")
    print("".join(SENT.read_text(encoding="utf-8").splitlines(True)[-max(n, 1) :]), end="")
    return 0
