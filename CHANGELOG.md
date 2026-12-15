# Changelog

## 0.1.0 (unreleased)

First public version.

- Claude Code plugin: skills `/evident:init`, `/evident:change`, `/evident:build`, `/evident:finish`, `/evident:service`; subagents `evident:implementer` and `evident:reviewer`; one guard hook.
- Scripts: `check.py` (checks tied to a commit, `--verify`), `impl_check.py` (failing test proven first, implementer boundaries), `review_pack.py` (diff in parts for the reviewer), `codex_dev.py` (Codex as implementer), `init.py` (project setup).
- `examples/demo.py`: the four checks in a throwaway repository, nothing to install.
- CI: the tests and the demo run on Windows, macOS and Linux with Python 3.10 and 3.12.

Fixed before release:

- Scripts and hooks no longer write `__pycache__` next to themselves. In a project that does not ignore `__pycache__`, the copied scripts made the working tree dirty and every check ended as invalid ("uncommitted changes"). The first CI run found it.
- The service test no longer times out on macOS: its test web server skipped the slow host-name lookup.
