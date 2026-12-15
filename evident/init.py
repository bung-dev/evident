"""Evident setup helper. /evident:init uses it for the mechanical parts of setup.

  python <plugin>/evident/init.py status
  python <plugin>/evident/init.py apply [--scripts] [--config] [--gitignore] [--claude-md]

Run it from the plugin's copy (the skill gives the path). status prints a JSON report of what is in place.
apply makes the selected changes; each one is safe to repeat.
  --scripts    copy the workflow scripts and templates into .claude/evident/ of the project, or refresh them
               (so the checks also run outside Claude Code: in CI, or by a teammate without the plugin)
  --config     copy templates/evident.json to .claude/evident.json if it does not exist yet
  --gitignore  add changes/ and .check/ to .gitignore if they are not ignored yet
  --claude-md  insert or refresh the workflow section in CLAUDE.md (only the text between the evident markers)
The guard hook needs no setup here: the plugin registers it (hooks/hooks.json).
Exit codes: 0 ok / 2 usage error
"""
import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

# No __pycache__ next to the scripts: an untracked file in the project would make the working tree dirty.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wfcommon as wc  # noqa: E402

SOURCE = Path(__file__).resolve().parent
TEMPLATES = SOURCE / "templates"
SCRIPTS_REL = ".claude/evident"
NOT_COPIED = {"tests", "hooks", "__pycache__"}  # tests stay with the plugin; the plugin registers the hooks itself
IGNORED = ["changes/", ".check/"]
MARK_START = "<!-- evident:start (managed by /evident:init; edit outside these markers) -->"
MARK_END = "<!-- evident:end -->"
BLOCK = re.compile(r"<!-- evident:start.*?-->.*?<!-- evident:end -->", re.S)
PLACEHOLDER = re.compile(r"<[^<>\n]+>")


def read_text(path):
    return Path(path).read_text(encoding="utf-8-sig")


def snippet_block(newline="\n"):
    body = read_text(TEMPLATES / "claude-md-snippet.md").strip()
    return newline.join([MARK_START, *body.splitlines(), MARK_END])


def norm(text):
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").strip().splitlines())


# ---------------------------------------------------------------- status
def config_status(root):
    path = wc.config_path(root)
    if not path.is_file():
        return {"exists": False}
    try:
        cfg = json.loads(read_text(path))
    except ValueError as e:
        return {"exists": True, "valid": False, "error": str(e)}
    left = sorted(set(PLACEHOLDER.findall(json.dumps(cfg, ensure_ascii=False))))
    return {"exists": True, "valid": True, "check_steps": len(cfg.get("check") or []),
            "services": sorted(cfg.get("services") or {}), "protected_paths": len(cfg.get("protected_paths") or []),
            "git_block": cfg.get("git_block") or [], "placeholders_left": left}


def claude_md_status(root):
    path = root / "CLAUDE.md"
    if not path.is_file():
        return "missing"
    m = BLOCK.search(read_text(path))
    if not m:
        return "absent"
    return "current" if norm(m.group(0)) == norm(snippet_block()) else "outdated"


def payload():
    """Files /evident:init copies into the project, as paths relative to this folder."""
    return sorted(p.relative_to(SOURCE).as_posix() for p in SOURCE.rglob("*")
                  if p.is_file() and not (set(p.relative_to(SOURCE).parts) & NOT_COPIED) and p.suffix != ".pyc")


def scripts_status(root):
    dest = root / SCRIPTS_REL
    if dest.resolve() == SOURCE:
        return {"state": "current", "note": "running from the project's own copy; nothing to compare with"}
    if not dest.is_dir():
        return {"state": "missing"}
    stale = [rel for rel in payload()
             if not (dest / rel).is_file() or (dest / rel).read_bytes() != (SOURCE / rel).read_bytes()]
    return {"state": "outdated", "files": stale} if stale else {"state": "current"}


def trust_accepted(root):
    """Best effort: whether Claude Code has a workspace-trust record for this folder (or a parent).

    Read from Claude Code's own state file, whose format is not a public contract. None means unknown.
    Claude Code holds back hooks from settings files and project agents in a folder whose trust was not accepted."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home())
    try:
        projects = json.loads(read_text(base / ".claude.json")).get("projects") or {}
    except (OSError, ValueError, AttributeError):
        return None
    seen = None
    for d in (root, *root.parents):
        entry = projects.get(d.as_posix()) or projects.get(str(d))
        if isinstance(entry, dict) and "hasTrustDialogAccepted" in entry:
            if entry["hasTrustDialogAccepted"]:
                return True
            seen = False
    return seen


def cmd_status(_a):
    root = wc.repo_root()
    report = {
        "repo": root.as_posix(),
        "python": ".".join(map(str, sys.version_info[:3])),
        "bash_on_path": bool(shutil.which("bash")),
        "codex_on_path": bool(shutil.which("codex")),
        "scripts": scripts_status(root),
        "config": config_status(root),
        "gitignore": {p: wc.is_ignored(root, p + "probe") for p in IGNORED},
        "claude_md": claude_md_status(root),
        "workspace_trust": trust_accepted(root),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------- apply
def apply_scripts(root):
    dest = root / SCRIPTS_REL
    if dest.resolve() == SOURCE:
        return "kept: this is the project's own copy. Run the plugin's init.py to refresh it"
    written = []
    for rel in payload():
        src, dst = SOURCE / rel, dest / rel
        if dst.is_file() and dst.read_bytes() == src.read_bytes():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        written.append(rel)
    if not written:
        return f"kept: {SCRIPTS_REL}/ is current"
    return f"copied to {SCRIPTS_REL}/: " + ", ".join(written)


def apply_config(root):
    path = wc.config_path(root)
    if path.is_file():
        return f"kept: {path.name} already exists"
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TEMPLATES / "evident.json", path)
    return f"created: {path} (fill in the <...> placeholders)"


def apply_gitignore(root):
    missing = [p for p in IGNORED if not wc.is_ignored(root, p + "probe")]
    if not missing:
        return "kept: changes/ and .check/ are already ignored"
    path = root / ".gitignore"
    raw = path.read_bytes().decode("utf-8-sig") if path.is_file() else ""
    nl = "\r\n" if "\r\n" in raw else "\n"
    if raw and not raw.endswith(("\n", "\r")):
        raw += nl
    path.write_bytes((raw + nl.join(missing) + nl).encode("utf-8"))
    return "added to .gitignore: " + ", ".join(missing)


def apply_claude_md(root):
    path = root / "CLAUDE.md"
    raw = path.read_bytes().decode("utf-8-sig") if path.is_file() else ""
    nl = "\r\n" if "\r\n" in raw else "\n"
    block = snippet_block(nl)
    if BLOCK.search(raw):
        new = BLOCK.sub(lambda _m: block, raw, count=1)
        if new == raw:
            return "kept: the workflow section in CLAUDE.md is current"
        action = "refreshed the workflow section in CLAUDE.md"
    else:
        sep = "" if not raw else (nl if raw.endswith(("\n", "\r")) else nl * 2)
        new = raw + sep + block + nl
        action = ("added the workflow section to CLAUDE.md" if raw else "created CLAUDE.md with the workflow section")
    path.write_bytes(new.encode("utf-8"))
    return action


def cmd_apply(a):
    root = wc.repo_root()
    steps = [(a.scripts, apply_scripts), (a.config, apply_config), (a.gitignore, apply_gitignore), (a.claude_md, apply_claude_md)]
    if not any(on for on, _ in steps):
        raise wc.WfError("nothing selected. Pass at least one of --scripts --config --gitignore --claude-md", 2)
    for on, fn in steps:
        if on:
            print(fn(root))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Evident setup helper")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="print a JSON report of what is set up")
    p = sub.add_parser("apply", help="make the selected setup changes (safe to repeat)")
    p.add_argument("--scripts", action="store_true", help="copy or refresh the workflow scripts and templates in .claude/evident/")
    p.add_argument("--config", action="store_true", help="copy the evident.json template if there is no config yet")
    p.add_argument("--gitignore", action="store_true", help="ignore changes/ and .check/")
    p.add_argument("--claude-md", action="store_true", help="insert or refresh the workflow section in CLAUDE.md")
    a = ap.parse_args()
    return cmd_status(a) if a.cmd == "status" else cmd_apply(a)


if __name__ == "__main__":
    wc.main_guard(main)
