# spec: <change ID>

<!-- Fill every <> before approval. Leave a section that does not apply as "n/a: reason". -->

## Goal
<what changes and why, 2-3 lines>

## Out of scope
- <what is not done this time>

## Assumptions
<!-- Result of the research before the interview. Do not mix confirmed facts with assumptions. If an assumption turns out wrong, revisit the spec. -->
- Confirmed: <current behavior, format, constraint, with evidence (file:line, command run)>
- Assumed: <what could not be confirmed. "none" if none>

## Requirements
<!-- Observable ACs for each REQ. Write the expected result on failure too, not only success. -->

### REQ-001 <title>
- WHEN <action/input> THEN <result observable from outside>
- Failure: WHEN <bad input/error situation> THEN <what the user sees and how to recover>
<!-- For a save feature: write an AC that the value survives save → reload → refresh -->
<!-- For a screen change: the states to check (normal/loading/empty/error) and the screen widths (mobile/desktop) -->

## Verification scope
| REQ | How (test type) | Scope (mock/real) |
|---|---|---|
| REQ-001 | <unit/API/E2E> | mock |

Items not checked in a real environment: <"none" if none>

## Open questions
- <what the human has to decide. "none" if none>
