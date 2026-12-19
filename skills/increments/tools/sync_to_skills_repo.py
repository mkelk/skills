#!/usr/bin/env python3
"""Sync the increments runbook and checks into a clone of the skills repository.

  python3 sync_to_skills_repo.py --repo ~/git/skills [--check]
  python3 sync_to_skills_repo.py --check --github [URL]

Copies, into <repo>/skills/increments/:
  runbooks/increments/  ->  runbook/
  tools/increments/     ->  tools/   (README.md, GUIDE.md and explainer.html go to the top)
  increments-setup/     ->  panel/   (the setup view, a personal panel)
Stale files in those targets are removed. Never commits or pushes.

--check changes nothing. It exits 0 when the copy matches, 1 when it differs,
2 when it could not check.
--github checks against a throwaway shallow clone of the repository's default
branch on GitHub (the skills repository unless URL names another), so no local
clone is needed. It only checks; it never copies.
"""
import argparse
import filecmp
import os
import shutil
import subprocess
import sys
import tempfile

WORKSPACE = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
DEFAULT_URL = "https://github.com/mkelk/skills.git"
SKIP = {"__pycache__", ".pytest_cache"}
TOP = ("README.md", "GUIDE.md", "explainer.html")  # files of tools/increments/ that go to the top of the copy


def fail(msg):
    print(msg, file=sys.stderr)
    sys.exit(2)


def files(root):
    out = []
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for n in names:
            if not n.endswith(".pyc"):
                out.append(os.path.relpath(os.path.join(d, n), root))
    return sorted(out)


def compare(repo):
    """(wanted target -> source, targets that differ, stale targets) for a skills clone."""
    dest = os.path.join(repo, "skills", "increments")
    tools_src = os.path.join(WORKSPACE, "tools", "increments")
    pairs = [
        (os.path.join(WORKSPACE, "runbooks", "increments"), os.path.join(dest, "runbook")),
        (tools_src, os.path.join(dest, "tools")),
        (os.path.join(WORKSPACE, "increments-setup"), os.path.join(dest, "panel")),
    ]
    wanted = {}  # target path -> source path
    for src, dst in pairs:
        for rel in files(src):
            if src == tools_src and rel in TOP:
                continue  # these go to the top of the folder, below
            wanted[os.path.join(dst, rel)] = os.path.join(src, rel)
    for name in TOP:
        if os.path.isfile(os.path.join(tools_src, name)):
            wanted[os.path.join(dest, name)] = os.path.join(tools_src, name)
    existing = set()
    for _, dst in pairs:
        if os.path.isdir(dst):
            existing |= {os.path.join(dst, r) for r in files(dst)}
    existing |= {os.path.join(dest, n) for n in TOP if os.path.isfile(os.path.join(dest, n))}
    diffs = sorted(t for t, s in wanted.items() if not os.path.isfile(t) or not filecmp.cmp(s, t, shallow=False))
    stale = sorted(existing - set(wanted))
    return wanted, diffs, stale


def check(repo, where):
    _, diffs, stale = compare(repo)
    for t in diffs:
        print("differs:", os.path.relpath(t, repo))
    for t in stale:
        print("stale:", os.path.relpath(t, repo))
    if diffs or stale:
        print("%s is behind the workspace: %d file(s) differ, %d stale." % (where, len(diffs), len(stale)))
        return 1
    print("%s matches the workspace." % where)
    return 0


def check_github(url):
    tmp = tempfile.mkdtemp(prefix="increments-sync-")
    try:
        clone = os.path.join(tmp, "skills")
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        try:
            p = subprocess.run(["git", "clone", "--quiet", "--depth", "1", url, clone],
                               env=env, capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            fail("could not check: cloning %s took too long" % url)
        if p.returncode != 0:
            fail("could not check: cloning %s failed: %s" % (url, p.stderr.strip()))
        if not os.path.isdir(os.path.join(clone, "skills")):
            fail("could not check: %s has no skills/ folder" % url)
        branch = subprocess.run(["git", "-C", clone, "rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True).stdout.strip() or "its default branch"
        return check(clone, "The copy on %s (%s)" % (url, branch))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="Sync the increments runbook and checks into the skills repository.")
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--repo", help="a local clone of the skills repository")
    where.add_argument("--github", nargs="?", const=DEFAULT_URL, metavar="URL",
                       help="check against the default branch on GitHub (default %s)" % DEFAULT_URL)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 when the copy differs")
    a = ap.parse_args()
    if a.github is not None:
        if not a.check:
            fail("--github only checks; copy into a clone with --repo")
        sys.exit(check_github(a.github))
    repo = os.path.realpath(os.path.expanduser(a.repo))
    if not os.path.exists(os.path.join(repo, ".git")) or not os.path.isdir(os.path.join(repo, "skills")):
        fail("not a skills repository clone: %s" % repo)
    if a.check:
        sys.exit(check(repo, "The copy in %s" % repo))
    wanted, diffs, stale = compare(repo)
    for t in diffs:
        os.makedirs(os.path.dirname(t), exist_ok=True)
        shutil.copy2(wanted[t], t)
    for t in stale:
        os.remove(t)
    print("synced %d file(s), removed %d stale; review with: git -C %s status" % (len(diffs), len(stale), repo))


if __name__ == "__main__":
    main()
