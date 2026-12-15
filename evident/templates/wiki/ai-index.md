# <service name>: working document for AI

<!-- Entry point of the AI wiki. The same facts as the human wiki, written as conditions, identifiers, paths and checks. Must be usable without reading the human wiki. -->

project: <name>
kind: <web | api | cli | library | worker>
entry_points:
  - <path>: <responsibility>
check: check in .claude/evident.json
features:
  - id: FEAT-<number>
    file: features/FEAT-<number>.md
    status: <mock-verified | real-verified | unverified>
constraints:
  - <a rule with no exceptions, and its reason>
