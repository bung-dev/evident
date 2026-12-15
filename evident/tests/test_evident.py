"""Evident script regression tests. They run the scripts for real in temporary git repositories.

  python -m unittest discover -s .claude/evident/tests -v
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
PY = sys.executable


def sh(cwd, *args, check=True, stdin=None, env=None):
    p = subprocess.run(list(args), cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", input=stdin, env=env)
    if check and p.returncode != 0:
        raise AssertionError(f"{args} → {p.returncode}\n{p.stdout}\n{p.stderr}")
    return p


# A tiny local web server for the service tests. http.server.HTTPServer is avoided on purpose:
# it resolves the machine's host name while binding, which can take longer than the ready timeout on macOS.
WEB_SERVER = ("import http.server, socketserver, sys; "
              "socketserver.TCPServer(('127.0.0.1', int(sys.argv[1])), http.server.SimpleHTTPRequestHandler).serve_forever()")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Repo:
    def __init__(self, cfg, subdir=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        if subdir:
            self.root = self.root / subdir
            self.root.mkdir(parents=True)
        sh(self.root, "git", "init", "-q", "-b", "main")
        sh(self.root, "git", "config", "user.email", "t@example.com")
        sh(self.root, "git", "config", "user.name", "t")
        sh(self.root, "git", "config", "core.autocrlf", "false")
        (self.root / ".gitignore").write_text("changes/\n.check/\n", encoding="utf-8")
        (self.root / ".claude").mkdir()
        self.write_cfg(cfg)
        (self.root / "src").mkdir()
        (self.root / "src" / "app.txt").write_text("v1\n", encoding="utf-8")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "t1.txt").write_text("test\n", encoding="utf-8")
        self.commit("chore: start")

    def write_cfg(self, cfg):
        (self.root / ".claude" / "evident.json").write_text(json.dumps(cfg), encoding="utf-8")

    def commit(self, msg):
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", msg)

    def run(self, script, *args, check=False, stdin=None, env=None):
        return sh(self.root, PY, str(SCRIPTS / script), *args, check=check, stdin=stdin, env=env)

    def close(self):
        self.tmp.cleanup()


BASE_CFG = {
    "base_branch": "main",
    "check": [
        {"name": "ok step", "cmd": [PY, "-c", "print('42 tests passed')"]},
    ],
    "protected_paths": ["tests/**"],
    "forbidden_strings": ["secret-file.json"],
    "models": {"codex_default": "m-test"},
}


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(BASE_CFG)

    def tearDown(self):
        self.r.close()

    def test_pass_and_verify(self):
        p = self.r.run("check.py")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("result: PASS", p.stdout)
        self.assertIn("check script summary", p.stdout)
        head = sh(self.r.root, "git", "rev-parse", "--short=7", "HEAD").stdout.strip()
        self.assertTrue((self.r.root / ".check" / f"check-{head}.txt").is_file())
        v = self.r.run("check.py", "--verify")
        self.assertEqual(v.returncode, 0, v.stderr)

    def test_verify_fails_after_new_commit(self):
        self.assertEqual(self.r.run("check.py").returncode, 0)
        (self.r.root / "src" / "app.txt").write_text("v2\n", encoding="utf-8")
        self.r.commit("fix: change")
        v = self.r.run("check.py", "--verify")
        self.assertEqual(v.returncode, 1)
        self.assertIn("Commits were made after the check", v.stderr)

    def test_dirty_tree_is_invalid(self):
        (self.r.root / "src" / "app.txt").write_text("dirty\n", encoding="utf-8")
        p = self.r.run("check.py")
        self.assertEqual(p.returncode, 4)
        self.assertIn("check invalid", p.stderr)

    def test_failing_step(self):
        cfg = dict(BASE_CFG, check=[{"name": "bad", "cmd": [PY, "-c", "import sys; print('boom'); sys.exit(3)"]}])
        self.r.write_cfg(cfg)
        self.r.commit("chore: config")
        p = self.r.run("check.py")
        self.assertEqual(p.returncode, 1)
        self.assertIn("exit 3", p.stdout)
        self.assertIn("boom", p.stdout)
        self.assertNotEqual(self.r.run("check.py", "--verify").returncode, 0)

    def test_empty_check(self):
        self.r.write_cfg(dict(BASE_CFG, check=[]))
        self.r.commit("chore: config")
        self.assertEqual(self.r.run("check.py").returncode, 3)

    def test_requires_gitignore(self):
        (self.r.root / ".gitignore").write_text("", encoding="utf-8")
        self.r.commit("chore: empty gitignore")
        p = self.r.run("check.py")
        self.assertEqual(p.returncode, 2)
        self.assertIn("gitignore", p.stderr)

    def test_change_dir_output(self):
        p = self.r.run("check.py", "--change", "20261111-x")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(list((self.r.root / "changes" / "20261111-x").glob("check-*.json")))
        self.assertEqual(self.r.run("check.py", "--verify", "--change", "20261111-x").returncode, 0)

    def test_only_writes_runs_and_keeps_full_record(self):
        self.assertEqual(self.r.run("check.py").returncode, 0)
        p = self.r.run("check.py", "--only", "ok step")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("result: PARTIAL", p.stdout)
        self.assertIn("selected steps only (not a full check)", p.stdout)
        self.assertNotIn("failed:", p.stdout)
        self.assertEqual(len(list((self.r.root / ".check" / "runs").glob("check-*.json"))), 1)
        head = sh(self.r.root, "git", "rev-parse", "--short=7", "HEAD").stdout.strip()
        full = json.loads((self.r.root / ".check" / f"check-{head}.json").read_text(encoding="utf-8"))
        self.assertEqual(full["result"], "PASS")
        self.assertEqual(self.r.run("check.py", "--verify").returncode, 0)

    def test_only_alone_does_not_satisfy_verify(self):
        self.assertEqual(self.r.run("check.py", "--only", "ok step").returncode, 0)
        self.assertNotEqual(self.r.run("check.py", "--verify").returncode, 0)

    def test_only_unknown_step_is_usage_error(self):
        p = self.r.run("check.py", "--only", "no such step")
        self.assertEqual(p.returncode, 2)
        self.assertIn("no such step", p.stderr)

    def test_repeat_all_pass(self):
        p = self.r.run("check.py", "--repeat", "3")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("repeat: 3 of 3 runs passed", p.stdout)
        self.assertIn("all exit 0 · 3 runs in a row", p.stdout)
        head = sh(self.r.root, "git", "rev-parse", "--short=7", "HEAD").stdout.strip()
        logs = self.r.root / ".check" / f"check-{head}-logs"
        self.assertEqual(sorted(d.name for d in logs.iterdir()), ["run-1", "run-2", "run-3"])
        self.assertEqual(self.r.run("check.py", "--verify").returncode, 0)

    def test_repeat_reports_flaky_run(self):
        # A step that fails only on the second run (the counter lives in an ignored folder)
        flaky = ("import pathlib, sys; p = pathlib.Path('.check/count'); p.parent.mkdir(exist_ok=True); "
                 "n = int(p.read_text()) + 1 if p.exists() else 1; p.write_text(str(n)); sys.exit(1 if n == 2 else 0)")
        self.r.write_cfg(dict(BASE_CFG, check=[{"name": "flaky", "cmd": [PY, "-c", flaky]}]))
        self.r.commit("chore: config")
        p = self.r.run("check.py", "--only", "flaky", "--repeat", "3")
        self.assertEqual(p.returncode, 1)
        self.assertIn("repeat: 2 of 3 runs passed", p.stdout)
        self.assertIn("failed: flaky · 2 of 3 runs passed", p.stdout)
        self.assertIn("result: FAIL", p.stdout)

    def test_repeat_must_be_positive(self):
        self.assertEqual(self.r.run("check.py", "--repeat", "0").returncode, 2)

    def test_service_started_and_stopped(self):
        port = free_port()
        cfg = dict(BASE_CFG)
        cfg["services"] = {"web": {"cmd": [PY, "-c", WEB_SERVER, str(port)],
                                   "ready": {"url": f"http://127.0.0.1:{port}/", "timeout_s": 30}}}
        probe = (f"import urllib.request; urllib.request.urlopen('http://127.0.0.1:{port}/', timeout=5); "
                 "print('service ok')")
        cfg["check"] = [{"name": "uses web", "cmd": [PY, "-c", probe], "services": ["web"]}]
        self.r.write_cfg(cfg)
        self.r.commit("chore: service")
        p = self.r.run("check.py")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        # Was the service stopped?
        import urllib.request
        with self.assertRaises(Exception):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2)

    def test_port_already_in_use_fails(self):
        import http.server
        import socketserver
        import threading
        port = free_port()
        srv = socketserver.TCPServer(("127.0.0.1", port), http.server.SimpleHTTPRequestHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            cfg = dict(BASE_CFG)
            cfg["services"] = {"web": {"cmd": [PY, "-c", "import time; time.sleep(60)"],
                                       "ready": {"url": f"http://127.0.0.1:{port}/", "timeout_s": 5}}}
            cfg["check"] = [{"name": "uses web", "cmd": [PY, "-c", "pass"], "services": ["web"]}]
            self.r.write_cfg(cfg)
            self.r.commit("chore: service")
            p = self.r.run("check.py")
            self.assertEqual(p.returncode, 1)
            self.assertIn("already answers", p.stdout)
        finally:
            srv.shutdown()

    def test_missing_command_recorded_as_fail(self):
        self.r.write_cfg(dict(BASE_CFG, check=[{"name": "nope", "cmd": ["definitely-not-a-cmd-xyz"]}]))
        self.r.commit("chore: config")
        p = self.r.run("check.py")
        self.assertEqual(p.returncode, 1)
        self.assertIn("not found", p.stdout)

    def test_config_change_invalidates_verify(self):
        self.assertEqual(self.r.run("check.py").returncode, 0)
        # Assume a gitignored config file and change only its content (it must be ignored to see the hash differ without a commit)
        (self.r.root / ".gitignore").write_text("changes/\n.check/\n.claude/evident.json\n", encoding="utf-8")
        sh(self.r.root, "git", "rm", "-q", "--cached", ".claude/evident.json")
        self.r.commit("chore: ignore config")
        self.assertEqual(self.r.run("check.py").returncode, 0)
        self.r.write_cfg(dict(BASE_CFG, check=[{"name": "x", "cmd": [PY, "-c", "pass"]}]))
        v = self.r.run("check.py", "--verify")
        self.assertEqual(v.returncode, 1)
        self.assertIn("evident.json", v.stderr)


class ImplCheckTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(BASE_CFG)
        self.start = ["impl_check.py", "start", "--change", "c1", "--slice", "1",
                      "--implementer", "claude", "--model", "m1"]
        self.end = ["impl_check.py", "end", "--change", "c1", "--slice", "1"]

    def tearDown(self):
        self.r.close()

    def summary(self):
        return json.loads((self.r.root / "changes" / "c1" / "impl" / "slice-1-summary.json").read_text(encoding="utf-8"))

    def test_clean_implementation_passes(self):
        self.assertEqual(self.r.run(*self.start).returncode, 0)
        (self.r.root / "src" / "app.txt").write_text("v2\n", encoding="utf-8")
        (self.r.root / "src" / "new.txt").write_text("n\n", encoding="utf-8")
        p = self.r.run(*self.end)
        self.assertEqual(p.returncode, 0, p.stderr)
        s = self.summary()
        self.assertEqual(sorted(s["changed_files"]), ["src/app.txt", "src/new.txt"])
        self.assertEqual(s["requested_model"], "m1")

    def test_line_ending_rewrite_is_warned(self):
        lines = [f"line {i}" for i in range(12)]
        (self.r.root / "src" / "long.txt").write_bytes(("\n".join(lines) + "\n").encode())
        self.r.commit("chore: long file")
        self.assertEqual(self.r.run(*self.start).returncode, 0)
        lines[0] = "changed"
        (self.r.root / "src" / "long.txt").write_bytes(("\r\n".join(lines) + "\r\n").encode())
        p = self.r.run(*self.end)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("line endings changed: src/long.txt", p.stdout)
        self.assertEqual(len(self.summary()["warnings"]), 1)

    def test_normal_edit_has_no_warning(self):
        self.assertEqual(self.r.run(*self.start).returncode, 0)
        (self.r.root / "src" / "app.txt").write_text("v2\n", encoding="utf-8")
        self.assertEqual(self.r.run(*self.end).returncode, 0)
        self.assertEqual(self.summary()["warnings"], [])

    def test_red_failure_is_recorded_in_summary(self):
        red = f'"{PY}" -c "import sys; print(\'1 failed\'); sys.exit(1)"'
        p = self.r.run(*self.start, "--red", red)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("pre-implementation test exit 1", p.stdout)
        self.assertEqual(self.r.run(*self.end).returncode, 0)
        s = self.summary()
        self.assertEqual(s["red"]["exit"], 1)
        self.assertIn("1 failed", s["red"]["tail"])

    def test_red_already_passing_refuses_start(self):
        p = self.r.run(*self.start, "--red", f'"{PY}" -c "print(42)"')
        self.assertEqual(p.returncode, 5)
        self.assertIn("already passes", p.stderr)
        self.assertFalse((self.r.root / "changes" / "c1" / "impl" / "slice-1-start.json").exists())

    def test_red_that_dirties_tree_is_usage_error(self):
        red = f'"{PY}" -c "open(\'src/gen.txt\', \'w\').write(\'x\'); raise SystemExit(1)"'
        self.assertEqual(self.r.run(*self.start, "--red", red).returncode, 2)

    def test_start_without_red_notes_missing_record(self):
        p = self.r.run(*self.start)
        self.assertEqual(p.returncode, 0)
        self.assertIn("no pre-implementation test record", p.stdout)

    def start_file(self):
        return self.r.root / "changes" / "c1" / "impl" / "slice-1-start.json"

    def test_red_command_that_never_ran_is_not_a_red(self):
        p = self.r.run(*self.start, "--red", "definitely-not-a-cmd-xyz test")
        self.assertEqual(p.returncode, 2, p.stderr + p.stdout)
        self.assertIn("did not run", p.stderr)
        self.assertFalse(self.start_file().exists())
        if os.name == "nt":  # cmd.exe cannot run the ./x form
            (self.r.root / ".gitignore").write_text("changes/\n.check/\nrunner.bat\n", encoding="utf-8")
            self.r.commit("chore: ignore")
            (self.r.root / "runner.bat").write_text("@exit /b 1\n", encoding="utf-8")
            p = self.r.run(*self.start, "--red", "./runner test")
            self.assertEqual(p.returncode, 2, p.stderr + p.stdout)
            self.assertIn(".\\x", p.stderr)

    def test_red_expect_found_is_recorded(self):
        red = f'"{PY}" -c "import sys; print(\'LoginTest FAILED\'); sys.exit(1)"'
        p = self.r.run(*self.start, "--effort", "medium", "--red", red, "--red-expect", "LoginTest")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("expected string found", p.stdout)
        self.assertIn("effort medium", p.stdout)
        self.assertEqual(self.r.run(*self.end).returncode, 0)
        s = self.summary()
        self.assertEqual((s["red"]["expect"], s["red"]["expect_found"]), ("LoginTest", True))
        self.assertEqual(s["requested_effort"], "medium")

    def test_red_expect_missing_refuses_start(self):
        red = f'"{PY}" -c "import sys; print(\'compile error\'); sys.exit(1)"'
        p = self.r.run(*self.start, "--red", red, "--red-expect", "LoginTest")
        self.assertEqual(p.returncode, 5, p.stderr + p.stdout)
        self.assertIn("expected string is missing", p.stderr)
        self.assertIn("compile error", p.stderr)
        self.assertFalse(self.start_file().exists())

    def test_red_without_expect_says_so(self):
        red = f'"{PY}" -c "import sys; sys.exit(1)"'
        p = self.r.run(*self.start, "--red", red)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("no --red-expect", p.stdout)

    def test_red_expect_requires_red(self):
        self.assertEqual(self.r.run(*self.start, "--red-expect", "x").returncode, 2)

    def test_red_output_in_console_code_page_is_readable(self):
        try:
            raw = "실패".encode("oem" if os.name == "nt" else "utf-8")
        except (UnicodeEncodeError, LookupError):
            self.skipTest("the console code page cannot represent Hangul")
        red = f'"{PY}" -c "import sys; sys.stdout.buffer.write(bytes({list(raw)})); sys.exit(1)"'
        self.assertEqual(self.r.run(*self.start, "--red", red, "--red-expect", "실패").returncode, 0)
        self.assertEqual(json.loads(self.start_file().read_text(encoding="utf-8"))["red"]["tail"], ["실패"])

    def add_remote(self):
        self.remote = tempfile.TemporaryDirectory()
        self.addCleanup(self.remote.cleanup)
        bare = Path(self.remote.name) / "remote.git"
        sh(self.remote.name, "git", "init", "-q", "--bare", "-b", "main", str(bare))
        sh(self.r.root, "git", "remote", "add", "origin", str(bare))
        sh(self.r.root, "git", "push", "-q", "origin", "main")
        return bare

    def test_detects_push(self):
        self.add_remote()
        self.assertEqual(self.r.run(*self.start).returncode, 0)
        sh(self.r.root, "git", "push", "-q", "origin", "HEAD:refs/heads/sneaky")
        p = self.r.run(*self.end)
        self.assertEqual(p.returncode, 5, p.stderr + p.stdout)
        self.assertIn("suspected remote push", [x["rule"] for x in self.summary()["problems"]])

    def test_detects_remote_branch_delete(self):
        self.add_remote()
        sh(self.r.root, "git", "push", "-q", "origin", "HEAD:refs/heads/old")
        self.assertEqual(self.r.run(*self.start).returncode, 0)
        sh(self.r.root, "git", "push", "-q", "origin", "--delete", "old")
        self.assertEqual(self.r.run(*self.end).returncode, 5)
        self.assertIn("remote branch deleted", [x["rule"] for x in self.summary()["problems"]])

    def test_fetch_by_someone_else_is_only_a_warning(self):
        bare = self.add_remote()
        other = Path(self.remote.name) / "other"
        sh(self.remote.name, "git", "clone", "-q", str(bare), str(other))
        sh(other, "git", "config", "user.email", "o@example.com")
        sh(other, "git", "config", "user.name", "o")
        (other / "src" / "app.txt").write_text("upstream\n", encoding="utf-8")
        sh(other, "git", "commit", "-q", "-am", "feat: someone else")
        sh(other, "git", "push", "-q", "origin", "main")
        self.assertEqual(self.r.run(*self.start).returncode, 0)
        sh(self.r.root, "git", "fetch", "-q", "origin")
        p = self.r.run(*self.end)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertTrue(any("fetch" in w for w in self.summary()["warnings"]))

    def agent_env(self, agent_id, models):
        home = Path(self.r.tmp.name).parent / f"claude_home_{os.getpid()}_{id(self)}"
        d = home / "projects" / "proj" / "session-1" / "subagents"
        d.mkdir(parents=True)
        self.addCleanup(lambda: __import__("shutil").rmtree(home, ignore_errors=True))
        lines = [{"type": "user", "message": {"role": "user", "content": "x"}}]
        lines += [{"type": "assistant", "message": {"role": "assistant", "model": m}} for m in models]
        (d / f"agent-{agent_id}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        return dict(os.environ, CLAUDE_CONFIG_DIR=str(home))

    def test_records_actual_claude_model(self):
        env = self.agent_env("abc123", ["claude-opus-5-5", "claude-opus-5-5"])
        start = [x if x != "m1" else "opus" for x in self.start]
        self.assertEqual(self.r.run(*start).returncode, 0)
        p = self.r.run(*self.end, "--agent-id", "abc123", env=env)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        s = self.summary()
        self.assertEqual((s["actual_models"], s["model_mismatch"]), (["claude-opus-5-5"], False))
        self.assertIn("actual model: claude-opus-5-5", p.stdout)

    def test_reports_model_mismatch_and_missing_transcript(self):
        env = self.agent_env("abc123", ["claude-sonnet-5-5"])
        start = [x if x != "m1" else "opus" for x in self.start]
        self.assertEqual(self.r.run(*start).returncode, 0)
        p = self.r.run(*self.end, "--agent-id", "abc123", env=env)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertTrue(self.summary()["model_mismatch"])
        self.assertIn("the actual model (claude-sonnet-5-5)", p.stdout)
        p = self.r.run(*self.end, "--agent-id", "nope999", env=env)
        self.assertEqual(p.returncode, 0)
        self.assertIsNone(self.summary()["actual_models"])
        self.assertIn("not found", p.stdout)

    def test_start_refuses_dirty_tree(self):
        (self.r.root / "src" / "app.txt").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.r.run(*self.start).returncode, 2)

    def test_detects_commit(self):
        self.r.run(*self.start)
        (self.r.root / "src" / "app.txt").write_text("v2\n", encoding="utf-8")
        self.r.commit("feat: sneaky commit")
        self.assertEqual(self.r.run(*self.end).returncode, 5)
        self.assertIn("no commits", [p["rule"] for p in self.summary()["problems"]])

    def test_detects_protected_modified_and_untracked(self):
        self.r.run(*self.start)
        (self.r.root / "tests" / "t1.txt").write_text("changed\n", encoding="utf-8")
        (self.r.root / "tests" / "deep").mkdir()
        (self.r.root / "tests" / "deep" / "t2.txt").write_text("new\n", encoding="utf-8")
        self.assertEqual(self.r.run(*self.end).returncode, 5)
        self.assertEqual(sorted(self.summary()["protected_paths_changed"]), ["tests/deep/t2.txt", "tests/t1.txt"])

    def test_detects_staged_protected(self):
        self.r.run(*self.start)
        (self.r.root / "tests" / "t1.txt").write_text("staged\n", encoding="utf-8")
        sh(self.r.root, "git", "add", "tests/t1.txt")
        self.assertEqual(self.r.run(*self.end).returncode, 5)

    def test_detects_protected_rename_and_korean_path(self):
        (self.r.root / "tests" / "한글.txt").write_text("k\n", encoding="utf-8")
        self.r.commit("test: non-ASCII path test")
        self.r.run(*self.start)
        sh(self.r.root, "git", "mv", "tests/t1.txt", "moved.txt")
        (self.r.root / "tests" / "한글.txt").write_text("changed\n", encoding="utf-8")
        self.assertEqual(self.r.run(*self.end).returncode, 5)
        self.assertEqual(sorted(self.summary()["protected_paths_changed"]), ["tests/t1.txt", "tests/한글.txt"])

    def test_detects_committed_rename(self):
        self.r.run(*self.start)
        sh(self.r.root, "git", "mv", "tests/t1.txt", "moved.txt")
        sh(self.r.root, "git", "commit", "-q", "-m", "x")
        self.assertEqual(self.r.run(*self.end).returncode, 5)
        self.assertIn("tests/t1.txt", self.summary()["protected_paths_changed"])

    def test_detects_other_branch_moved(self):
        sh(self.r.root, "git", "branch", "other")
        (self.r.root / "src" / "app.txt").write_text("v2\n", encoding="utf-8")
        self.r.commit("feat: second")
        self.r.run(*self.start)
        sh(self.r.root, "git", "branch", "-f", "other", "HEAD")
        self.assertEqual(self.r.run(*self.end).returncode, 5)
        self.assertIn("branch/tag changed", [p["rule"] for p in self.summary()["problems"]])

    def test_rejects_bad_slice_id(self):
        p = self.r.run("impl_check.py", "start", "--change", "c1", "--slice", "1.2", "--implementer", "claude",
                       "--model", "m")
        self.assertEqual(p.returncode, 2)
        p = self.r.run("impl_check.py", "start", "--change", "D:evil", "--slice", "1", "--implementer", "claude",
                       "--model", "m")
        self.assertEqual(p.returncode, 2)

    def test_workflow_json_always_protected(self):
        self.r.run(*self.start)
        self.r.write_cfg(dict(BASE_CFG, check=[]))
        self.assertEqual(self.r.run(*self.end).returncode, 5)
        rules = [p["rule"] for p in self.summary()["problems"]]
        self.assertIn("protected paths", rules)
        self.assertIn("config protected", rules)


class ReviewPackTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(BASE_CFG)
        sh(self.r.root, "git", "checkout", "-q", "-b", "feat/x")
        c = self.r.root / "changes" / "c1"
        c.mkdir(parents=True)
        (c / "spec.md").write_text("### REQ-001 what\n- WHEN a THEN b\n", encoding="utf-8")
        (c / "log.md").write_text("# log\n\n## Decisions\n- implementer: claude / m1\n- S1 test change reason: spec changed\n\n"
                                  "## Progress\n- main session narrative (not given to the reviewer)\n", encoding="utf-8")

    def tearDown(self):
        self.r.close()

    def test_pack_contents(self):
        (self.r.root / "tests" / "t1.txt").write_text("new test\n", encoding="utf-8")
        self.r.commit("test: add failing test")
        (self.r.root / "src" / "app.txt").write_text("impl\n", encoding="utf-8")
        self.r.commit("feat: implement")
        (self.r.root / "tests" / "t1.txt").write_text("weakened\n", encoding="utf-8")
        (self.r.root / "src" / "app.txt").write_text("impl2\n", encoding="utf-8")
        self.r.commit("feat: quietly weaken the test")
        self.assertEqual(self.r.run("check.py", "--change", "c1").returncode, 0)
        p = self.r.run("review_pack.py", "--change", "c1")
        self.assertEqual(p.returncode, 0, p.stderr)
        rd = self.r.root / "changes" / "c1" / "review"
        dec = (rd / "decisions.md").read_text(encoding="utf-8")
        self.assertIn("implementer", dec)
        self.assertNotIn("main session narrative", dec)
        prot = (rd / "protected.md").read_text(encoding="utf-8")
        self.assertIn("| test |", prot)
        self.assertIn("| feat | feat: quietly weaken the test", prot)
        self.assertIn("impl2", (rd / "diff.patch").read_text(encoding="utf-8"))
        self.assertTrue((rd / "check.txt").is_file())
        meta = json.loads((rd / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["protected_commits"], 2)
        commits = (rd / "commits.md").read_text(encoding="utf-8")
        self.assertIn("| feat: implement | src/app.txt |", commits)
        self.assertIn("| feat: quietly weaken the test | src/app.txt, tests/t1.txt |", commits)
        index = (rd / "diff-index.md").read_text(encoding="utf-8")
        self.assertIn("| diff/001.patch | src/app.txt |", index)
        self.assertIn("| diff/002.patch | tests/t1.txt |", index)
        self.assertEqual(meta["diff_parts"], 2)
        self.assertIn("impl2", (rd / "diff" / "001.patch").read_text(encoding="utf-8"))

    def test_large_diff_is_split_into_readable_parts(self):
        sys.path.insert(0, str(SCRIPTS))
        import review_pack
        big = "".join(f"line {i} " + "x" * 40 + "\n" for i in range(3000))  # about 150KB in a single hunk
        (self.r.root / "src" / "한글 큰파일.txt").write_text(big, encoding="utf-8", newline="\n")
        (self.r.root / "src" / "app.txt").write_text("small\n", encoding="utf-8")
        self.r.commit("feat: big file")
        self.assertEqual(self.r.run("review_pack.py", "--change", "c1").returncode, 0)
        rd = self.r.root / "changes" / "c1" / "review"
        parts = sorted((rd / "diff").iterdir())
        self.assertGreater(len(parts), 4)
        for f in parts:
            self.assertLessEqual(f.stat().st_size, review_pack.PART_BYTES + 200, f.name)
        joined = "".join(f.read_text(encoding="utf-8") for f in parts)
        for i in (0, 1500, 2999):
            self.assertIn(f"+line {i} ", joined)
        index = (rd / "diff-index.md").read_text(encoding="utf-8")
        self.assertIn(f"{len(parts)} part(s)", index)
        self.assertIn("| src/한글 큰파일.txt |", index)
        self.assertEqual(index.count("| diff/"), len(parts))
        self.assertEqual(json.loads((rd / "meta.json").read_text(encoding="utf-8"))["diff_parts"], len(parts))

    def test_pack_includes_impl_and_codex_summaries(self):
        impl = self.r.root / "changes" / "c1" / "impl"
        impl.mkdir()
        (impl / "slice-1-summary.json").write_text('{"red": {"exit": 1}}', encoding="utf-8")
        (impl / "slice-1-codex.json").write_text('{"model_mismatch": true}', encoding="utf-8")
        (impl / "slice-1-codex.jsonl").write_text("{}\n", encoding="utf-8")
        self.assertEqual(self.r.run("review_pack.py", "--change", "c1").returncode, 0)
        names = sorted(f.name for f in (self.r.root / "changes" / "c1" / "review" / "impl").iterdir())
        self.assertEqual(names, ["slice-1-codex.json", "slice-1-summary.json"])


class ForbiddenMatchTests(unittest.TestCase):
    def test_word_boundary_matching(self):
        sys.path.insert(0, str(SCRIPTS))
        import codex_dev
        cmds = ["with patch.dict(os.environ, X=1)", "echo process.env_x", "cat .env", "type .env.local",
                "cat C:/k/service-key.json", "cat myservice-key.json"]
        hits, ctx = codex_dev.find_forbidden([".env", "service-key.json", ""], cmds)
        self.assertEqual(hits, [".env", "service-key.json"])
        self.assertEqual([c["context"] for c in ctx], ["cat .env", "type .env.local", "cat C:/k/service-key.json"])


class CodexDevTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(BASE_CFG)
        fake = self.r.root.parent / f"fake_codex_{os.getpid()}_{id(self)}.py"
        fake.write_text(
            "import sys, json\n"
            "prompt = sys.stdin.buffer.read().decode('utf-8')\n"
            "out = sys.argv[sys.argv.index('-o') + 1]\n"
            "open(out, 'w', encoding='utf-8').write('done: ' + prompt[:20])\n"
            "print(json.dumps({'type': 'thread.started', 'thread_id': 'th-1'}))\n"
            "cmd = 'cat secret-file.json' if 'LEAK' in prompt else 'ls'\n"
            "print(json.dumps({'type': 'item.started', 'item': {'type': 'command_execution', 'command': cmd}}))\n"
            "sys.stderr.write(' '.join(sys.argv[1:]))\n", encoding="utf-8")
        self.fake = fake
        self.env = dict(os.environ, EVIDENT_CODEX_BIN=json.dumps([PY, str(fake)]), CODEX_HOME=str(self.r.root / "nocodex"))
        self.inp = self.r.root.parent / f"input_{os.getpid()}_{id(self)}.md"

    def tearDown(self):
        self.fake.unlink(missing_ok=True)
        self.inp.unlink(missing_ok=True)
        self.r.close()

    def test_normal_call(self):
        self.inp.write_text("구현해 줘\n여러 줄", encoding="utf-8")
        p = self.r.run("codex_dev.py", "--change", "c1", "--slice", "1", "--input", str(self.inp), env=self.env)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        s = json.loads((self.r.root / "changes/c1/impl/slice-1-codex.json").read_text(encoding="utf-8"))
        self.assertEqual(s["thread_id"], "th-1")
        self.assertEqual(s["requested_model"], "m-test")
        self.assertEqual(s["forbidden_hits"], [])
        err = (self.r.root / "changes/c1/impl/slice-1-codex.err").read_text(encoding="utf-8")
        self.assertIn('sandbox_mode="workspace-write"', err)
        self.assertIn("network_access=true", err)
        self.assertIn("-m m-test", err)

    def test_actual_model_from_rollout(self):
        sessions = self.r.root / "nocodex" / "sessions" / "2026" / "11" / "10"
        sessions.mkdir(parents=True)
        lines = [{"type": "session_meta", "payload": {"id": "th-1"}},
                 {"type": "turn_context", "payload": {"model": "m-actual"}}]
        (sessions / "rollout-2026-11-10T00-00-00-th-1.jsonl").write_text(
            "\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        self.inp.write_text("implement this", encoding="utf-8")
        p = self.r.run("codex_dev.py", "--change", "c1", "--slice", "1", "--input", str(self.inp), env=self.env)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        s = json.loads((self.r.root / "changes/c1/impl/slice-1-codex.json").read_text(encoding="utf-8"))
        self.assertEqual(s["actual_models"], ["m-actual"])
        self.assertTrue(s["model_mismatch"])

    def test_no_rollout_leaves_model_unknown(self):
        self.inp.write_text("implement this", encoding="utf-8")
        self.assertEqual(self.r.run("codex_dev.py", "--change", "c1", "--slice", "1", "--input", str(self.inp),
                                    env=self.env).returncode, 0)
        s = json.loads((self.r.root / "changes/c1/impl/slice-1-codex.json").read_text(encoding="utf-8"))
        self.assertIsNone(s["actual_models"])
        self.assertFalse(s["model_mismatch"])

    def test_forbidden_string(self):
        self.inp.write_text("LEAK please", encoding="utf-8")
        p = self.r.run("codex_dev.py", "--change", "c1", "--slice", "2", "--input", str(self.inp), env=self.env)
        self.assertEqual(p.returncode, 6)
        s = json.loads((self.r.root / "changes/c1/impl/slice-2-codex.json").read_text(encoding="utf-8"))
        self.assertEqual((s["codex_exit"], s["wrapper_exit"]), (0, 6))
        self.assertEqual(s["forbidden_contexts"][0]["string"], "secret-file.json")

    def test_usage_threshold_blocks(self):
        import datetime
        future = (datetime.datetime.now().astimezone() + datetime.timedelta(hours=1)).isoformat()
        (self.r.root / "changes").mkdir(exist_ok=True)
        (self.r.root / "changes" / ".evident-codex-usage.json").write_text(json.dumps(
            {"max_used_percent": 95, "windows": {"primary": {"used_percent": 95, "resets_at": future}}}),
            encoding="utf-8")
        self.inp.write_text("x", encoding="utf-8")
        p = self.r.run("codex_dev.py", "--change", "c1", "--slice", "3", "--input", str(self.inp), env=self.env)
        self.assertEqual(p.returncode, 4)
        self.assertFalse((self.r.root / "changes/c1/impl/slice-3-codex.jsonl").exists())


class GuardHookTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(BASE_CFG)

    def tearDown(self):
        self.r.close()

    def hook(self, payload):
        payload.setdefault("cwd", str(self.r.root))
        return sh(self.r.root, PY, str(SCRIPTS / "hooks" / "guard_implementer.py"), check=False,
                  stdin=json.dumps(payload))

    def test_blocks_git_writes(self):
        for cmd in ["git commit -m x", "git add . && git commit -am y", "git -C sub push", "git reset --hard",
                    "git checkout main", "git switch -c z", "git stash", "git branch -D a", "git  commit -m x",
                    "git.exe commit", '"git" commit', "& 'git' commit", 'git -c "a=b c" commit',
                    "git --no-pager commit", "git pull", "git branch -f main HEAD~1", "git fetch . HEAD:main",
                    "cd x; git commit", "echo ok | git apply", '"C:/Program Files/Git/bin/git.exe" commit',
                    "/usr/bin/git commit", "& 'C:\\Program Files\\Git\\cmd\\git.exe' push"]:
            p = self.hook({"tool_name": "Bash", "tool_input": {"command": cmd}})
            self.assertEqual(p.returncode, 2, cmd)
        p = self.hook({"tool_name": "PowerShell", "tool_input": {"command": "git commit -m x"}})
        self.assertEqual(p.returncode, 2)

    def test_allows_reads(self):
        for cmd in ["git status", "git diff HEAD", "git log --oneline", "./gradlew test", "echo commit",
                    'rg "git reset" docs', 'echo "run git checkout later"', "git stash list", "git worktree list",
                    "git branch", "git branch --show-current", "git add src/a.java", "git show HEAD:README.md"]:
            p = self.hook({"tool_name": "Bash", "tool_input": {"command": cmd}})
            self.assertEqual(p.returncode, 0, cmd)

    def test_blocks_protected_edit(self):
        p = self.hook({"tool_name": "Edit", "tool_input": {"file_path": str(self.r.root / "tests" / "t1.txt")}})
        self.assertEqual(p.returncode, 2)
        p = self.hook({"tool_name": "Write", "tool_input": {"file_path": str(self.r.root / ".claude" / "evident.json")}})
        self.assertEqual(p.returncode, 2)
        p = self.hook({"tool_name": "Write", "tool_input": {"file_path": str(self.r.root / "src" / "x.txt")}})
        self.assertEqual(p.returncode, 0)


    def test_blocks_git_writes_through_wrappers(self):
        for cmd in ['bash -c "git commit -m x"', "sh -c 'git reset --hard'", 'bash -lc "cd x && git stash"',
                    '/usr/bin/bash -c "git commit -m x"', "cmd /c git push", "cmd.exe /d /c git push origin main",
                    'powershell -Command "git push"', 'pwsh -NoProfile -c "& git commit -m x"',
                    "powershell -EncodedCommand ZwBpAHQAIABwAHUAcwBoAA==", 'eval "git commit -m x"',
                    "Start-Process git -ArgumentList commit",
                    'Start-Process -FilePath "git.exe" -ArgumentList "push","origin"',
                    "git --git-dir .git commit -m x", "git --work-tree=. --git-dir=.git commit",
                    'git --git-dir ".git" --work-tree . push', "GIT_DIR=.git git commit -m x", "env git push",
                    "env GIT_DIR=.git git commit", "xargs git checkout", "xargs -n 1 git checkout",
                    "find . -name a.txt -exec git checkout {} +", "if true; then git commit -m x; fi",
                    "{ git commit -m x; }", "& { git push }", "nohup git push", "git bisect start"]:
            p = self.hook({"tool_name": "Bash", "tool_input": {"command": cmd}})
            self.assertEqual(p.returncode, 2, cmd)

    def test_allows_reads_through_wrappers(self):
        for cmd in ['bash -c "git status"', 'bash -c "echo git commit"', "cmd /c git log --oneline",
                    "git --git-dir .git status", "GIT_PAGER=cat git log -1", "env git diff", "time git status",
                    'powershell -Command "git status"', "pwsh -ExecutionPolicy Bypass -File build.ps1",
                    "Start-Process notepad .gitignore", "./gradlew.sh -c test", 'rg "bash -c" docs',
                    "python -m pytest -c pytest.ini", "find . -name '*.java' -exec grep -l commit {} +"]:
            p = self.hook({"tool_name": "Bash", "tool_input": {"command": cmd}})
            self.assertEqual(p.returncode, 0, cmd + "\n" + p.stderr)

    def test_broken_config_still_protects_config_file(self):
        (self.r.root / ".claude" / "evident.json").write_text("{broken", encoding="utf-8")
        p = self.hook({"tool_name": "Write", "tool_input": {"file_path": str(self.r.root / ".claude" / "evident.json")}})
        self.assertEqual(p.returncode, 2)
        p = self.hook({"tool_name": "Write", "tool_input": {"file_path": str(self.r.root / "src" / "x.txt")}})
        self.assertEqual(p.returncode, 0)


class MainGuardTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(dict(BASE_CFG, git_block=["push", "reset --hard"]))

    def tearDown(self):
        self.r.close()

    def hook(self, cmd, tool="Bash"):
        payload = {"tool_name": tool, "tool_input": {"command": cmd}, "cwd": str(self.r.root)}
        return sh(self.r.root, PY, str(SCRIPTS / "hooks" / "guard_main.py"), check=False, stdin=json.dumps(payload))

    def test_blocks_configured_git_commands_in_any_form(self):
        for cmd in ["git push", "git -C . push origin main", 'bash -c "git push"', "cmd /c git push",
                    "git --git-dir .git push", "git reset --hard HEAD~1", "git add . && git push"]:
            p = self.hook(cmd)
            self.assertEqual(p.returncode, 2, cmd)
            self.assertIn("to the human", p.stderr)
        self.assertEqual(self.hook("git push", tool="PowerShell").returncode, 2)

    def test_allows_everything_else(self):
        for cmd in ["git commit -m x", "git reset --soft HEAD~1", "git status", "git merge --no-ff feat/x",
                    'echo "git push"', "./gradlew test"]:
            self.assertEqual(self.hook(cmd).returncode, 0, cmd)

    def test_no_rules_blocks_nothing(self):
        self.r.write_cfg(BASE_CFG)
        self.assertEqual(self.hook("git push").returncode, 0)


class KoreanPathTests(unittest.TestCase):
    """Scripts work when the repository path contains non-ASCII characters (regression: cp949 decode error on Korean Windows)."""

    def setUp(self):
        self.r = Repo(BASE_CFG, subdir="한글 폴더/작업 공간")

    def tearDown(self):
        self.r.close()

    def test_check_and_impl_check_run(self):
        p = self.r.run("check.py")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertEqual(self.r.run("check.py", "--verify").returncode, 0)
        p = self.r.run("impl_check.py", "start", "--change", "c1", "--slice", "1", "--implementer", "claude",
                       "--model", "opus")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        (self.r.root / "src" / "app.txt").write_text("v2\n", encoding="utf-8")
        p = self.r.run("impl_check.py", "end", "--change", "c1", "--slice", "1")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)

    def test_hook_blocks_protected_path(self):
        payload = {"tool_name": "Edit", "tool_input": {"file_path": str(self.r.root / "tests" / "t1.txt")},
                   "cwd": str(self.r.root)}
        p = sh(self.r.root, PY, str(SCRIPTS / "hooks" / "guard_implementer.py"), check=False, stdin=json.dumps(payload))
        self.assertEqual(p.returncode, 2, p.stderr)


class CommonTests(unittest.TestCase):
    def test_glob(self):
        sys.path.insert(0, str(SCRIPTS))
        import wfcommon as wc
        pats = ["src/test/**", "**/*.test.*", "frontend/vite.config.*", "build.gradle"]
        self.assertTrue(wc.match_any("src/test/java/a/B.java", pats))
        self.assertTrue(wc.match_any("frontend/src/x/App.test.tsx", pats))
        self.assertTrue(wc.match_any("App.test.ts", pats))
        self.assertTrue(wc.match_any("frontend/vite.config.ts", pats))
        self.assertTrue(wc.match_any("build.gradle", pats))
        self.assertFalse(wc.match_any("src/main/java/A.java", pats))
        self.assertFalse(wc.match_any("sub/build.gradle", pats))


class InitTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo(BASE_CFG)
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.r.root / "no-claude-state"))

    def tearDown(self):
        self.r.close()

    def init(self, *args):
        return self.r.run("init.py", *args, env=self.env)

    def status(self):
        p = self.init("status")
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_status_reports_what_is_in_place(self):
        s = self.status()
        self.assertEqual(s["config"]["check_steps"], 1)
        self.assertEqual(s["config"]["placeholders_left"], [])
        self.assertEqual(s["gitignore"], {"changes/": True, ".check/": True})
        self.assertEqual(s["claude_md"], "missing")
        self.assertEqual(s["scripts"], {"state": "missing"})
        self.assertIsNone(s["workspace_trust"])

    def test_scripts_are_copied_and_refreshed(self):
        dest = self.r.root / ".claude" / "evident"
        self.assertIn("copied", self.init("apply", "--scripts").stdout)
        for rel in ("check.py", "impl_check.py", "review_pack.py", "codex_dev.py", "init.py", "wfcommon.py",
                    "templates/spec.md", "templates/wiki/ai-index.md"):
            self.assertTrue((dest / rel).is_file(), rel)
        self.assertFalse((dest / "tests").exists())   # tests stay with the plugin
        self.assertFalse((dest / "hooks").exists())   # the plugin registers the hooks itself
        self.assertEqual(self.status()["scripts"], {"state": "current"})
        self.assertIn("kept", self.init("apply", "--scripts").stdout)
        (dest / "check.py").write_text("# old version\n", encoding="utf-8")
        (dest / "templates" / "log.md").unlink()
        self.assertEqual(self.status()["scripts"], {"state": "outdated", "files": ["check.py", "templates/log.md"]})
        out = self.init("apply", "--scripts").stdout
        self.assertIn("check.py", out)
        self.assertNotIn("impl_check.py", out)
        self.assertEqual(self.status()["scripts"], {"state": "current"})

    def test_copied_scripts_run_from_the_project(self):
        self.init("apply", "--scripts")
        self.r.commit("chore: workflow scripts")
        # Run the way a user does, without PYTHONDONTWRITEBYTECODE: the scripts themselves must not leave
        # a __pycache__ in the project, or the working tree is dirty and the check is invalid.
        plain = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
        p = sh(self.r.root, PY, ".claude/evident/check.py", check=False, env=plain)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("result: PASS", p.stdout)
        self.assertEqual(list((self.r.root / ".claude").rglob("__pycache__")), [])
        own = json.loads(sh(self.r.root, PY, ".claude/evident/init.py", "status", env=self.env).stdout)
        self.assertEqual(own["scripts"]["state"], "current")
        self.assertIn("kept", sh(self.r.root, PY, ".claude/evident/init.py", "apply", "--scripts", env=self.env).stdout)

    def test_config_template_is_copied_only_when_missing(self):
        cfg = self.r.root / ".claude" / "evident.json"
        self.assertIn("kept", self.init("apply", "--config").stdout)
        self.assertEqual(json.loads(cfg.read_text(encoding="utf-8"))["check"][0]["name"], "ok step")
        cfg.unlink()
        self.assertFalse(self.status()["config"]["exists"])
        self.assertIn("created", self.init("apply", "--config").stdout)
        s = self.status()["config"]
        self.assertTrue(s["valid"])
        self.assertIn("<Codex model ID>", s["placeholders_left"])

    def test_gitignore_entries_are_added_once(self):
        gi = self.r.root / ".gitignore"
        gi.write_text("node_modules/", encoding="utf-8")  # no trailing newline
        self.assertEqual(self.status()["gitignore"], {"changes/": False, ".check/": False})
        self.assertEqual(self.init("apply", "--gitignore").returncode, 0)
        self.assertEqual(self.init("apply", "--gitignore").returncode, 0)
        self.assertEqual(gi.read_text(encoding="utf-8").splitlines(), ["node_modules/", "changes/", ".check/"])

    def test_claude_md_section_is_inserted_and_refreshed_in_place(self):
        md = self.r.root / "CLAUDE.md"
        md.write_text("# Project\n\nrule A\n", encoding="utf-8")
        self.assertEqual(self.status()["claude_md"], "absent")
        self.assertEqual(self.init("apply", "--claude-md").returncode, 0)
        self.assertEqual(self.status()["claude_md"], "current")
        text = md.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Project\n\nrule A\n"))
        self.assertIn("## Evident", text)
        md.write_text(text.replace("## Evident", "## Evident (edited)") + "\nrule B\n", encoding="utf-8")
        self.assertEqual(self.status()["claude_md"], "outdated")
        self.assertIn("refreshed", self.init("apply", "--claude-md").stdout)
        self.assertIn("kept", self.init("apply", "--claude-md").stdout)
        text = md.read_text(encoding="utf-8")
        self.assertEqual(text.count("evident:start"), 1)
        self.assertNotIn("(edited)", text)
        self.assertIn("rule A", text)
        self.assertTrue(text.rstrip().endswith("rule B"))

    def test_claude_md_is_created_when_missing(self):
        self.assertIn("created", self.init("apply", "--claude-md").stdout)
        self.assertEqual(self.status()["claude_md"], "current")

    def test_trust_record_is_read_when_present(self):
        state = self.r.root / "no-claude-state"
        state.mkdir()
        (state / ".claude.json").write_text(json.dumps(
            {"projects": {self.r.root.resolve().as_posix(): {"hasTrustDialogAccepted": False}}}), encoding="utf-8")
        self.assertIs(self.status()["workspace_trust"], False)

    def test_apply_needs_a_selection(self):
        self.assertEqual(self.init("apply").returncode, 2)


class PluginGuardTests(unittest.TestCase):
    """The single hook the plugin registers: implementer rules by agent_type, git_block rules for everyone."""

    def setUp(self):
        self.r = Repo(dict(BASE_CFG, git_block=["push"]))

    def tearDown(self):
        self.r.close()

    def hook(self, tool, tool_input, agent_type=None, cwd=None):
        payload = {"tool_name": tool, "tool_input": tool_input, "cwd": str(cwd or self.r.root)}
        if agent_type:
            payload.update(agent_type=agent_type, agent_id="a1")
        return sh(self.r.root, PY, str(SCRIPTS / "hooks" / "plugin_guard.py"), check=False, stdin=json.dumps(payload))

    def test_implementer_subagent_cannot_commit_or_edit_protected_paths(self):
        p = self.hook("Bash", {"command": "git -C . commit -m x"}, "evident:implementer")
        self.assertEqual(p.returncode, 2)
        self.assertIn("implementer cannot run git", p.stderr)
        p = self.hook("Edit", {"file_path": str(self.r.root / "tests" / "t1.txt")}, "evident:implementer")
        self.assertEqual(p.returncode, 2)
        self.assertIn("protected path", p.stderr)
        self.assertEqual(self.hook("Edit", {"file_path": str(self.r.root / "src" / "app.txt")}, "evident:implementer").returncode, 0)
        self.assertEqual(self.hook("Bash", {"command": "git status"}, "evident:implementer").returncode, 0)

    def test_main_session_and_other_agents_are_not_under_implementer_rules(self):
        for agent in (None, "Explore", "implementer", "other:implementer", "evident:reviewer"):
            self.assertEqual(self.hook("Bash", {"command": "git commit -m x"}, agent).returncode, 0, agent)
            self.assertEqual(self.hook("Edit", {"file_path": str(self.r.root / "tests" / "t1.txt")}, agent).returncode, 0, agent)

    def test_git_block_applies_to_everyone(self):
        for agent in (None, "Explore", "evident:implementer"):
            p = self.hook("PowerShell", {"command": 'bash -c "git push origin main"'}, agent)
            self.assertEqual(p.returncode, 2, agent)

    def test_folder_without_the_workflow_is_left_alone(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.hook("Bash", {"command": "git push"}, cwd=d).returncode, 0)
            sh(d, "git", "init", "-q")
            self.assertEqual(self.hook("Bash", {"command": "git push"}, cwd=d).returncode, 0)
        self.assertEqual(sh(self.r.root, PY, str(SCRIPTS / "hooks" / "plugin_guard.py"), check=False, stdin="not json").returncode, 0)


class PluginLayoutTests(unittest.TestCase):
    """The plugin files Claude Code reads: manifest, marketplace entry, hook registration, skills, agents."""
    ROOT = SCRIPTS.parent

    def test_manifest_and_marketplace(self):
        manifest = json.loads((self.ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((self.ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "evident")
        self.assertTrue(market["name"] and market["owner"]["name"])
        entry = market["plugins"][0]
        self.assertEqual((entry["name"], entry["source"]), ("evident", "./"))
        self.assertEqual(entry["version"], manifest["version"])

    def test_hook_points_at_an_existing_script(self):
        hooks = json.loads((self.ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        self.assertEqual(len(hooks), 1)
        cmd = hooks[0]["hooks"][0]["command"]
        rel = cmd.split("${CLAUDE_PLUGIN_ROOT}/")[1].rstrip('"')
        self.assertTrue((self.ROOT / rel).is_file(), rel)
        for tool in ("Bash", "PowerShell", "Edit", "Write", "NotebookEdit"):
            self.assertIn(tool, hooks[0]["matcher"].split("|"))

    def test_skills_and_agents(self):
        for name in ("init", "change", "build", "finish", "service"):
            text = (self.ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn(f"\nname: {name}\n", text)
            self.assertIn("\ndisable-model-invocation: true\n", text)
            self.assertNotIn("/wf-", text)
        for name in ("implementer", "reviewer"):
            head = (self.ROOT / "agents" / f"{name}.md").read_text(encoding="utf-8").split("---")[1]
            self.assertIn(f"name: {name}\n", head)
            self.assertNotIn("hooks:", head)   # plugin agents cannot carry hooks; hooks/hooks.json does it


if __name__ == "__main__":
    unittest.main()
