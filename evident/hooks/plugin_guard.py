"""The one PreToolUse hook the plugin registers (hooks/hooks.json at the plugin root).

Claude Code runs plugin hooks for tool calls in the main session and in subagents, and tells the hook which subagent
made the call (agent_type in the hook input; a plugin's agent is named "<plugin>:<agent>").
  - a call from the evident:implementer subagent: the implementer rules (no git state changes, no protected paths)
  - every Bash/PowerShell call: the project's git_block list
In a folder without .claude/evident.json the git_block rules do nothing. When blocking: exit code 2 and the reason on stderr.
"""
import json
import sys
from pathlib import Path

# No __pycache__ next to the scripts: an untracked file in the project would make the working tree dirty.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_implementer  # noqa: E402
import guard_main  # noqa: E402

IMPLEMENTER = "evident:implementer"


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        sys.exit(0)
    if not isinstance(data, dict):
        sys.exit(0)
    if data.get("agent_type") == IMPLEMENTER:
        guard_implementer.enforce(data)
    guard_main.enforce(data)
    sys.exit(0)


if __name__ == "__main__":
    main()
