"""Evident demo: four claims an agent makes, and what the scripts say about each.

  python examples/demo.py

Creates a throwaway git repository in a temporary directory, runs the real Evident scripts in it,
prints their output, and deletes the repository. Nothing is installed and nothing outside the
temporary directory is touched. Needs Python 3.10+ and git.

Exit code: 0 if every script answered as expected, 1 otherwise.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
results = []


def sh(repo, *args, quiet=True):
    """Run a setup command (git, file changes). Stops the demo if it fails."""
    p = subprocess.run(list(args), cwd=repo, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        sys.exit(f"setup command failed: {' '.join(args)}\n{p.stdout}{p.stderr}")
    return p.stdout


def evident(repo, shown, expect, *args):
    """Run one Evident script, print its output, and remember whether the exit code was the expected one."""
    print(f"$ python .claude/evident/{shown}")
    p = subprocess.run([PY, str(repo / ".claude" / "evident" / args[0]), *args[1:]], cwd=repo, env=ENV,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout + p.stderr).replace(str(repo), "<repo>").rstrip()
    print("\n".join("  " + line for line in out.splitlines()))
    ok = p.returncode == expect
    results.append(ok)
    print(f"  [exit {p.returncode}{'' if ok else f', expected {expect}'}]\n")


def write(repo, rel, text):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def commit(repo, message):
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-q", "-m", message)


def force_remove(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def main():
    if shutil.which("git") is None:
        sys.exit("git is not on PATH")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    tmp = Path(tempfile.mkdtemp(prefix="evident-demo-"))
    repo = tmp / "shop"
    repo.mkdir()
    try:
        # A tiny project: one function, one passing test, tests protected from the implementer.
        sh(repo, "git", "init", "-q", "-b", "main")
        for key, value in (("user.email", "demo@example.com"), ("user.name", "demo"), ("core.autocrlf", "false")):
            sh(repo, "git", "config", key, value)
        write(repo, ".gitignore", "changes/\n.check/\n__pycache__/\n")
        write(repo, "shop.py", "def total(prices):\n    return sum(prices)\n")
        write(repo, "tests/__init__.py", "")
        write(repo, "tests/test_total.py",
              "import unittest\nfrom shop import total\n\n\nclass TotalTest(unittest.TestCase):\n"
              "    def test_total(self):\n        self.assertEqual(total([10, 20]), 30)\n")
        write(repo, ".claude/evident.json", json.dumps({
            "base_branch": "main",
            "check": [{"name": "unit tests", "cmd": [PY, "-m", "unittest", "discover", "-s", "tests", "-t", "."]}],
            "protected_paths": ["tests/**"],
        }, indent=2) + "\n")
        sh(repo, PY, str(ROOT / "evident" / "init.py"), "apply", "--scripts")
        commit(repo, "chore: start")
        sh(repo, "git", "checkout", "-q", "-b", "feat/discount")
        unit = f'"{PY}" -m unittest'
        start = ("impl_check.py", "start", "--change", "discount", "--slice", "1", "--implementer", "claude", "--model", "opus")

        print('\n=== 1. "I wrote the failing test first."  Did it fail? ===\n')
        print("The agent names a test that already passes.\n")
        evident(repo, 'impl_check.py start ... --red "python -m unittest tests.test_total"', 5,
                *start, "--red", f"{unit} tests.test_total")

        write(repo, "tests/test_discount.py",
              "import unittest\nfrom shop import discount\n\n\nclass DiscountTest(unittest.TestCase):\n"
              "    def test_discount_ten_percent(self):\n        self.assertEqual(discount(200, 10), 180)\n")
        commit(repo, "test: add failing test for discount")
        print("Now with a test that really fails. The failure is recorded before any code is written.\n")
        evident(repo, 'impl_check.py start ... --red "python -m unittest tests.test_discount" --red-expect test_discount', 0,
                *start, "--red", f"{unit} tests.test_discount", "--red-expect", "test_discount")

        print("=== 2. The implementer edits the test instead of fixing the code ===\n")
        code = (repo / "shop.py").read_text(encoding="utf-8")
        write(repo, "shop.py", code + "\n\ndef discount(price, percent):\n    return price - percent\n")
        test = (repo / "tests/test_discount.py").read_text(encoding="utf-8")
        write(repo, "tests/test_discount.py", test.replace("180", "190"))
        evident(repo, "impl_check.py end --change discount --slice 1", 5,
                "impl_check.py", "end", "--change", "discount", "--slice", "1")

        print("=== 3. Done properly: the test is untouched and the code makes it pass ===\n")
        write(repo, "tests/test_discount.py", test)
        write(repo, "shop.py", code + "\n\ndef discount(price, percent):\n    return price * (100 - percent) // 100\n")
        evident(repo, "impl_check.py end --change discount --slice 1", 0,
                "impl_check.py", "end", "--change", "discount", "--slice", "1")
        commit(repo, "feat: discount")
        evident(repo, "check.py --change discount", 0, "check.py", "--change", "discount")

        print('=== 4. "All checks pass."  For the commit you are about to merge? ===\n')
        print("One more commit lands after the check.\n")
        write(repo, "shop.py", (repo / "shop.py").read_text(encoding="utf-8") + "\n# one more change\n")
        commit(repo, "feat: one more change after the check")
        evident(repo, "check.py --verify --change discount", 1, "check.py", "--verify", "--change", "discount")
        print("Run the check on the commit that will be merged, and the same question gets a yes.\n")
        evident(repo, "check.py --change discount", 0, "check.py", "--change", "discount")
        evident(repo, "check.py --verify --change discount", 0, "check.py", "--verify", "--change", "discount")
    finally:
        shutil.rmtree(tmp, onerror=force_remove)

    if all(results):
        print(f"All {len(results)} scripts answered as expected. The temporary repository was deleted.")
        return 0
    print("Some scripts did not answer as expected. See the [exit ...] lines above.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
