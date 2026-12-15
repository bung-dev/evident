"""PreToolUse rules for every session: stops Claude from running git commands the human has reserved.

plugin_guard.py applies them to every Bash/PowerShell call, in the main session and in subagents.
List the commands to block under "git_block" in .claude/evident.json. Example: ["push", "rebase", "reset --hard"]
  - The first word is the git subcommand; later words are required arguments ("reset --hard" does not block reset --soft).
A permissions.deny pattern like `Bash(git push *)` misses `git -C . push` and `bash -c "git push"`.
This uses the same matching code as guard_implementer.py and catches those forms too.
If "git_block" is missing or empty, or the folder has no workflow config, nothing is blocked. When blocking: exit code 2 and the reason on stderr.
"""
import json
import os
import sys
from pathlib import Path

# No __pycache__ next to the scripts: an untracked file in the project would make the working tree dirty.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import guard_implementer as guard  # noqa: E402

NAME = "evident main guard"


def enforce(data):
    """Block (exit 2) if the command is on the project's git_block list. Returns normally if it is allowed."""
    if data.get("tool_name") not in ("Bash", "PowerShell"):
        return
    cmd = str((data.get("tool_input") or {}).get("command", ""))
    try:
        import wfcommon as wc
        root = wc.repo_root(Path(data.get("cwd") or os.getcwd()))
        rules = wc.load_config(root).get("git_block") or []
    except Exception:  # the repository or config is missing: not a target of this workflow
        return
    if not rules:
        return
    try:
        bad = guard.rule_violation(cmd, rules)
    except Exception as e:
        guard.block(f"could not evaluate the command ({type(e).__name__}). Do not run it; hand the command to the human.", NAME)
    if bad:
        guard.block(f"git '{bad}' is done by the human in this project (git_block in evident.json). "
                    "Do not work around it in another form; hand the command to the human.", NAME)


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        sys.exit(0)
    enforce(data)
    sys.exit(0)


if __name__ == "__main__":
    main()
