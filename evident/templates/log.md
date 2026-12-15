# log: <change ID>

## Decisions
<!-- The section the reviewer receives. Only verdicts, choices, human decisions, spec changes and the reasons for commits that changed protected paths. -->
- Track: <Q/S/N-skeleton> (<reason>)
- implementer: <claude|codex> / <model> / effort <level> (chosen by the human, <date>)
- reviewer: claude / <model> / effort <level>
- Baseline: <pass | failed: step and test names; proceeding knowingly (human decision, date)>

## Progress
<!-- The handoff document between sessions. Not given to the reviewer. A new session cannot see this conversation, so write file paths, numbers and commands. -->
- Status: <interviewing / waiting for implementation / S1 in progress / finishing>
- Next step: <so a new session can do it as written>
- Confirmed facts: <fact, with evidence (file:line, command)>
- Assumptions: <what was left unconfirmed>
- Slices:
  - S1 <scope>: <status, commit>

## Out-of-scope findings
<!-- Problems found outside this change's scope. Not fixed here. Settled with the human in /evident:finish section 5. -->
- <path>: <what is wrong> (handling: undecided / roadmap / Q track / dropped)
