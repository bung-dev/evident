"""Evident shared helpers: config loading, git state, path patterns, command resolution.

Standard library only. Every project-specific value is read from .claude/evident.json.
"""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

CONFIG_REL = ".claude/evident.json"


class WfError(Exception):
    """An error to show the user. Carries an exit code."""

    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def run_git(root, *args, check=True):
    p = subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise WfError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout


def repo_root(start=None):
    start = Path(start or os.getcwd())
    # git prints paths as UTF-8. Without an explicit encoding, a non-UTF-8 Windows locale (e.g. cp949) crashes on non-ASCII paths.
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(start), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise WfError("not a git repository. Evident needs a git repository", 2)
    return Path(p.stdout.strip())


def decode_output(raw):
    """Decode external command output (bytes). If it is not UTF-8, fall back to the console code page (OEM for Windows cmd.exe)."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    import locale
    for enc in (("oem",) if os.name == "nt" else ()) + (locale.getpreferredencoding(False),):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def config_path(root):
    override = os.environ.get("EVIDENT_CONFIG")
    return Path(override) if override else Path(root) / CONFIG_REL


def load_config(root):
    path = config_path(root)
    if not path.is_file():
        raise WfError(f"config file not found: {path}. Run /evident:init to set it up", 2)
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise WfError(f"config file JSON error: {e}", 2)
    cfg.setdefault("base_branch", "main")
    cfg.setdefault("check", [])
    cfg.setdefault("services", {})
    cfg.setdefault("protected_paths", [])
    cfg.setdefault("forbidden_strings", [])
    return cfg


def file_hash(path):
    path = Path(path)
    if not path.is_file():
        return None
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def config_hash(root):
    return file_hash(config_path(root))


def head(root):
    return run_git(root, "rev-parse", "HEAD").strip()


def short(sha):
    return sha[:7]


def status_entries(root):
    """git status entries as [(XY, path)]. Ignored files are not listed. Untracked files are listed one by one."""
    out = run_git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    entries = []
    parts = out.split("\0")
    i = 0
    while i < len(parts):
        item = parts[i]
        i += 1
        if not item:
            continue
        xy, path = item[:2], item[3:]
        entries.append((xy, path))
        if xy[0] in "RC" and i < len(parts):  # rename: the next entry is the original path, which is checked too
            orig = parts[i]
            i += 1
            if orig:
                entries.append((xy, orig))
    return entries


def changed_between(root, a, b):
    """Paths changed between two commits. Renames are off (--no-renames) so both old and new paths appear. -z keeps non-ASCII paths intact."""
    out = run_git(root, "diff", "--name-only", "--no-renames", "-z", a, b)
    return [p for p in out.split("\0") if p]


def refs_snapshot(root):
    """Commits every branch and tag points to. Catches an implementer moving some other branch."""
    out = run_git(root, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/tags")
    return dict(line.split(" ", 1) for line in out.splitlines() if " " in line)


def remote_refs_snapshot(root):
    """Commits the remote-tracking branches (refs/remotes) point to. A push does not move HEAD, so this is the only after-the-fact signal."""
    out = run_git(root, "for-each-ref", "--format=%(refname) %(objectname)", "refs/remotes")
    return dict(line.split(" ", 1) for line in out.splitlines() if " " in line)


def is_clean(root):
    return not status_entries(root)


def is_ignored(root, rel):
    p = subprocess.run(["git", "check-ignore", "-q", rel], cwd=str(root))
    return p.returncode == 0


def _glob_to_regex(pattern):
    """Glob with '**' support. '/' separates path segments, '*' matches one segment, '**' matches any number."""
    pattern = pattern.replace("\\", "/")
    out = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def protected_patterns(cfg):
    pats = list(cfg.get("protected_paths", []))
    # The config file itself is always protected.
    if CONFIG_REL not in pats:
        pats.append(CONFIG_REL)
    return pats


def match_any(path, patterns):
    path = path.replace("\\", "/")
    for pat in patterns:
        if _glob_to_regex(pat).match(path) or fnmatch.fnmatch(path, pat):
            return pat
    return None


def os_key():
    return "windows" if os.name == "nt" else "posix"


def kill_tree(proc):
    """Stop a process we started, along with its children (taskkill /T on Windows)."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()


def popen_group_kwargs():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def resolve_cmd(cmd, cwd):
    """cmd: a list, or {"windows": [...], "posix": [...]}. Resolves the first argument to the real executable path."""
    if isinstance(cmd, dict):
        if os_key() not in cmd:
            raise WfError(f"no command for this OS ({os_key()}): {cmd}", 2)
        cmd = cmd[os_key()]
    if not cmd:
        raise WfError("empty command", 2)
    exe = cmd[0]
    cwd = Path(cwd)
    found = None
    if os.sep in exe or "/" in exe:
        cand = (cwd / exe).resolve()
        if cand.exists():
            found = str(cand)
    else:
        local = cwd / exe
        if local.is_file():
            found = str(local.resolve())
        else:
            found = shutil.which(exe, path=str(cwd) + os.pathsep + os.environ.get("PATH", "")) or shutil.which(exe)
    if not found:
        raise WfError(f"executable not found: {exe} (cwd {cwd})", 2)
    return [found, *cmd[1:]]


SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def check_id(value, what="change ID"):
    if not value or not SAFE_ID.match(value):
        raise WfError(f"invalid {what}: {value!r} (letters, digits, _ and - only)", 2)
    return value


def changes_dir(root, change_id):
    return Path(root) / "changes" / check_id(change_id)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main_guard(fn):
    """Turn a WfError into a readable message and an exit code."""
    for stream in (sys.stdout, sys.stderr):  # keep non-ASCII text and symbols intact on legacy Windows consoles
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    try:
        sys.exit(fn() or 0)
    except WfError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(e.code)
