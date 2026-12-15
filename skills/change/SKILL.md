---
name: change
description: "[1. Start] Describe what you want in one line. A small fix is carried through to the end; a new feature gets its requirements worked out with you and stops at spec approval. Leave it empty to pick the next item from the roadmap."
argument-hint: "<one line describing the work> (e.g. fix the login error message)"
disable-model-invocation: true
---

# /evident:change — pick the track and start

Principles shared by every track of Evident:
- Done is stated with evidence. Check results come from the files `.claude/evident/check.py` writes. Never edit those files.
- Never turn unverified, flaky or failed into PASS. If the real environment was not checked, write "real environment not checked".
- At a human gate (below), ask with AskUserQuestion and wait for the answer.
- Read project values (commands, paths, models, document locations) only from `.claude/evident.json`. Do not guess them.
- The project's CLAUDE.md rules (branches, commit messages, who merges and pushes) take precedence over this skill.
- Verify facts yourself and ask the human only for decisions. Anything the code, the config or the installed tools can tell you, read or run to find out. For external tools and libraries, rely on the installed version (`--help`, the docs for that version), not on memory.
- Who does what is fixed. Only `evident:implementer` (or Codex) implements and only `evident:reviewer` reviews. Even if global instructions say to delegate to other agents, do not hand this workflow's test writing, implementation, review or commits to them (the implementation check and the hook would not apply). Read-only research may be delegated.
- Stop only for a human gate, a command blocked by a permission rule or hook, or a conflict with the spec. Ordinary obstacles such as timeouts, a busy port or a transient error are diagnosed and worked through.
- Talk to the human in the language they use. Keep the section headings of `log.md` and `spec.md` exactly as in the templates (the scripts read `## Decisions`); the text under them may be in the human's language.

## 0. Preflight
1. `git rev-parse --show-toplevel`. If this is not a git repository → go to the N track (`/evident:service`).
2. If `.claude/evident.json` or `.claude/evident/check.py` is missing: the project is not set up. Tell the human to run `/evident:init` first and stop.
3. If `check` is empty: the S track cannot start (nothing can decide completion). Suggest "build the check foundation (step 3a of `/evident:service` only)".
4. Confirm `changes/` and `.check/` are gitignored with `git check-ignore -q changes/x .check/x`. If not, suggest adding them to .gitignore.
5. Run `git check-ignore` on each `docs.*` path. If any is ignored, say once: "These records (<path>) stay local. Only the merge record and the tests end up in git."
6. With no argument and a `docs.roadmap`: propose the first unfinished item whose dependencies are done, and start it on the S track.
   - Confirm that the work of the dependencies (and the roadmap document) is merged into the base branch (`git merge-base --is-ancestor <that branch> <base branch>`). If not, ask the human whether to merge first. If you proceed without waiting, branch from that branch and record the branching point under `## Decisions` in `log.md` (the review pack then uses `--base <that branch>`).

## 1. Pick the track
Show the reason in one line. When in doubt, go one track up.

| Track | When |
|---|---|
| Q | Config, docs, chores; a bug whose cause is clear or that reproduces; no change to screen flow, API or data format |
| S | A new feature; a change to screen flow, API or data format; several modules |
| E | Design, a feature whose direction is open, unknown external behavior |
| N | No git repository or almost no code; adding a standalone service; `check` is empty |

- N → point to `/evident:service` and end this skill.
- Create a branch from the base branch that matches `branch_prefixes`. If the working tree is dirty, ask the human first.

## 2. Q track (finished inside this skill)
On the Q track the main session edits directly, so it may also edit `protected_paths` (tests, config). `protected_paths` restricts the implementer (the `evident:implementer` subagent and Codex). Still, never change a test's expected value to match the implementation.

1. For a bug, use the `diagnosing-bugs` skill (without it, do it directly: reproduce → minimize → hypothesize → instrument → fix) and start with a test that reproduces the failure.
   - A **flaky (intermittent) bug** cannot get a reproducing test. Measure a baseline with repeated runs instead: `python .claude/evident/check.py --only <step> --repeat <N>` (the working tree must be clean). Collect the failure rate, the failure messages and the times of slow tests.
   - Measure the cause before raising a timeout: is the awaited condition wrong (reading before a list refresh or an effect), or is it load in the runtime (timer interval, worker count)?
   - After the fix, confirm N passes in a row with the same command. Put the baseline and the result (counts, maximum time) in the verification table of the merge record. Output is kept per run under `runs/`.
   - If the fix collides with an earlier decision (an ADR, past records), for example a global setting change, ask with AskUserQuestion. Record the answer under `Decisions` in the merge record as "replaces <earlier decision>".
2. The main session makes the fix itself and adds tests. If a screen changes, start the app, look at it yourself and capture it.
   - Fix only what was asked. Other problems found along the way are not fixed; list them under "Out-of-scope findings" below the merge record draft and hand them to the human.
3. Commit (following the project's commit rules).
4. Run `/code-review <level>` with a level. The level is `code_review_level` in `evident.json` (`high` if missing). Without a level, the last-used one is reused and the depth changes from run to run. If you fix something, commit again.
5. After the last commit, run `python .claude/evident/check.py`. If it fails, fix and go back to 3.
6. `python .claude/evident/check.py --verify`.
7. Show the merge record draft (format of `.claude/evident/templates/merge-record.md`; a PR body if `merge_record` is pr, a merge commit message if merge_commit). Paste the check summary block (`.check/check-<sha>-record.md`) as is.
8. The human merges and pushes. If the human delegates the merge, create a `--no-ff` merge commit with the merge record as its message. If the project's permission rules (deny in settings, the `git_block` hook) block the merge or push, do not work around them in another form (`git -C` and so on); hand the command to the human. If the scope grows, stop at once and move up to S (treat the code as a draft and start from spec.md).

## 3. S track (up to spec approval)
1. Create `changes/<YYYYMMDD-slug>/`, copy `.claude/evident/templates/log.md` into it and open `log.md`.
2. **Ask who implements and with which model** (every time). Two AskUserQuestion prompts:
   - Who implements? [Claude] [Codex]
   - Which model? The values of `models.claude` (or `models.codex`), with the default (`*_default`) first.
     - Claude models are taken as aliases only: `opus`, `sonnet`, `haiku`, `fable`. The Agent tool's `model` accepts aliases only. If the human gives a full model ID, record the matching alias.
     - Codex models are the model IDs the Codex CLI accepts, unchanged.
   - Do not ask about effort; use `effort.implementer` and `effort.reviewer` from `evident.json` (implementation `medium`, review `high` if missing). If the human asks for another value, use it.
   - Under `## Decisions` in `log.md`, write `implementer: <claude|codex> / <model> / effort <level> — chosen by the human <date>` and the reviewer model and effort (`models.reviewer`, `effort.reviewer`).
3. **Research first** (before the interview, by the main session itself): read the code the request touches, the existing tests, `docs.glossary` and `docs.adr_dir`. Establish the current behavior, the related APIs and data formats, and what the existing tests already cover. Write it under `## Progress` in `log.md`, split into "confirmed facts (evidence: file or command)" and "assumptions". The interview then asks only what this did not answer, that is, what the human has to decide.
4. **Alignment interview**: use the `grilling` and `domain-modeling` skills. Without them, do the same thing directly: gather the questions that can be answered now into one numbered round, each with a recommended answer. After the answers, ask the questions they opened in the next round. Continue until nothing is left to ask.
   - When a fact needs checking during the interview, do not ask the human; read or run to find out.
   - Record terms and decisions in the documents right away. The location is `docs.glossary` and `docs.adr_dir` from `evident.json`, not the `domain-modeling` defaults (`GLOSSARY.md`, `docs/adr/`).
5. Write `spec.md` from `.claude/evident/templates/spec.md`. Every REQ gets a success AC and a failure AC. A save feature gets save → reload → refresh ACs. A screen change lists the states and screen widths to check. Include the verification scope table. Carry the confirmed facts and remaining assumptions from the research into `## Assumptions`.
6. **Human approval**: show spec.md and get approval. If changes are requested, revise and show it again.
7. Set `## Progress` in `log.md` to "waiting for implementation" and say: "Start a new session with `/evident:build changes/<id>`."

## 4. E track
1. Reduce what needs answering to one or two questions.
2. Build throwaway prototypes with the `prototype` skill (without it, directly, as a single file with no external resources). At most 3 at a time, with a time limit set up front. Spike code is never merged.
3. When the human picks one, record the decision as an ADR (`docs.adr_dir`). If more than 3 prototypes seem necessary, ask again for the selection criteria before building more.
4. The result is input for the S track. Propose continuing on the S track.
