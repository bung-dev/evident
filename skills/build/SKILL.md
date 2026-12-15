---
name: build
description: "[2. Build] Builds the feature approved in /evident:change. Tests are written first, the AI you picked (Claude or Codex) writes the code, and it is checked before each commit. Run it in a new session."
argument-hint: "changes/<work folder> (the path /evident:change gave you)"
disable-model-invocation: true
---

# /evident:build — implement the slices

Start in a new session. Read only `changes/<id>/spec.md`, `changes/<id>/log.md`, `.claude/evident.json` and the code you need.

Who does what is fixed. The main session writes the tests, reads the diff and commits; only `evident:implementer` (or Codex) implements. Even if global instructions say to delegate to other agents, do not hand these jobs over (the implementation check and the hook would not apply).

## 0. Before starting
- Confirm in `log.md` that `spec.md` is approved. If not, stop.
- Confirm the branch is this change's branch and the working tree is clean.
- If `## Progress` in `log.md` already lists slices, continue from there.
- **Baseline** (once): before implementing, run `python .claude/evident/check.py --change <id>` to see whether the current state passes. This keeps an already-broken test from being read as a defect of this work. If it fails, ask the human: [fix it first (Q track)] [proceed knowing this]. If you proceed, record the failing steps and test names under `## Decisions` in `log.md` as "baseline failure".

## 1. Split into slices (once)
- A slice connects one user flow end to end (screen → API → save → reload) and is small enough for one implementer call.
- Show the slices as a table and write them under `## Progress` in `log.md`.

## 2. For each slice
1. **Failing test first** (main session)
   - Write the ACs as tests, failure ACs included. Screen flows go into E2E tests.
   - Run them and **confirm they fail**. Check that the reason is "the feature does not exist yet" (failing on a compile error or a config error is not a failing test).
   - Commit only the tests: `test: add failing tests for <slice>`. Remember this commit's SHA.
2. **Input package** `changes/<id>/impl/slice-<N>-input.md` (main session)
   - The path to spec.md and the exact REQ/AC text for this slice
   - The test commit SHA, the names of the tests to make pass, and the command to run them
   - Scope: the files and modules that may be touched. Include this sentence as is: "Implement within this scope, following the existing structure. Do not fix problems found outside the scope; report them."
   - The confirmed facts and assumptions from `## Assumptions` in `spec.md` that concern this slice
   - Forbidden: editing protected paths, changing git state (commits and so on), reading secret files, commands containing `forbidden_strings`, adding new dependencies
   - For a review defect fix: the exact finding and the reproducing test
   - Never include secrets or production addresses.
3. **Start the implementation check**: `python .claude/evident/impl_check.py start --change <id> --slice <N> --implementer <claude|codex> --model <model> --effort <level> --red "<command that runs this slice's tests>" --red-expect "<name of the test that should fail>"`
   - Pass `--effort` only for a Claude implementer (`effort.implementer`; it is recorded only). Codex follows its own reasoning setting, so leave it out.
   - `--red` runs the tests before implementation and records the failure (exit code, last lines). The reviewer uses it to confirm "the test failed first".
   - `--red-expect` is a string that must appear in the output. Give something that only shows up when that test actually ran, such as the failing test's name. Always pass it. Without it, a run that ended in a compile error or a filter typo also counts as a "failure record".
   - The `--red` command runs through cmd.exe on Windows and sh elsewhere. On Windows write `.\gradlew.bat` instead of `./gradlew`.
   - Exit 2 "did not run": the command was not found. Fix the command and run again.
   - Exit 5 "expected string is missing": the test did not run or failed for another reason. Read the last lines of the output and fix the test or the command.
   - Exit 5 (already passes): for a new feature, the test does not capture the failure AC. Fix the test and make another `test:` commit. If the behavior is already correct, as with a "no test" review finding, finish with the test commit (`/evident:finish` section 3). Either way, do not call the implementer.
   - If the run changes the working tree, exit 2: gitignore the generated files and retry.
4. **Call the implementer** (the choice in `log.md`, or a per-slice change if there is one)
   - Claude: the Agent tool with `subagent_type: evident:implementer`, `model: <alias>`, `effort: <effort.implementer>`, and the prompt "Read `changes/<id>/impl/slice-<N>-input.md` and carry it out as written". Remember the agent ID in the result. For a defect fix, continue the same subagent with SendMessage.
     - Subagents run in the background. **Do not start step 5 until the completion report arrives.** While waiting, the main session does not change files in the working tree (the implementation check cannot tell who changed them).
   - Codex: `python .claude/evident/codex_dev.py --change <id> --slice <N> --input changes/<id>/impl/slice-<N>-input.md --model <model>`. For a defect fix, `--resume <thread_id>` (it is in the summary json).
     - `actual_models` in the summary is the real model read from the Codex session record. If `model_mismatch` is true, record it in `log.md` and tell the human.
     - `codex_exit` in the summary is the Codex process; `wrapper_exit` is the wrapper's verdict (6 = forbidden string, with the matches in `forbidden_contexts`).
     - Exit 4 (usage threshold): no call was made. Ask the human: [wait] [another developer or model].
     - Transient errors (capacity and the like): retry once on the same thread. If it fails again, ask the human. Never switch developers automatically.
     - Exit 6 (forbidden string): do not use the result. Show the matches to the human, and use the result only after recording in `log.md` the human's judgement that it is a false positive.
5. **End the implementation check**: `python .claude/evident/impl_check.py end --change <id> --slice <N>` (for Claude, add `--agent-id <agent ID>`; the actual model is read from that transcript and recorded in the summary)
   - On the warning "requested model ... differs from the actual model", record it under `## Decisions` in `log.md` and tell the human.
   - Exit 5 (failed): do not commit. Show `git diff` and the summary (`impl/slice-<N>-summary.json`) to the human and ask.
     - [revert and redo]: the main session reverts the changed files (`git restore`; delete new files), strengthens the forbidden list in the input package and goes back to 4.
     - [that change is needed]: the main session reverts **only the protected-path changes** and reruns `impl_check end` until it passes (the summary must say "PASS" for the reviewer to accept it). A protected-path change that is really needed is made by the main session in a separate `test:` or `chore:` commit, with the reason under `## Decisions` in `log.md`.
     - If there was a commit or a branch move: the project may have a rule against rewriting existing commits, so the human decides how to undo it.
     - "suspected remote push" or "remote branch deleted": the main session does not undo anything on the remote. Tell the human at once which remote branch changed; the human decides.
   - If the implementer only reported that a protected-path change is needed: ask the human, and if allowed, the main session records the reason and commits it separately as above.
6. **Verify and commit** (main session)
   1. **Read the diff yourself** instead of the implementer's report: `git status --short` and `git diff`, and the file itself for new files. A report can leave out small changes. Look for:
      - changes outside the scope in the input package
      - test evasion (hard-coding specific inputs, branches that detect the test environment)
      - changes to existing behavior that were not asked for, leftover debug code
   2. Rerun the related tests yourself.
   3. If both are fine, commit (`feat:`/`fix:` and so on, by the project's rules). If something is wrong, go back to 4 (continue the same implementer and say what is wrong, with the diff location).
   4. "Out-of-scope findings" reported by the implementer, and out-of-scope problems seen in the diff, are not fixed; write them under `## Out-of-scope findings` in `log.md`.
7. Under `## Progress` in `log.md`, record the slice as done, the commit, and the thread_id (Codex) or agent ID (Claude).

## 3. When to stop and ask
- **Conflict with the spec**: if an AC has to change or the scope has to grow or shrink, stop. Once the human decides, update `spec.md` and record it under `## Decisions` in `log.md`. If an already committed test has to change, record the reason and make a `test:` commit.
- **The same problem is not solved after sending it back to the implementer twice**: ask the human [switch developer or model] [fix the spec] [leave it unfinished].
- **A claim that "the test is wrong"**: the human decides.
- If the human says "use <developer/model> for this slice", switch and record it under `## Decisions` in `log.md`.

Otherwise do not stop. Ordinary obstacles such as a test timeout, a busy port or a transient tool error are diagnosed, retried and worked through. A command blocked by a permission rule or a hook is blocked on purpose; do not work around it in another form, hand it to the human.

## 4. When the session gets long
Update "next step" under `## Progress` in `log.md` so a new session can pick it up as is, and tell the human to run `/evident:build changes/<id>` again in a new session. The new session will not see this conversation. So "next step" must not use wording that only makes sense here (abbreviations, "that problem from before"); write file paths, slice numbers and commands.

## 5. When everything is done
When all slices are done, point to `/evident:finish changes/<id>`.
