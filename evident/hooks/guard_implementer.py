"""PreToolUse rules for the implementer subagent only.

plugin_guard.py applies them when the tool call comes from the evident:implementer subagent; they do not apply to the main
session (guard_main.py is for that). Run directly, this file applies them to whatever call it is given.
  - Bash/PowerShell: blocks commands that change git state (commit, push, merge, rebase, reset, checkout/switch, stash, ...).
    Commands handed to another shell (bash -c, cmd /c, powershell -Command, eval, Start-Process) and
    leading launchers (env, xargs, environment variable assignments) are unwrapped and checked too.
  - Edit/Write/NotebookEdit: blocks protected paths (protected_paths in evident.json plus evident.json itself)
When blocking, it returns exit code 2 and the reason on stderr (the Claude Code hook convention).
This hook prevents mistakes up front; it is not a security boundary. Calling git from a scripting language or editing files through Bash
is not fully covered here. impl_check end catches that after the fact (commits, branches/tags, remote-tracking branches, protected paths).
"""
import json
import os
import re
import sys
from pathlib import Path

# No __pycache__ next to the scripts: an untracked file in the project would make the working tree dirty.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_QUOTED = r"""(?:"[^"]*"|'[^']*'|\S+)"""
# Only look at git in "command position": start of line, after ; & | ( { newline $( `, after then/do/else, after find -exec, after the PowerShell call operator &.
# So strings inside arguments, like rg "git reset" docs or echo "git checkout", are not blocked.
GIT_CALL = re.compile(
    r"""(?:^|[;&|({\n`]|\$\(|\b(?:then|do|else)\s|-exec(?:dir)?\s)\s*(?:&\s*)?"""   # command position
    r"""(?:[A-Za-z_]\w*=(?:"[^"]*"|'[^']*'|\S*)\s+"""                                # env assignment: GIT_DIR=.git git ...
    r"""|(?:env|command|exec|nohup|time|sudo|winpty|start|call|xargs|wsl(?:\.exe)?)\s+(?:-\S+(?:\s+\d+)?\s+)*)*"""  # launchers
    r"""(?:"[^"\n]*[\\/]git(?:\.exe)?"|'[^'\n]*[\\/]git(?:\.exe)?'"""               # "C:/Program Files/Git/bin/git.exe"
    r"""|["']?(?:[^\s"';&|]*[\\/])?git(?:\.exe)?["']?)"""                            # git, "git", 'git', path/git.exe
    r"""((?:\s+(?:-[Cc]\s+""" + _QUOTED +                                            # global options: -C <dir>, -c <config>
    r"""|--(?:git-dir|work-tree|namespace|exec-path|super-prefix|config-env)(?:=|\s+)""" + _QUOTED +  # options that take a separate value
    r"""|--[\w-]+(?:=\S+)?|-[pP]))*)"""
    r"""\s+([\w-]+)([^;&|\n]*)""",                                                   # subcommand and the rest
    re.I)
# Command strings handed to another shell. The inner string is extracted and checked again.
SHELL_C = re.compile(r"""(?:^|[\s"'\\/;&|(])(?:bash|sh|zsh|dash|ksh)(?:\.exe)?["']?\s+(?:-[A-Za-z-]+\s+)*?-[A-Za-z]*c\s+"""
                     r"""(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|(\S+))""", re.I)
CMD_C = re.compile(r"""(?:^|[\s"'\\/;&|(])cmd(?:\.exe)?["']?\s+(?:/[A-Za-z][^\s/]*\s+)*?/[ck]\s+(.+)""", re.I | re.S)
PS_C = re.compile(r"""(?:^|[\s"'\\/;&|(])(?:powershell|pwsh)(?:\.exe)?["']?\s+(?:[^\n]*?\s)?-(?:c|command)\s+(.+)""", re.I | re.S)
PS_ENCODED = re.compile(r"""(?:^|[\s"'\\/;&|(])(?:powershell|pwsh)(?:\.exe)?["']?\s+(?:[^\n]*?\s)?-e(?:c|nc\w*)?\s+\S""", re.I)
EVAL = re.compile(r"""(?:^|[;&|(\n{]|\$\()\s*(?:eval|Invoke-Expression|iex)\s+(.+)""", re.I | re.S)
START_PROCESS = re.compile(r"""\b(?:Start-Process|saps)\b[^;|\n]*?["']?(?:[^\s"';&|]*[\\/])?git(?:\.exe)?["']?(?=[\s,;|]|$)([^;|\n]*)""", re.I)

BLOCKED = {"commit", "push", "pull", "fetch", "merge", "rebase", "reset", "revert", "cherry-pick", "am", "apply",
           "tag", "checkout", "switch", "restore", "clean", "update-ref", "filter-branch", "filter-repo",
           "replace", "notes", "gc", "prune", "symbolic-ref", "bisect"}
SAFE_SUB_ARGS = {"stash": ("list", "show"), "worktree": ("list",)}
BRANCH_WRITE = re.compile(r"(?:^|\s)(?:-[dDmMfcC]|--delete|--move|--force|--copy|--set-upstream-to|-u)(?:\s|$)")


def _unquote(s):
    s = s.strip()
    while len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1].strip()
    if s.startswith("{") and s.endswith("}"):
        s = s[1:-1]
    return s.replace('\\"', '"')


def git_calls(cmd, depth=0):
    """git calls inside a command string as a list of (subcommand, remaining args). Strings handed to another shell are unwrapped and checked again."""
    calls = [(m.group(2).lower(), m.group(3).strip()) for m in GIT_CALL.finditer(cmd)]
    for m in START_PROCESS.finditer(cmd):
        words = [w for w in re.split(r"""[\s,"'()@]+""", m.group(1)) if w and not w.startswith("-")]
        if words:
            calls.append((words[0].lower(), " ".join(words[1:])))
    if PS_ENCODED.search(cmd):
        calls.append(("(powershell -EncodedCommand)", ""))
    if depth < 3:
        inner = [next(g for g in m.groups() if g is not None) for m in SHELL_C.finditer(cmd)]
        for rx in (CMD_C, PS_C, EVAL):
            inner += [m.group(1) for m in rx.finditer(cmd)]
        for s in inner:
            calls += git_calls(_unquote(s), depth + 1)
    return calls


def git_violation(cmd):
    for sub, rest in git_calls(cmd):
        if sub in BLOCKED or sub.startswith("("):
            return sub
        if sub in SAFE_SUB_ARGS:
            first = rest.split()[0] if rest.split() else ""
            if first not in SAFE_SUB_ARGS[sub]:
                return f"{sub} {first}".strip()
        if sub == "branch" and BRANCH_WRITE.search(" " + rest):
            return "branch " + rest
    return None


def rule_violation(cmd, rules):
    """For the main session (guard_main.py). rules are a subcommand plus required arguments, like "push" or "reset --hard"."""
    for sub, rest in git_calls(cmd):
        if sub.startswith("("):
            return sub
        words = rest.split()
        for rule in rules:
            parts = str(rule).lower().split()
            if parts and parts[0] == sub and all(p in words for p in parts[1:]):
                return rule
    return None


def block(msg, name="evident implementer guard"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    print(f"[{name}] {msg}", file=sys.stderr)
    sys.exit(2)


def enforce(data):
    """Block (exit 2) if the tool call breaks an implementer rule. Returns normally if it is allowed."""
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    if tool in ("Bash", "PowerShell"):
        cmd = str(ti.get("command", ""))
        try:
            bad = git_violation(cmd)
        except Exception as e:  # if the matching code crashes, do not let the command through (block visibly rather than leak silently)
            block(f"could not evaluate the command ({type(e).__name__}). Do not run it; report it to the main session.")
        if bad:
            block(f"the implementer cannot run git '{bad}'. Commits and branch/repository state changes belong to the main session.")
        return
    if tool in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
        target = ti.get("file_path") or ti.get("notebook_path")
        if not target:
            return
        try:
            import wfcommon as wc
            root = wc.repo_root(Path(data.get("cwd") or os.getcwd()))
            rel = os.path.relpath(Path(target).resolve(), root.resolve()).replace("\\", "/")
        except Exception:  # not a git repository, or another drive: cannot decide (impl_check end catches it)
            return
        if rel.startswith(".."):
            return
        try:
            pats = wc.protected_patterns(wc.load_config(root))
        except Exception:  # even if the config cannot be read, protect the config file itself
            pats = [wc.CONFIG_REL]
        pat = wc.match_any(rel, pats)
        if pat:
            block(f"'{rel}' is a protected path ({pat}). If it must change, do not edit it; report why.")


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        sys.exit(0)
    enforce(data)
    sys.exit(0)


if __name__ == "__main__":
    main()
