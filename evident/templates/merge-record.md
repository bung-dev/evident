<!-- Merge record: the PR body if merge_record is pr, the merge commit message if merge_commit. This is the record that surely ends up in git. -->
<!-- No AI authorship notes: do not name models, tools or sessions (Claude, Codex, /code-review and so on). Who implemented with which model stays in the local log.md only. -->
<merge title: merge: <branch> <summary>, or the PR title>

## Changes
<what changed, 1-3 lines>

Track: <Q/S> · Reviews: <count, defects fixed>

## Verification
| REQ | How it was verified | Result | Scope |
|---|---|---|---|
| REQ-001 | <test name, E2E> | PASS / FAIL / flaky / unverified | mock / real |

- Real environment not checked: <items or none>
- Spec changes: <items or none>
- Decisions: <key decisions in a line or two. Required if ADRs and the wiki do not end up in git for this project>

<check script summary block: paste check-<sha>-record.md as is>
