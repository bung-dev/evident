---
name: init
description: "[0. Setup] Run once per project. Checks what the workflow needs, copies the check scripts into the project, drafts .claude/evident.json from your repository and adds the workflow section to CLAUDE.md. Safe to run again, and the way to refresh the scripts after a plugin update."
argument-hint: "(no arguments)"
disable-model-invocation: true
---

# /evident:init — set up Evident in this project

Sets up everything the other `/evident:*` skills expect. The mechanical changes are made by the plugin's `init.py`, which is safe to repeat; this skill decides what to fill in and asks the human where a choice is theirs.

The setup script, in this plugin's own folder:

```
python "${CLAUDE_PLUGIN_ROOT}/evident/init.py" status
python "${CLAUDE_PLUGIN_ROOT}/evident/init.py" apply --scripts --gitignore --claude-md
```

Run it from the project folder, with that full path. If `python` is not found, try `python3`.

Rules for this skill:
- Say what a step will change before making the change. Setup writes `.claude/evident/` (scripts and templates), `.claude/evident.json`, `.gitignore` and `CLAUDE.md`, and nothing else.
- Do not commit until step 8, and only with the human's go-ahead.
- Verify facts yourself (read build files, run `--help`); ask the human only for decisions.
- The project's existing rules in CLAUDE.md (branches, commit messages, who merges and pushes) stay as they are. The workflow follows them.

## 1. Where things stand
Run `status` and read the JSON.
- The command fails with "not a git repository": this skill needs a repository. For a brand-new project point to `/evident:service` and stop.
- Neither `python` nor `python3` runs: tell the human to install Python 3.10 or later, and stop.
- `bash_on_path` is false: the plugin's guard hook runs through bash. On Windows, tell the human to install Git for Windows. Continue with the rest.

## 2. Scripts
`apply --scripts` copies the check scripts and templates from the plugin into `.claude/evident/` of the project, or refreshes them when `scripts.state` is `outdated`. They live in the project so that the checks give the same result outside Claude Code: in CI, or for a teammate without the plugin. The other skills call them as `python .claude/evident/<script>`.

## 3. `.claude/evident.json`
- If `config.exists` is false: run `apply --config`, then fill the copy in from what the repository shows.
  - `base_branch`: the repository's default branch.
  - `check`: the commands that decide whether the project is healthy (unit tests, build, E2E). Find them in the build files and CI config, and confirm each one exists (a script in `package.json`, a Gradle task, a Makefile target). OS-specific commands use `{"windows": [...], "posix": [...]}`.
  - `services`: what must be running before E2E (app, stubs) and the URL that shows it is ready. Remove the example if there is nothing to start.
  - `protected_paths`: what an implementer must not edit: test folders, test resources, build and test config.
  - `forbidden_strings`: names of secret files and production access options.
  - `models`: ask the human (Claude models as the aliases `opus`, `sonnet`, `haiku`, `fable`). If `codex_on_path` is false, remove the Codex entries unless the human plans to install it.
  - `merge_record`: ask the human: `pr` or `merge_commit`.
  - `docs`: keep only the entries whose paths the project has or wants; remove the rest.
- If it exists: look at `config.placeholders_left` and `config.check_steps`. Fill any placeholder left, the same way.
- If no check command exists yet (no tests, no build): leave `check` empty and tell the human that the S track cannot start without one. `/evident:service` step 3a builds that foundation.
- Show the resulting file to the human and get it confirmed before going on.

## 4. `.gitignore`
`apply --gitignore` adds `changes/` and `.check/` if they are not ignored. The check script refuses to run without them.

## 5. CLAUDE.md
`apply --claude-md` inserts the workflow section between `<!-- evident:start -->` and `<!-- evident:end -->` markers, creating CLAUDE.md if needed. Text outside the markers is not touched, and running it again only refreshes the section.
- If the project's CLAUDE.md already has rules that the section touches (who merges, commit message format), leave them; they take precedence.

## 6. Git commands the human keeps (ask)
Ask with AskUserQuestion which git commands Claude must never run in this project:
- [push, rebase, reset --hard (Recommended)] [push only] [none]
Write the answer to `git_block` in `.claude/evident.json`. Nothing else is needed: the plugin's hook reads that list on every Bash and PowerShell call, in the main session and in subagents, and blocks forms a `permissions.deny` pattern misses (`git -C . push`, `bash -c "git push"`).
- Reading secret files is a separate matter. If the project has secret files, show the human the `permissions.deny` lines for them (one per shell in use: `Read(...)`, `Bash(...)`, `PowerShell(...)`) and add them to `.claude/settings.json` only if the human agrees.

## 7. Confirm
Run `status` again and show the human a short table: item, state, what is still open. Open items are things only the human can do (install something) or decisions they deferred.
- If `workspace_trust` is false, mention once that Claude Code holds back some hooks in a folder whose trust was not accepted, and that opening the folder once with `claude` in a terminal and accepting the prompt settles it. Do not accept it for them. Whatever a hook does or does not stop, `impl_check.py end` catches commits and protected-path changes by the implementer afterwards.

## 8. Commit and first check
1. Ask the human whether to commit the setup now. If yes, commit the changed files following the project's commit rules (for example `chore: set up Evident`). Do not push.
2. If `check` has steps, run `python .claude/evident/check.py` and report the result as it is. A failure here is the project's current state, not a setup error; say which step failed and leave the decision to the human.

## 9. Next
Tell the human: start work with `/evident:change <what you want>`.
