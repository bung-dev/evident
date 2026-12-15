## Evident

- The human starts with `/evident:change <request>`. It picks the track (Q quick fix / S standard feature / E exploration / N new service); S continues with `/evident:build` → `/evident:finish`. A new service starts with `/evident:service`.
- Project values (check commands, services, protected paths, models, effort, document locations) live only in `.claude/evident.json`. Do not guess them.
- Checks are run by `python .claude/evident/check.py`; never edit its output files. Check after the last commit and confirm with `--verify`.
- On the S track the main session commits failing tests first, then the implementer (the Claude `evident:implementer` subagent or Codex) implements. The implementer does not commit and does not edit protected paths. The main session commits after reading the diff, not the implementer's report.
- Inside the `/evident:*` workflow this section takes precedence over other delegation instructions (a global CLAUDE.md, a plugin's "hand multi-file changes to <agent>" and the like). Only `evident:implementer` or Codex implements and only `evident:reviewer` reviews; the main session writes the tests and commits itself, because other agents do not go through the implementation check and the hook. Read-only research may be delegated.
- Never turn failed, flaky or unverified into PASS. If the real external environment was not checked, write "real environment not checked".
- The merge record is the PR body or the merge commit message (`merge_record` in `.claude/evident.json`). The human merges and pushes.
- Do not put AI authorship notes (model, tool or session names) in commits or merge records. The implementer and model are recorded only in the local `log.md`.
- A command blocked by a permission rule (deny in settings) or a hook (`git_block`) is not retried in another form (`git -C` and so on); hand the command to the human.
- Problems found outside the scope of the request are not fixed but written down (S track: "Out-of-scope findings" in `log.md`; Q track: below the merge record draft).
