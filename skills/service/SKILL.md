---
name: service
description: "[New service] Use this to start from an empty folder or a repository without tests. It settles what to build → picks the tech → gets a minimal working version running → prepares the roadmap. Enter something like milestone M1 to run a milestone close-out."
argument-hint: "<one line describing the service> or milestone <M number>"
disable-model-invocation: true
---

# /evident:service — new service (N track)

The goal is not to build many features. It is to reach a state where one core flow runs end to end, check commands exist, and the remaining work is cut into S-track-sized pieces.

Done when: the human has confirmed `check` (at least one step), `services` and `protected_paths` in `evident.json`, an E2E test for one core flow is committed and passing, and `roadmap.md` is approved.

## Document commit rules
- The only commit made directly on the base branch is the first commit of step 0 (with the human's permission).
- Every other document is a `docs:` commit on a branch, and the human's approval = the merge. The human merges (many projects' permission rules block Claude from merging). If you move on without waiting for the merge, branch from the previous branch and hand the human the merge commands for each step together. Steps 1 and 2 share one branch `<docs prefix>plan-<slug>`; step 4 uses `<docs prefix>roadmap-<M>`.
- Marking a roadmap item done is committed on that item's S-track branch before the final check (`/evident:finish` section 5).
- If `docs.product` or `docs.roadmap` is gitignored, say "this stays on one machine" and, in a new repository, recommend tracked paths.

## 0. Setup
1. If this is not a git repository, ask whether `git init` is fine.
2. `python "${CLAUDE_PLUGIN_ROOT}/evident/init.py" apply --scripts --config --gitignore --claude-md` copies the check scripts and templates into `.claude/evident/`, creates `.claude/evident.json` from the template, adds `changes/` and `.check/` to `.gitignore` and puts the workflow section into CLAUDE.md (if `python` is not found, try `python3`).
3. Fill in a minimal config in `.claude/evident.json`: `base_branch`, `branch_prefixes`, `merge_record` (ask the human: PR or merge commit), `models` (ask the human; write Claude models as the aliases `opus`, `sonnet`, `haiku`, `fable`), `effort` (start from the template values), `git_block` (git commands the human reserves; ask the human), `docs`. Leave `check` empty.
4. With the human's permission, make the first commit on the base branch: `chore: start repository`.
5. When adding a standalone service to an existing repository: do steps 1–4 only for that service's scope, and add its checks and services to the existing config.
6. When an existing repository only lacks tests: do step 3a only and finish.

## 1. Product alignment (no code)
- Interview with the `grilling` skill (without it, do the same thing directly: gather the questions that can be answered now into one numbered round with recommended answers, and after the answers ask the newly opened questions in the next round). Facts that the folder or tools can tell you are verified directly; ask the human only for decisions. Fill every section of `.claude/evident/templates/product.md`: users and roles, problem, 1–3 core flows (WHEN/THEN, including the failure outcome), success criteria, permissions, data lifetime and security, non-functional requirements, exclusions, delivery level, milestone draft.
- A required item that is not settled is written as "decision needed".
- Security items go into `docs.security` separately.
- **Human approval**.

## 2. Technical decisions
- Stack, structure, repository, deployment shape. One ADR per decision (alternatives and why they were rejected). If the team has existing conventions, propose those first.
- Where you are unsure, check first with an E-track spike (`prototype` skill, never merged) and record only the result as an ADR.
- **Human approval = merging the document branch**.

## 3. Walking skeleton (`changes/<id>-skeleton/`, using /evident:build and /evident:finish)
- A skeleton branch from the base branch. `spec.md` has two REQs:
  - REQ-001 check foundation: every check step runs and passes.
  - REQ-002 core flow: the WHEN/THEN of the first flow in product.md, as written.
- **Human approval**. Ask who implements and with which model (3a and 3b may differ). Record it under `## Decisions` in `log.md`.
- **3a Check foundation** — the only exception to tests-first:
  1. impl_check start → the implementer builds a feature-less skeleton (build config, test runner, E2E runner, empty app) → impl_check end. There are no protected paths yet, so only "no commits" is checked.
  2. The main session adds one smoke test per runner (the app starts, the first screen renders). With zero tests some runners end in failure.
  3. The main session drafts `check`, `services` and `protected_paths` in `evident.json`.
  4. Under `## Decisions` in `log.md`: "3a: check foundation skeleton; files that become protected paths are created here for the first time".
  5. **Commit first** (`chore: add project skeleton and check foundation`) → confirm `check.py --change <id>-skeleton` passes.
- **3b Core flow**: the slice procedure of `/evident:build` as is (failing test commit → implementer → implementation check → rerun → commit).
- Finish with `/evident:finish`.
- In section 5 of the skeleton's `/evident:finish`, create the wiki index for the first time (there is no roadmap yet, so skip marking a roadmap item done and list R-0 as done in the step 4 roadmap).
- **Gate**: the human starts the app, goes through the core flow, and confirms the check commands and protected paths in `evident.json`. Then the merge.

## 4. Roadmap
- `.claude/evident/templates/roadmap.md`. One item = one S-track change (one spec.md, not days of work). Each item has its product flow, dependencies and a place for the done mark.
- Order: core flows first, riskier items earlier. Mark items whose direction is open as E track.
- Confirm the wiki index (created in step 3) matches the roadmap. If it is missing, create it from `.claude/evident/templates/wiki/human-index.md` and `ai-index.md` and register only the skeleton feature.
- **Human approval = merge**. This ends the N track setup. From here `/evident:change` (with no argument) proposes the next item.

## 5. Milestone close-out (`/evident:service milestone <M>`)
1. Confirm every item of the milestone is marked done.
2. Run the full `check.py` on the base branch.
3. The human reviews a demo against the success criteria in product.md.
4. Refine the next milestone's items (document branch, approval = merge). If product.md needs to change, ask the human.
5. Retro: put recurring problems in one of the glossary, an ADR, CLAUDE.md or a test. A CLAUDE.md rule states its scope and reason.
6. Rule cleanup: go over the rules added to CLAUDE.md during this milestone and propose deleting those whose reason is gone or that no longer match the code. Rules are applied literally, so stale prohibitions only add needless confirmation requests.
