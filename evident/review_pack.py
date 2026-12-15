"""Evident review pack. The reviewer cannot run git, so the script produces the diff.

  python .claude/evident/review_pack.py --change <id>

Writes the following fresh under changes/<id>/review/ (older material is removed):
  spec.md            copy of spec.md
  decisions.md       only the '## Decisions' section of log.md
  diff.patch         full diff from the merge base with the base branch to HEAD (for humans)
  diff-index.md      list of diff parts. The reviewer reads every part in this list
  diff/NNN.patch     per-file diff parts, split to a size that is read in one go (about 30KB)
  protected.md       commits that changed protected paths, with their commit prefixes
  commits.md         files changed per commit
  impl/              implementation check summaries (slice-*-summary.json) and Codex call summaries (slice-*-codex.json)
  check.txt          latest check output
  meta.json          pack HEAD, base, creation time
"""
import argparse
import datetime
import re
import shutil
import sys
from pathlib import Path

# No __pycache__ next to the scripts: an untracked file in the project would make the working tree dirty.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wfcommon as wc  # noqa: E402


def decisions_section(log_text):
    m = re.search(r"^## Decisions\s*$(.*?)(?=^## |\Z)", log_text, re.M | re.S)
    return ("## Decisions\n" + m.group(1).strip() + "\n") if m else "(log.md has no '## Decisions' section)\n"


PART_BYTES = 30000  # size of one part. Sized so the read tool takes it in one call (so a big diff is not passed after reading only its head)


def _size(text):
    return len(text.encode("utf-8"))


def split_diff(diff):
    """Split the diff per file; big files at hunk boundaries (and by lines if still too big). Returns [(path, text)]."""
    parts = []
    for block in re.split(r"(?m)^(?=diff --git )", diff):
        if not block.strip():
            continue
        m = re.match(r'diff --git "?a/(.*?)"? "?b/(.*?)"?\n', block)
        path = m.group(2) if m else "(unknown path)"
        if _size(block) <= PART_BYTES:
            parts.append((path, block))
            continue
        segs = re.split(r"(?m)^(?=@@ )", block)
        header, chunks, cur = segs[0], [], segs[0]
        for hunk in segs[1:]:
            if cur != header and _size(cur + hunk) > PART_BYTES:
                chunks.append(cur)
                cur = header
            cur += hunk
        chunks.append(cur)
        for chunk in chunks:
            if _size(chunk) <= PART_BYTES:
                parts.append((path, chunk))
                continue
            cur = ""
            for line in chunk.splitlines(keepends=True):  # a single big hunk (a new file, etc.)
                if cur and _size(cur + line) > PART_BYTES:
                    parts.append((path, cur))
                    cur = f"(continued) {path}\n"
                cur += line
            parts.append((path, cur))
    return parts


def write_diff_parts(rdir, diff):
    parts = split_diff(diff)
    (rdir / "diff").mkdir()
    rows = []
    for i, (path, text) in enumerate(parts, 1):
        name = f"diff/{i:03d}.patch"
        (rdir / name).write_text(text, encoding="utf-8", newline="\n")
        rows.append(f"| {name} | {path} | {text.count(chr(10))} |")
    index = ["# Diff parts", "",
             f"{len(parts)} part(s). Judge only after reading every part. List any part you could not read under 'Not reviewed' in the report.", "",
             "| Part | File | Lines |", "|---|---|---|", *rows]
    if not rows:
        index.append("| — | no changes | 0 |")
    (rdir / "diff-index.md").write_text("\n".join(index) + "\n", encoding="utf-8", newline="\n")
    return len(parts)


def main():
    ap = argparse.ArgumentParser(description="Evident review pack")
    ap.add_argument("--change", required=True)
    ap.add_argument("--base", help="base branch (default: base_branch in evident.json)")
    a = ap.parse_args()
    root = wc.repo_root()
    cfg = wc.load_config(root)
    cdir = wc.changes_dir(root, a.change)
    if not (cdir / "spec.md").is_file():
        raise wc.WfError(f"{cdir / 'spec.md'} not found", 2)
    if not wc.is_clean(root):
        raise wc.WfError("the working tree is not clean. The review pack is built only from a committed state", 2)
    base = a.base or cfg["base_branch"]
    head = wc.head(root)
    merge_base = wc.run_git(root, "merge-base", base, head).strip()
    rdir = cdir / "review"
    if rdir.exists():
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True)

    shutil.copyfile(cdir / "spec.md", rdir / "spec.md")
    log = (cdir / "log.md").read_text(encoding="utf-8") if (cdir / "log.md").is_file() else ""
    (rdir / "decisions.md").write_text(decisions_section(log), encoding="utf-8")
    diff = wc.run_git(root, "-c", "core.quotepath=false", "diff", "--find-renames", f"{merge_base}..{head}")
    (rdir / "diff.patch").write_text(diff, encoding="utf-8", newline="\n")
    diff_parts = write_diff_parts(rdir, diff)

    pats = wc.protected_patterns(cfg)
    rows, commit_rows = [], []
    for line in wc.run_git(root, "log", "--reverse", "--first-parent", "--format=%H%x09%s",
                           f"{merge_base}..{head}").splitlines():
        sha, subject = line.split("\t", 1)
        # Renames off (so original paths appear), -z keeps non-ASCII paths intact, merge commits against the first parent
        out = wc.run_git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "--no-renames", "-z",
                         "-m", "--first-parent", "--root", sha)
        files = sorted({f for f in out.split("\0") if f})
        commit_rows.append(f"| {sha[:7]} | {subject} | {', '.join(files) or '—'} |")
        hit = [f for f in files if wc.match_any(f, pats)]
        if hit:
            prefix = subject.split(":", 1)[0] if ":" in subject else "(no prefix)"
            rows.append(f"| {sha[:7]} | {prefix} | {subject} | {', '.join(hit)} |")
    prot = ["# Commits that changed protected paths", "",
            "Rule: only the slice's first failing-test commit (`test:`), or a `test:`/`chore:` commit with a reason in decisions.md, is allowed. "
            "A `feat:`/`fix:` commit that changed a protected path is a defect.", "",
            "| Commit | Prefix | Subject | Protected paths |", "|---|---|---|---|", *rows]
    if not rows:
        prot.append("| — | — | none | — |")
    (rdir / "protected.md").write_text("\n".join(prot) + "\n", encoding="utf-8")
    # Files changed per commit: so the reviewer does not have to guess a commit's scope (docs only, tests only, ...).
    (rdir / "commits.md").write_text("\n".join(["# Files changed per commit (oldest first)", "",
                                                "| Commit | Subject | File |", "|---|---|---|", *commit_rows]) + "\n",
                                     encoding="utf-8")

    impl_src = cdir / "impl"
    if impl_src.is_dir():
        (rdir / "impl").mkdir()
        for f in sorted([*impl_src.glob("slice-*-summary.json"), *impl_src.glob("slice-*-codex.json")]):
            shutil.copyfile(f, rdir / "impl" / f.name)
    checks = sorted(cdir.glob("check-*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    if checks:
        shutil.copyfile(checks[0], rdir / "check.txt")
    wc.write_json(rdir / "meta.json", {
        "head": head, "base": base, "merge_base": merge_base,
        "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "latest_check": checks[0].name if checks else None,
        "protected_commits": len(rows),
        "diff_parts": diff_parts,
    })
    print(f"review pack: {rdir} (HEAD {wc.short(head)}, {diff_parts} diff part(s), {len(rows)} protected-path commit(s), "
          f"checks {'present' if checks else 'missing'})")
    return 0


if __name__ == "__main__":
    wc.main_guard(main)
