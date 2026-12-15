"""Evident implementation check. Wraps the implementer call on both sides.

  python .claude/evident/impl_check.py start --change <id> --slice <N> --implementer claude|codex --model <m>
         [--effort <level>] [--red "<test command>" --red-expect "<string that must appear in the output>"]
  (implementer call)
  python .claude/evident/impl_check.py end --change <id> --slice <N> [--agent-id <Claude subagent ID>]

end confirms: HEAD unchanged (no commits), branches and tags unchanged, remote-tracking branches unchanged (suspected push),
no protected path changed (edits, staging and new files alike), evident.json unchanged.
start --red runs the test before implementation and records the failure (exit≠0). If it already passes, it does not start (exit 5).
  - A command that did not run (command not found) is not counted as a failure record (exit 2).
  - With --red-expect, that string must appear in the output (evidence the test actually ran). Otherwise exit 5.
  - Runs through cmd.exe on Windows and sh elsewhere.
end --agent-id reads the actual model from the Claude subagent transcript and records it in the summary.
Exit codes: 0 pass / 2 usage error / 5 implementation check failed (or the pre-implementation test already passes / expected string missing)
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# No __pycache__ next to the scripts: an untracked file in the project would make the working tree dirty.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wfcommon as wc  # noqa: E402

# Signs that the shell could not find the command. The test did not run, so this cannot be evidence of a "failing test".
NOT_RUN_EXITS = {126, 127, 9009}
NOT_RUN_TEXT = re.compile(
    r"is not recognized as an internal or external command|내부 또는 외부 명령|command not found"
    r"|No such file or directory|Permission denied|is not recognized as the name of a cmdlet", re.I)
ALIAS_FAMILY = {"opus": "claude-opus-", "sonnet": "claude-sonnet-", "haiku": "claude-haiku-", "fable": "claude-fable-"}


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def impl_dir(root, change):
    return wc.changes_dir(root, change) / "impl"


def run_red(root, a):
    """Run the pre-implementation test. Returns the record (dict) and an exit code (None means continue)."""
    try:
        p = subprocess.run(a.red, shell=True, cwd=str(root), capture_output=True, timeout=a.red_timeout)
        code, out = p.returncode, wc.decode_output(p.stdout + p.stderr)
    except subprocess.TimeoutExpired:
        code, out = None, f"timed out after {a.red_timeout}s"
    lines = [ln for ln in out.splitlines() if ln.strip()]
    rec = {"cmd": a.red, "shell": "cmd.exe" if os.name == "nt" else "sh", "exit": code, "tail": lines[-15:],
           "expect": a.red_expect, "expect_found": (a.red_expect in out) if a.red_expect else None, "at": now()}
    if not wc.is_clean(root):
        dirty = [p for _, p in wc.status_entries(root)][:20]
        raise wc.WfError("the test run changed the working tree (gitignore generated files):\n  " + "\n  ".join(dirty), 2)
    if code == 0:
        print(f"not starting: the pre-implementation test already passes (exit 0). Check that it is a failing test: {a.red}", file=sys.stderr)
        return rec, 5
    if code is None:
        print(f"not starting: the pre-implementation test run did not finish ({a.red_timeout}s).", file=sys.stderr)
        return rec, 5
    # A few lines of output that are the shell's "command not found" message mean the test did not run. The same phrase inside long output may be test content, so it is ignored.
    if code in NOT_RUN_EXITS or (len(lines) <= 3 and NOT_RUN_TEXT.search(out)):
        hint = " On Windows this runs through cmd.exe: write .\\x or x.bat instead of ./x." if os.name == "nt" else ""
        raise wc.WfError(f"the pre-implementation test command did not run (exit {code}). Not counted as a failure record.{hint}\n  "
                         + "\n  ".join(lines[-3:]), 2)
    if a.red_expect and not rec["expect_found"]:
        print(f"not starting: the expected string is missing from the pre-implementation test output: {a.red_expect!r} (exit {code}). "
              "Check that the test actually ran (compile error, filter typo). Last lines:", file=sys.stderr)
        for ln in lines[-5:]:
            print(f"  {ln}", file=sys.stderr)
        return rec, 5
    return rec, None


def cmd_start(a):
    wc.check_id(a.slice, "slice ID")
    root = wc.repo_root()
    wc.load_config(root)
    if a.red_expect and not a.red:
        raise wc.WfError("--red-expect requires --red", 2)
    if not wc.is_clean(root):
        dirty = [p for _, p in wc.status_entries(root)][:20]
        raise wc.WfError("not starting: the working tree is not clean. Commit first:\n  " + "\n  ".join(dirty), 2)
    rec = {"slice": a.slice, "implementer": a.implementer, "requested_model": a.model, "requested_effort": a.effort,
           "started_at": now(), "head": wc.head(root), "config_hash": wc.config_hash(root),
           "refs": wc.refs_snapshot(root), "remote_refs": wc.remote_refs_snapshot(root), "red": None}
    if a.red:
        # Record that this slice's test really fails before implementation (evidence for the review pack). If it passes, do not start.
        rec["red"], stop = run_red(root, a)
        if stop is not None:
            return stop
    wc.write_json(impl_dir(root, a.change) / f"slice-{a.slice}-start.json", rec)
    if not rec["red"]:
        red = ", no pre-implementation test record (--red omitted)"
    elif rec["red"]["expect"]:
        red = f", pre-implementation test exit {rec['red']['exit']}, expected string found"
    else:
        red = f", pre-implementation test exit {rec['red']['exit']} (no --red-expect: whether the test actually ran was not confirmed)"
    effort = f" / effort {a.effort}" if a.effort else ""
    print(f"start recorded: HEAD {wc.short(rec['head'])}, implementer {a.implementer} / {a.model}{effort}{red}")
    return 0


def eol_warnings(root, base):
    """Report files where many lines changed only in line endings (not a failure). A whole-file CRLF↔LF flip inflates the diff and buries real changes in review."""
    def numstat(*extra):
        out = wc.run_git(root, "diff", "--numstat", *extra, base, check=False)
        rows = {}
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
                rows[parts[2]] = int(parts[0]) + int(parts[1])
        return rows
    raw, ignoring = numstat(), numstat("--ignore-cr-at-eol")
    warns = []
    for path, n in sorted(raw.items()):
        eol_only = n - ignoring.get(path, 0)
        if eol_only >= 10 and eol_only > ignoring.get(path, 0):
            warns.append(f"line endings changed: {path} (about {eol_only // 2} lines differ only in line endings). Confirm it is intended (if it breaks the repo convention, revert before committing)")
    return warns


def remote_changes(root, st, cur):
    """Split remote-tracking branch changes into (problems, warnings).

    A push moves a remote-tracking branch to a commit that exists locally (HEAD or a branch/tag tip), or creates one → problem.
    A fetch usually moves it to a commit that is not a local branch tip (auto-fetch from another terminal or IDE) → warning only.
    """
    before = st.get("remote_refs")
    if before is None:  # start record written by an older version
        return [], []
    after = wc.remote_refs_snapshot(root)
    local = set(wc.refs_snapshot(root).values()) | {cur}
    pushed, deleted, moved = [], [], []
    for ref in sorted(set(before) | set(after)):
        b, n = before.get(ref), after.get(ref)
        if b == n or ref.endswith("/HEAD"):
            continue
        if n is None:
            deleted.append(ref)
        elif n in local:
            pushed.append(f"{ref} → {wc.short(n)}")
        else:
            moved.append(f"{ref} → {wc.short(n)}")
    problems, warns = [], []
    if pushed:
        problems.append({"rule": "suspected remote push", "detail": ", ".join(pushed) + " (moved to the same place as a local commit)"})
    if deleted:
        problems.append({"rule": "remote branch deleted", "detail": ", ".join(deleted) + " (push --delete or fetch --prune)"})
    if moved:
        warns.append("remote-tracking branches moved (looks like a fetch): " + ", ".join(moved))
    return problems, warns


def claude_actual_models(agent_id):
    """Read the models that actually answered from the Claude subagent transcript (~/.claude/projects/*/*/subagents/agent-<id>.jsonl)."""
    wc.check_id(agent_id, "agent ID")
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    found = sorted(base.glob(f"*/*/subagents/agent-{agent_id}.jsonl"))
    if not found:
        return None
    models = []
    with found[-1].open(encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"model"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            msg = d.get("message")
            m = msg.get("model") if isinstance(msg, dict) else None
            if d.get("type") == "assistant" and m and not m.startswith("<") and m not in models:
                models.append(m)
    return models or None


def model_matches(requested, actual):
    family = ALIAS_FAMILY.get((requested or "").lower())
    return actual.startswith(family) if family else actual == requested


def cmd_end(a):
    wc.check_id(a.slice, "slice ID")
    root = wc.repo_root()
    cfg = wc.load_config(root)
    start_path = impl_dir(root, a.change) / f"slice-{a.slice}-start.json"
    if not start_path.is_file():
        raise wc.WfError(f"no start record: {start_path}. Run impl_check start first", 2)
    st = wc.read_json(start_path)
    cur = wc.head(root)
    problems = []
    if cur != st["head"]:
        log = wc.run_git(root, "log", "--oneline", f"{st['head']}..{cur}").strip().splitlines()
        problems.append({"rule": "no commits", "detail": f"HEAD {wc.short(st['head'])} → {wc.short(cur)}",
                         "commits": log})
    before_refs, after_refs = st.get("refs", {}), wc.refs_snapshot(root)
    moved = sorted(r for r in set(before_refs) | set(after_refs) if before_refs.get(r) != after_refs.get(r))
    if moved:
        problems.append({"rule": "branch/tag changed", "detail": ", ".join(moved)})
    remote_problems, remote_warns = remote_changes(root, st, cur)
    problems.extend(remote_problems)
    changed = [{"xy": xy, "path": p} for xy, p in wc.status_entries(root)]
    if cur != st["head"]:  # committed changes are checked against protected paths too (including a rename's original path)
        for p in wc.changed_between(root, st["head"], cur):
            if not any(c["path"] == p for c in changed):
                changed.append({"xy": "C ", "path": p})
    pats = wc.protected_patterns(cfg)
    hits = []
    for c in changed:
        pat = wc.match_any(c["path"], pats)
        if pat:
            hits.append({"path": c["path"], "pattern": pat, "xy": c["xy"]})
    if hits:
        problems.append({"rule": "protected paths", "detail": f"{len(hits)} file(s)", "files": hits})
    if wc.config_hash(root) != st["config_hash"]:
        problems.append({"rule": "config protected", "detail": "evident.json changed (confirmed by hash even when gitignored)"})
    warnings = eol_warnings(root, st["head"]) + remote_warns
    actual = mismatch = None
    if a.agent_id:
        actual = claude_actual_models(a.agent_id)
        if actual is None:
            warnings.append(f"agent transcript not found (agent-{a.agent_id}). The actual model was not recorded")
        else:
            mismatch = not all(model_matches(st.get("requested_model"), m) for m in actual)
            if mismatch:
                warnings.append(f"requested model ({st.get('requested_model')}) differs from the actual model ({', '.join(actual)})")
    summary = {**st, "ended_at": now(), "head_after": cur,
               "changed_files": [c["path"] for c in changed],
               "protected_paths_changed": [h["path"] for h in hits],
               "warnings": warnings,
               "problems": problems, "result": "PASS" if not problems else "FAIL"}
    if a.agent_id:
        summary.update({"agent_id": a.agent_id, "actual_models": actual, "model_mismatch": bool(mismatch)})
    wc.write_json(impl_dir(root, a.change) / f"slice-{a.slice}-summary.json", summary)
    print(f"implementation check {summary['result']}: {len(changed)} changed file(s)")
    for c in summary["changed_files"]:
        print(f"  {c}")
    if actual:
        print(f"  actual model: {', '.join(actual)}")
    for w in summary["warnings"]:
        print(f"  ! {w}")
    for p in problems:
        print(f"  ✗ {p['rule']}: {p['detail']}", file=sys.stderr)
        for f in p.get("files", []):
            print(f"      {f['path']}  (pattern {f['pattern']})", file=sys.stderr)
    if problems:
        print("Do not commit the result. Show the changes to the human and ask whether to revert.", file=sys.stderr)
        return 5
    return 0


def main():
    ap = argparse.ArgumentParser(description="Evident implementation check")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--change", required=True)
    s.add_argument("--slice", required=True)
    s.add_argument("--implementer", required=True, choices=["claude", "codex"])
    s.add_argument("--model", required=True)
    s.add_argument("--effort", help="effort requested for the implementer (recorded only)")
    s.add_argument("--red", help="command (shell string) for the test that must fail before implementation. If it passes, do not start")
    s.add_argument("--red-expect", help="string that must appear in the pre-implementation test output (e.g. the failing test's name). If missing, do not start")
    s.add_argument("--red-timeout", type=int, default=900)
    e = sub.add_parser("end")
    e.add_argument("--change", required=True)
    e.add_argument("--slice", required=True)
    e.add_argument("--agent-id", help="Claude subagent ID. The actual model is read from its transcript and recorded in the summary")
    a = ap.parse_args()
    return cmd_start(a) if a.cmd == "start" else cmd_end(a)


if __name__ == "__main__":
    wc.main_guard(main)
