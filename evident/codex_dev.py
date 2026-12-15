"""Evident Codex wrapper.

  python .claude/evident/codex_dev.py --change <id> --slice <N> --input <input package.md> [--model m] [--resume <thread>]

The implementation check (impl_check start/end) happens outside this wrapper. This wrapper only makes the Codex call and the Codex-specific checks.
  - Usage: if the snapshot saved after the previous call is at or above the threshold and the reset has not passed, it does not call (exit 4)
  - The prompt is passed on stdin (Windows codex.cmd truncates multi-line arguments)
  - If forbidden_strings appear as whole words in executed commands or MCP tool arguments, it fails (exit 6). The surrounding text is kept in forbidden_contexts
Output: changes/<id>/impl/slice-<N>-codex.{jsonl,err,output.md,json}
Environment variable EVIDENT_CODEX_BIN: leading argv for running codex (JSON array). For tests.
"""
import argparse
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# No __pycache__ next to the scripts: an untracked file in the project would make the working tree dirty.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wfcommon as wc  # noqa: E402

CODEX_HOME = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def iso(epoch):
    return datetime.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds") if epoch else None


def usage_file(root):
    # changes/ is gitignored, so this does not dirty the working tree
    return Path(root) / "changes" / ".evident-codex-usage.json"


def read_codex_usage(thread_id):
    """Read rate-limit usage from the last token_count in the thread rollout."""
    if not thread_id:
        return None
    files = glob.glob(os.path.join(CODEX_HOME, "sessions", "**", f"rollout-*-{thread_id}.jsonl"), recursive=True)
    if not files:
        return None
    last = None
    with open(max(files, key=os.path.getmtime), encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"token_count"' in line:
                last = line
    if not last:
        return None
    p = json.loads(last).get("payload", {})
    rl = p.get("rate_limits") or {}
    windows = {}
    for name in ("primary", "secondary"):
        w = rl.get(name)
        if w:
            windows[name] = {"used_percent": w.get("used_percent"), "window_minutes": w.get("window_minutes"),
                             "resets_at": iso(w.get("resets_at"))}
    pcts = [w["used_percent"] for w in windows.values() if w.get("used_percent") is not None]
    return {"captured_at": now(), "thread_id": thread_id, "windows": windows,
            "max_used_percent": max(pcts) if pcts else None}


def read_codex_models(thread_id):
    """Read the model actually used from turn_context in the thread rollout (--json events carry no model name)."""
    if not thread_id:
        return []
    files = glob.glob(os.path.join(CODEX_HOME, "sessions", "**", f"rollout-*-{thread_id}.jsonl"), recursive=True)
    if not files:
        return []
    models = set()
    with open(max(files, key=os.path.getmtime), encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"turn_context"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            p = e.get("payload") if isinstance(e, dict) else None
            if e.get("type") == "turn_context" and isinstance(p, dict) and isinstance(p.get("model"), str):
                models.add(p["model"])
    return sorted(models)


def usage_block(root, threshold):
    try:
        snap = json.loads(usage_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pct = snap.get("max_used_percent")
    if pct is None or pct < threshold:
        return None
    cur = datetime.datetime.now().astimezone()
    for w in snap.get("windows", {}).values():
        if (w.get("used_percent") or 0) >= threshold and w.get("resets_at") \
                and datetime.datetime.fromisoformat(w["resets_at"]) > cur:
            return {"used_percent": w["used_percent"], "resets_at": w["resets_at"], "snapshot_at": snap.get("captured_at")}
    return None


def codex_argv():
    override = os.environ.get("EVIDENT_CODEX_BIN")
    if override:
        return json.loads(override)
    exe = shutil.which("codex")
    if not exe:
        raise wc.WfError("codex CLI not found", 2)
    return [exe]


def build_cmd(cfg, root, model, resume, out_md):
    ccfg = cfg.get("codex", {})
    conf = ["-c", 'sandbox_mode="workspace-write"',
            "-c", f"sandbox_workspace_write.network_access={'true' if ccfg.get('network', True) else 'false'}"]
    roots = [os.path.expanduser(r) for r in ccfg.get("writable_roots", [])]
    if roots:
        conf += ["-c", "sandbox_workspace_write.writable_roots=" + json.dumps(roots)]
    for k, v in ccfg.get("env", {}).items():
        conf += ["-c", f"shell_environment_policy.set.{k}={json.dumps(os.path.expanduser(str(v)))}"]
    model_args = ["-m", model] if model else []
    base = codex_argv()
    if resume:
        return [*base, "exec", "resume", resume, *model_args, *conf, "--json", "-o", str(out_md), "-"]
    return [*base, "exec", *model_args, *conf, "-C", str(root), "--json", "-o", str(out_md), "-"]


def find_forbidden(forbidden, commands):
    """Find forbidden strings as whole words. A letter, digit or _ on either side makes it a different name
    (e.g. `.env` matches `cat .env` and `.env.local` but not `os.environ` or `process.env_x`)."""
    hits, contexts = set(), []
    for f in forbidden:
        if not f:
            continue
        pat = re.compile(r"(?<![\w])" + re.escape(f) + r"(?![\w])")
        for c in commands:
            m = pat.search(c)
            if m:
                hits.add(f)
                contexts.append({"string": f, "context": c[max(0, m.start() - 40):m.end() + 40]})
    return sorted(hits), contexts[:20]


def parse_events(text):
    thread, commands, mcp, models = None, [], [], set()
    for line in text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("type") == "thread.started":
            thread = e.get("thread_id")
        for key in ("model",):
            if isinstance(e.get(key), str):
                models.add(e[key])
        item = e.get("item") or {}
        if e.get("type") == "item.started" and item.get("type") == "command_execution":
            commands.append(str(item.get("command", "")))
        if e.get("type") == "item.started" and item.get("type") == "mcp_tool_call":
            commands.append(json.dumps(item.get("arguments", ""), ensure_ascii=False))
            mcp.append(item.get("tool", ""))
    return thread, commands, mcp, sorted(models)


def main():
    ap = argparse.ArgumentParser(description="Evident Codex wrapper")
    ap.add_argument("--change", required=True)
    ap.add_argument("--slice", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--model")
    ap.add_argument("--resume")
    a = ap.parse_args()
    root = wc.repo_root()
    cfg = wc.load_config(root)
    model = a.model or cfg.get("models", {}).get("codex_default")
    idir = wc.changes_dir(root, a.change) / "impl"
    idir.mkdir(parents=True, exist_ok=True)
    wc.check_id(a.slice, "slice ID")
    base = idir / f"slice-{a.slice}-codex"
    prompt = Path(a.input).read_text(encoding="utf-8")
    threshold = float(cfg.get("codex", {}).get("usage_stop_percent", 90))
    blocked = usage_block(root, threshold)
    if blocked:
        summary = {"started_at": now(), "requested_model": model, "skipped": "CODEX_USAGE_THRESHOLD",
                   "threshold": threshold, **blocked}
        wc.write_json(base.with_suffix(".json"), summary)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 4
    cmd = build_cmd(cfg, root, model, a.resume, base.with_suffix(".output.md"))
    started = now()
    with tempfile.TemporaryFile() as src, open(base.with_suffix(".jsonl"), "wb") as out, \
            open(base.with_suffix(".err"), "wb") as err:
        src.write(prompt.encode("utf-8"))
        src.seek(0)
        code = subprocess.run(cmd, cwd=str(root), stdin=src, stdout=out, stderr=err).returncode
    text = base.with_suffix(".jsonl").read_text(encoding="utf-8", errors="replace")
    thread, commands, mcp, models = parse_events(text)
    hits, contexts = find_forbidden(cfg.get("forbidden_strings", []), commands)
    usage = None
    try:
        usage = read_codex_usage(thread or a.resume)
        if usage:
            wc.write_json(usage_file(root), usage)
    except (OSError, ValueError) as exc:
        usage = {"error": type(exc).__name__}
    try:
        models = sorted(set(models) | set(read_codex_models(thread or a.resume)))
    except OSError:
        pass
    summary = {"started_at": started, "ended_at": now(), "requested_model": model,
               "actual_models": models or None,
               "model_mismatch": bool(models and model and any(m != model for m in models)), "codex_exit": code, "thread_id": thread or a.resume,
               "resumed": bool(a.resume), "commands": len(commands), "mcp_calls": len(mcp),
               "forbidden_hits": hits, "forbidden_contexts": contexts, "usage": usage}
    # codex_exit is the Codex process exit code; wrapper_exit is this wrapper's verdict (6 = forbidden string). Both are kept so they are not confused.
    summary["wrapper_exit"] = 6 if hits else code
    wc.write_json(base.with_suffix(".json"), summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if hits:
        print("A forbidden string appeared in a command Codex ran. Do not commit the result.", file=sys.stderr)
        return 6
    return code


if __name__ == "__main__":
    wc.main_guard(main)
