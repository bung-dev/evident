"""Evident check script.

  python .claude/evident/check.py [--change <id>]          run the checks and write the output files
  python .claude/evident/check.py --verify [--change <id>]  confirm the latest check is still valid for the current HEAD
  python .claude/evident/check.py --only <step> [--only <step>] [--repeat N]
      run only some steps (optionally N times in a row). Output goes to <output dir>/runs/check-<sha>-<time>.* separately

Only this script writes the output. The main session never edits the output files.
Exit codes: 0 pass (with --only: every selected step passed) / 1 fail / 2 usage error / 3 no checks (zero check steps) / 4 invalid (dirty working tree)
"""
import argparse
import datetime
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# No __pycache__ next to the scripts: an untracked file in the project would make the working tree dirty.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wfcommon as wc  # noqa: E402

DEFAULT_STEP_TIMEOUT = 3600
DEFAULT_READY_TIMEOUT = 180


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def out_dir(root, change):
    return wc.changes_dir(root, change) if change else Path(root) / ".check"


def ensure_ignored(root):
    for rel in ("changes/", ".check/"):
        if not wc.is_ignored(root, rel + "probe"):
            raise wc.WfError(f"{rel} is not gitignored. Add '{rel}' to .gitignore so check output does not dirty the working tree", 2)


# ---------------------------------------------------------------- services

class Service:
    def __init__(self, name, spec, root, log_dir):
        self.name = name
        self.spec = spec
        self.root = Path(root)
        self.log_dir = log_dir
        self.proc = None
        self.log = None

    def start(self):
        cwd = self.root / self.spec.get("cwd", ".")
        argv = wc.resolve_cmd(self.spec["cmd"], cwd)
        env = dict(os.environ)
        env.update({k: str(v) for k, v in self.spec.get("env", {}).items()})
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log = open(self.log_dir / f"service-{self.name}.log", "ab")
        self.proc = subprocess.Popen(argv, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                                     stdout=self.log, stderr=subprocess.STDOUT, **wc.popen_group_kwargs())

    def already_answering(self):
        """If the ready URL already answers before we start, another process holds that spot (a leftover process, another app)."""
        url = (self.spec.get("ready") or {}).get("url")
        if not url:
            return False
        try:
            with urllib.request.urlopen(url, timeout=2):  # noqa: S310
                return True
        except urllib.error.HTTPError:
            return True
        except (urllib.error.URLError, OSError):
            return False

    def wait_ready(self):
        ready = self.spec.get("ready") or {}
        url = ready.get("url")
        timeout = ready.get("timeout_s", DEFAULT_READY_TIMEOUT)
        if not url:
            time.sleep(ready.get("sleep_s", 0))
            return True, "no readiness check"
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                return False, f"exited before ready (exit {self.proc.returncode})"
            try:
                with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310 (local URL from config)
                    if r.status < 500:
                        return True, f"{url} → {r.status}"
            except urllib.error.HTTPError as e:
                if e.code < 500:
                    return True, f"{url} → {e.code}"
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(2)
        return False, f"{url} did not answer within {timeout}s"

    def stop(self):
        """Stop only the process we started (and its children). A process that escapes the tree like a daemon is not caught,
        so service commands must run in the foreground to the end (e.g. Gradle with --no-daemon)."""
        wc.kill_tree(self.proc)
        if self.log:
            self.log.close()


# ---------------------------------------------------------------- run

def run_step(step, idx, root, log_dir, services_cfg):
    name = step["name"]
    cwd = Path(root) / step.get("cwd", ".")
    started = time.time()
    result = {"name": name, "cwd": step.get("cwd", "."), "services": step.get("services", [])}
    running = []
    try:
        for sname in step.get("services", []):
            if sname not in services_cfg:
                raise wc.WfError(f"step {name}: undefined service {sname}", 2)
            svc = Service(sname, services_cfg[sname], root, log_dir)
            if svc.already_answering():
                result.update(exit=None, status="FAIL", duration_s=round(time.time() - started, 1),
                              reason=f"service {sname}: the ready URL already answers before start. A leftover process or another app is using the port")
                return result
            svc.start()
            running.append(svc)
            ok, msg = svc.wait_ready()
            result.setdefault("service_ready", {})[sname] = msg
            if not ok:
                result.update(exit=None, status="FAIL", reason=f"service {sname}: {msg}",
                              duration_s=round(time.time() - started, 1))
                return result
        try:
            argv = wc.resolve_cmd(step["cmd"], cwd)
        except wc.WfError as e:
            result.update(exit=None, status="FAIL", reason=str(e), duration_s=round(time.time() - started, 1))
            return result
        result["argv"] = [Path(argv[0]).name, *argv[1:]]
        env = dict(os.environ)
        env.update({k: str(v) for k, v in step.get("env", {}).items()})
        log_path = log_dir / f"{idx:02d}-{name.replace(' ', '_')}.log"
        log_dir.mkdir(parents=True, exist_ok=True)
        with open(log_path, "wb") as fh:
            proc = subprocess.Popen(argv, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=fh,
                                    stderr=subprocess.STDOUT, **wc.popen_group_kwargs())
            try:
                code = proc.wait(timeout=step.get("timeout_s", DEFAULT_STEP_TIMEOUT))
                reason = None
            except subprocess.TimeoutExpired:
                wc.kill_tree(proc)  # stops children too (node, browsers, ...)
                code = None
                reason = f"timed out after {step.get('timeout_s', DEFAULT_STEP_TIMEOUT)}s"
        text = log_path.read_text(encoding="utf-8", errors="replace")
        tail = [ln for ln in text.splitlines() if ln.strip()][-3:]
        result.update(exit=code, status="PASS" if code == 0 else "FAIL", reason=reason,
                      log=log_path.name, tail=tail, duration_s=round(time.time() - started, 1))
        return result
    finally:
        for svc in reversed(running):
            svc.stop()


def render_txt(rec):
    lines = [f"Check: started {rec['started_at']} · finished {rec['finished_at'][11:19]} · HEAD {wc.short(rec['head'])} · "
             f"working tree {'clean' if rec['clean'] else 'dirty (check invalid)'}",
             f"config {rec['config_hash']}"]
    if rec.get("only"):
        lines.append(f"selected steps only: {', '.join(rec['only'])} (not a full check)")
    repeat = rec.get("repeat", 1)
    for i, s in enumerate(rec["steps"], 1):
        code = s.get("exit")
        mark = f"exit {code}" if code is not None else (s.get("reason") or "not run")
        run = f"[run {s['run']}/{repeat}] " if repeat > 1 else ""
        lines.append(f"[{i}] {run}{s['name']} ... {mark} ({s.get('duration_s', 0)}s)")
        if s["status"] != "PASS" and s.get("tail"):
            for t in s["tail"]:
                lines.append(f"      | {t}")
    if repeat > 1:
        lines.append(f"repeat: {rec.get('runs_passed', 0)} of {repeat} runs passed")
    lines.append(f"result: {rec['result']}")
    return "\n".join(lines) + "\n"


def render_record_block(rec):
    names = " / ".join(dict.fromkeys(s["name"] for s in rec["steps"]))
    repeat = rec.get("repeat", 1)
    times = f" · {repeat} runs in a row" if repeat > 1 else ""
    scope = "selected steps only (not a full check) · " if rec.get("only") else ""
    if rec["result"] in ("PASS", "PARTIAL"):
        body = f"HEAD {wc.short(rec['head'])} · {scope}{names} all exit 0{times}"
    else:
        failed = ", ".join(dict.fromkeys(s["name"] for s in rec["steps"] if s["status"] != "PASS"))
        tally = f" · {rec.get('runs_passed', 0)} of {repeat} runs passed" if repeat > 1 else ""
        body = f"HEAD {wc.short(rec['head'])} · {scope}failed: {failed}{tally}"
    return f"(check script summary, pasted as is)\n{body}\nchecked at {rec['finished_at']}\n"


def cmd_run(args):
    root = wc.repo_root()
    cfg = wc.load_config(root)
    ensure_ignored(root)
    steps = cfg.get("check") or []
    only = list(dict.fromkeys(args.only or []))
    unknown = [n for n in only if n not in {st["name"] for st in steps}]
    if unknown:
        raise wc.WfError(f"--only: step names not in check: {unknown}. Available: {[st['name'] for st in steps]}", 2)
    if args.repeat < 1:
        raise wc.WfError("--repeat must be 1 or more", 2)
    od = out_dir(root, args.change)
    head = wc.head(root)
    sh = wc.short(head)
    # Partial runs are recorded per run under runs/. They never overwrite the full check record (the one --verify reads).
    if only:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        od = od / "runs"
        base = f"check-{sh}-{stamp}"
    else:
        base = f"check-{sh}"
    od.mkdir(parents=True, exist_ok=True)
    clean = wc.is_clean(root)
    rec = {"kind": "check", "started_at": now(), "head": head, "clean": clean,
           "config_hash": wc.config_hash(root), "change": args.change, "only": only, "repeat": args.repeat,
           "steps": []}
    if not clean:
        dirty = [p for _, p in wc.status_entries(root)][:20]
        rec.update(finished_at=now(), result="INVALID", dirty=dirty)
        wc.write_json(od / f"{base}.json", rec)
        (od / f"{base}.txt").write_text(render_txt(rec) + "uncommitted changes:\n  " + "\n  ".join(dirty) + "\n",
                                        encoding="utf-8")
        print(f"check invalid: there are uncommitted changes ({len(dirty)}). Commit first.", file=sys.stderr)
        return 4
    if not steps:
        rec.update(finished_at=now(), result="NO CHECKS")
        wc.write_json(od / f"{base}.json", rec)
        print("no checks: check in evident.json is empty. Every REQ on the S track stays unverified", file=sys.stderr)
        return 3
    runs_passed = 0
    for run in range(1, args.repeat + 1):
        log_dir = od / f"{base}-logs" / (f"run-{run}" if args.repeat > 1 else "")
        run_ok = True
        for i, step in enumerate(steps, 1):
            if only and step["name"] not in only:
                continue
            tag = f"run {run}/{args.repeat} " if args.repeat > 1 else ""
            print(f"[{i}/{len(steps)}] {tag}{step['name']} ...", flush=True)
            res = run_step(step, i, root, log_dir, cfg.get("services", {}))
            res["run"] = run
            rec["steps"].append(res)
            run_ok = run_ok and res["status"] == "PASS"
            print(f"      {res['status']} exit={res.get('exit')} {res.get('reason') or ''}", flush=True)
        runs_passed += run_ok
    rec["runs_passed"] = runs_passed
    rec["partial"] = bool(only)
    all_pass = runs_passed == args.repeat
    rec["result"] = ("PARTIAL" if only else "PASS") if all_pass else "FAIL"
    rec["finished_at"] = now()
    # Invalid if the working tree changed during the check
    if wc.head(root) != head or not wc.is_clean(root):
        rec["result"] = "INVALID"
        rec["reason"] = "HEAD or the working tree changed during the check"
    wc.write_json(od / f"{base}.json", rec)
    (od / f"{base}.txt").write_text(render_txt(rec), encoding="utf-8")
    if rec["result"] == "INVALID":
        print(f"check invalid: {rec['reason']}", file=sys.stderr)
        return 4
    block = render_record_block(rec)
    (od / f"{base}-record.md").write_text(block, encoding="utf-8")
    print(render_txt(rec))
    print(block)
    print(f"output: {od / f'{base}.txt'}")
    return 0 if all_pass else 1


def latest_record(od):
    files = sorted(Path(od).glob("check-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return (files[0], wc.read_json(files[0])) if files else (None, None)


def cmd_verify(args):
    root = wc.repo_root()
    od = out_dir(root, args.change)
    path, rec = latest_record(od)
    if not rec:
        print("no check record. Run check.py first.", file=sys.stderr)
        return 1
    cur = wc.head(root)
    problems = []
    if rec.get("result") != "PASS":
        problems.append(f"the check result is '{rec.get('result')}'")
    if rec.get("head") != cur:
        problems.append(f"check HEAD {wc.short(rec.get('head', ''))} ≠ current HEAD {wc.short(cur)}. Commits were made after the check")
    if not wc.is_clean(root):
        problems.append("the working tree has uncommitted changes")
    if rec.get("config_hash") != wc.config_hash(root):
        problems.append("evident.json changed after the check")
    if problems:
        print(f"invalid ({path.name}):\n  - " + "\n  - ".join(problems), file=sys.stderr)
        return 1
    print(f"valid: final check HEAD {wc.short(cur)} = current HEAD ({path.name})")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Evident checks")
    ap.add_argument("--change", help="S/N track change ID (output goes to changes/<id>/). Defaults to .check/")
    ap.add_argument("--verify", action="store_true", help="confirm the latest check is still valid for the current HEAD")
    ap.add_argument("--only", action="append",
                    help="run only the step with this name (repeatable). Output goes to runs/ per run and --verify does not read it")
    ap.add_argument("--repeat", type=int, default=1,
                    help="run the selected steps N times in a row (to check flakiness). All N runs must pass")
    args = ap.parse_args()
    return cmd_verify(args) if args.verify else cmd_run(args)


if __name__ == "__main__":
    wc.main_guard(main)
