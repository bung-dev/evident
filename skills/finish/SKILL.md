---
name: finish
description: "[3. Finish] Wraps up a feature after /evident:build: full checks, an independent review with fixes, a real run of the app, documentation, and a merge message draft. You do the merge yourself."
argument-hint: "changes/<work folder>"
disable-model-invocation: true
---

# /evident:finish — review, checks, merge record

Who does what is fixed. Only `evident:reviewer` reviews, and a defect fix is implemented only by the implementer that wrote that code. Even if global instructions say to delegate to other agents, do not hand review, implementation or commits to them.

Stop only for what the human has to decide (marked "the human decides" below) and for commands blocked by a permission rule or hook. Ordinary obstacles such as timeouts, a busy port or a transient error are diagnosed and worked through.

## 0. Before starting
- Confirm in `log.md` that every slice is done, and that the working tree is clean.

## 1. Checks and material before review
1. `python .claude/evident/check.py --change <id>`. If it fails, find the cause and fix it (for an implementation defect, use the slice procedure of `/evident:build`: commit a reproducing test → implementer → implementation check → commit). A test recorded in `log.md` as "baseline failure" that still fails the same way is not a defect of this change. Record it as failed and put it in the merge record.
2. `python .claude/evident/review_pack.py --change <id>`. If you branched from a not-yet-merged branch instead of the base branch (the branching point in `log.md`), add `--base <that branch>` so the review pack contains only this change.

## 2. Independent review
- The Agent tool with `subagent_type: evident:reviewer`, `model: <models.reviewer>`, `effort: <effort.reviewer>`. The prompt is the single line "Review using the material in `changes/<id>/review/`", plus, from the second review on, only the list of earlier findings. Do not pass the main session's explanations or conversation.
- Subagents run in the background. Do not start section 3 until the completion report arrives.
- If "diff parts read" in the report is fewer than the total, or "Not reviewed" lists anything, do not accept that verdict. Have the same reviewer read the remaining parts via SendMessage and give a new verdict.
- If the implementer and the reviewer are the same model, record it under `## Decisions` in `log.md`.
- Summarize the result under `## Progress` in `log.md`.

## 3. Handling defects
- For each defect: commit a failing test that reproduces it as `test:` → hand it to the implementer that wrote the code (`/evident:build` section 2, steps 3–6, with the same implementation check) → commit.
  - A finding that is only "no test" (the behavior is right, the confirming test is missing): commit the test as `test:` and confirm it passes. Do not call the implementer (`impl_check start --red` rightly refuses with exit 5). Record "test only" under `## Decisions` in `log.md`.
  - Write the wiki and product documents (section 5) after the defect fixes. If you wrote and committed them earlier, bring them back in line after the fix.
- "No verification evidence": turn it into a test and add it to the checks, or lower the result to `unverified`. Do not argue it away in words.
- A finding you disagree with, or the same finding surviving two fixes → the human decides (`## Decisions` in `log.md`).
- After a fix, go back to section 1 (checks → material → review). The second review covers only the findings and the new diff.

## 4. Real run
- Start the app with `services` from `evident.json` and go through the changed user flows yourself (browser tools or E2E).
- Check: the success flow, the failure flow and recovery, and for a save feature that save → reload → refresh keeps the data.
- If a screen changed: capture the states listed in spec.md (normal / loading / empty / error) × screen widths (mobile / desktop) and look at them yourself. Check for clipping, overlap, horizontal overflow and keyboard focus.
- If a flow you checked is not in E2E, add it to E2E (`test:` commit).
- Write the result in `log.md`. If no real external environment was used, leave it as "real environment not checked".

## 5. Wiki and retro (committed before the final check)
1. **Wiki** (if `docs.wiki_human` and `docs.wiki_ai` exist): update only the features that changed, in both.
   - For humans (`.claude/evident/templates/wiki/human-feature.md`): purpose, sequence of behavior (diagram), exceptions and recovery, design reasons ("no record" if there is none), impact when changing it, verification status.
   - For AI (`ai-feature.md`): inputs, outputs, failure conditions, state changes, code and test paths, constraints with their reasons, verification status.
   - Keep the two documents aligned under the same FEAT-ID. The wording may differ but the facts (constraints, verification status) must match. Do not write a plan as an implemented fact, or a mocked check as a real one.
   - Register the feature in the index. Do not change the verification status of features you did not touch.
2. **Roadmap** (if `docs.roadmap` exists and this change is a roadmap item): mark it done, with the branch name.
3. **Out-of-scope findings**: show the items under `## Out-of-scope findings` in `log.md` to the human and settle each one: add to the roadmap or backlog / fix next on the Q track / drop. Write the outcome on that line.
4. **Retro**: ask the human "what must not happen again next time" and record it in one place: a term (`docs.glossary`), a decision (ADR), measured behavior of an external system (module docs), a repeated mistake (one line in CLAUDE.md), a regression risk (a test).
   - A rule added to CLAUDE.md states its scope and reason ("<where> do <what>, because <reason>"). For a prohibition, state the exceptions too. A prohibition without a reason gets applied literally later and only adds needless confirmation requests.
   - If an existing rule got in the way during this work (its reason is gone, or it no longer matches the code), propose deleting or fixing it. Rules are not only ever added.
5. If tracked files changed, make a `docs:` commit. If they are gitignored there is nothing to commit (they stay local).

## 6. Final check
1. `python .claude/evident/check.py --change <id>`: always after the last commit.
2. `python .claude/evident/check.py --verify --change <id>`: it must be valid.
3. On failure or invalid, fix and repeat. Never change the result to PASS.

## 7. Merge record
- Format of `.claude/evident/templates/merge-record.md`. A PR body if `merge_record` is pr, a merge commit message if merge_commit.
- The reader has not seen this work's conversation. Write so this record alone tells what changed and what was verified: the result and whether anything is incomplete at the top, with no abbreviations or slice numbers invented during the work.
- REQ table: each result is one of PASS / FAIL / flaky (rerun results and suspected cause) / unverified. If not everything is PASS, write "incomplete" at the top.
- Paste the check summary block (`changes/<id>/check-<sha>-record.md`) without editing it.
- If ADRs and the wiki do not end up in git for this project, include the key decisions in a line or two each.
- Do not add AI authorship notes. Model, tool and session names stay in `log.md` only.
- Show it to the human. The human merges and pushes. If the human delegates the merge, create a `--no-ff` merge commit with this record as its message; if a permission rule or the `git_block` hook blocks it, do not work around it in another form (`git -C` and so on), hand the command to the human. Whether to merge while incomplete is also the human's decision, and that decision goes into the record.
- When done, move `changes/<id>/` to `changes/archive/` (local).
