# Changelog

## 0.1.0 (unreleased)

First public version.

- Claude Code plugin: skills `/evident:init`, `/evident:change`, `/evident:build`, `/evident:finish`, `/evident:service`; subagents `evident:implementer` and `evident:reviewer`; one guard hook.
- Scripts: `check.py` (checks tied to a commit, `--verify`), `impl_check.py` (failing test proven first, implementer boundaries), `review_pack.py` (diff in parts for the reviewer), `codex_dev.py` (Codex as implementer), `init.py` (project setup).
- `examples/demo.py`: the four checks in a throwaway repository, nothing to install.
