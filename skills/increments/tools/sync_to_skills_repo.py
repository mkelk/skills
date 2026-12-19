#!/usr/bin/env python3
"""Sync the increments runbook and checks into a clone of the skills repository.

  python3 sync_to_skills_repo.py --repo ~/git/skills [--check]

Copies, into <repo>/skills/increments/:
  runbooks/increments/  ->  runbook/
  tools/increments/     ->  tools/   (and README.md at the top)
Stale files in those targets are removed. Never commits or pushes; --check
changes nothing and exits 1 when the copy differs.
"""
import argparse
import filecmp
import os
import shutil
import sys

WORKSPACE = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SKIP = {"__pycache__", ".pytest_cache"}


def files(root):
    out = []
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for n in names:
            if not n.endswith(".pyc"):
                out.append(os.path.relpath(os.path.join(d, n), root))
    return sorted(out)


def plan(repo):
    dest = os.path.join(repo, "skills", "increments")
    pairs = [
        (os.path.join(WORKSPACE, "runbooks", "increments"), os.path.join(dest, "runbook")),
        (os.path.join(WORKSPACE, "tools", "increments"), os.path.join(dest, "tools")),
    ]
    return dest, pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    repo = os.path.realpath(os.path.expanduser(a.repo))
    if not os.path.isdir(os.path.join(repo, ".git")) or not os.path.isdir(os.path.join(repo, "skills")):
        sys.exit("not a skills repository clone: %s" % repo)
    dest, pairs = plan(repo)
    wanted = {}  # target path -> source path
    for src, dst in pairs:
        for rel in files(src):
            if rel == "README.md":
                continue  # the README goes to the top of the folder, below
            wanted[os.path.join(dst, rel)] = os.path.join(src, rel)
    wanted[os.path.join(dest, "README.md")] = os.path.join(WORKSPACE, "tools", "increments", "README.md")
    existing = set()
    for _, dst in pairs:
        existing |= {os.path.join(dst, r) for r in files(dst)} if os.path.isdir(dst) else set()
    if os.path.exists(os.path.join(dest, "README.md")):
        existing.add(os.path.join(dest, "README.md"))
    diffs = [t for t, s in wanted.items() if not os.path.exists(t) or not filecmp.cmp(s, t, shallow=False)]
    stale = sorted(existing - set(wanted))
    if a.check:
        for t in diffs:
            print("differs:", os.path.relpath(t, repo))
        for t in stale:
            print("stale:", os.path.relpath(t, repo))
        sys.exit(1 if diffs or stale else 0)
    for t in diffs:
        os.makedirs(os.path.dirname(t), exist_ok=True)
        shutil.copy2(wanted[t], t)
    for t in stale:
        os.remove(t)
    print("synced %d file(s), removed %d stale; review with: git -C %s status" % (len(diffs), len(stale), repo))


if __name__ == "__main__":
    main()
