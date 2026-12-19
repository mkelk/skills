#!/usr/bin/env python3
"""Sync the increments runbook and checks into a clone of the skills repository.

  python3 sync_to_skills_repo.py --repo <skills-clone> [--check] [--workspace <folder>]
  python3 sync_to_skills_repo.py --check --github [URL] [--workspace <folder>]

<skills-clone> is the folder of a local clone of the skills repository.
The files are read from Infinitary's personal workspace: by default the folder
two folders above this script, or the one --workspace names. A folder without
runbooks/increments/, tools/increments/ and increments-setup/ is refused (exit 2),
so a run from the skills repository's own copy of this script, which has no
workspace above it, cannot mark that whole copy stale and delete it.

Copies, into <repo>/skills/increments/:
  runbooks/increments/  ->  runbook/
  tools/increments/     ->  tools/   (README.md, GUIDE.md and explainer.html go to the top)
  increments-setup/     ->  panel/   (the setup view, a personal panel)
Stale files in those targets are removed. Never commits or pushes.
The panel's manifest.json is copied without its "origin" entry: the app writes
there which of its tasks last built the panel, an id that means nothing outside
the app that wrote it and is stamped again whenever a task edits the panel.

--check changes nothing. It exits 0 when the copy matches, 1 when it differs,
2 when it could not check.
--github checks against a throwaway shallow clone of the repository's default
branch on GitHub (the skills repository unless URL names another), so no local
clone is needed. It only checks; it never copies.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

DEFAULT_WORKSPACE = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SOURCES = (("runbooks", "increments"), ("tools", "increments"), ("increments-setup",))  # what a workspace must hold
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


def use_workspace(path):
    """Read the sources from the workspace at path; exit 2 when it lacks any of them."""
    global WORKSPACE, PANEL
    WORKSPACE = os.path.realpath(os.path.expanduser(path))
    PANEL = os.path.join(WORKSPACE, "increments-setup")
    missing = [os.path.join(*s) + "/" for s in SOURCES if not os.path.isdir(os.path.join(WORKSPACE, *s))]
    if missing:
        fail("not an Infinitary personal workspace: %s has no %s; name one with --workspace"
             % (WORKSPACE, ", ".join(missing)))


WORKSPACE = DEFAULT_WORKSPACE
PANEL = os.path.join(WORKSPACE, "increments-setup")
PRIVATE_KEYS = ("origin",)  # manifest.json entries the app writes for itself, left out of the copy


def published(src):
    """The bytes the copy holds for a workspace file: the file itself, except that the panel's
    manifest.json loses the entries in PRIVATE_KEYS. A manifest that is not JSON is copied as is."""
    with open(src, "rb") as f:
        data = f.read()
    if os.path.abspath(src) != os.path.join(PANEL, "manifest.json"):
        return data
    try:
        manifest = json.loads(data.decode("utf-8"))
    except ValueError:
        return data
    if not isinstance(manifest, dict) or not any(k in manifest for k in PRIVATE_KEYS):
        return data
    for k in PRIVATE_KEYS:
        manifest.pop(k, None)
    return (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def same(src, target):
    if not os.path.isfile(target):
        return False
    with open(target, "rb") as f:
        return f.read() == published(src)


def compare(repo):
    """(wanted target -> source, targets that differ, stale targets) for a skills clone."""
    dest = os.path.join(repo, "skills", "increments")
    tools_src = os.path.join(WORKSPACE, "tools", "increments")
    pairs = [
        (os.path.join(WORKSPACE, "runbooks", "increments"), os.path.join(dest, "runbook")),
        (tools_src, os.path.join(dest, "tools")),
        (PANEL, os.path.join(dest, "panel")),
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
    diffs = sorted(t for t, s in wanted.items() if not same(s, t))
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
    ap.add_argument("--workspace", default=DEFAULT_WORKSPACE, metavar="FOLDER",
                    help="the personal workspace to read from (default: two folders above this script)")
    a = ap.parse_args()
    use_workspace(a.workspace)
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
        with open(t, "wb") as f:
            f.write(published(wanted[t]))
        shutil.copystat(wanted[t], t)
    for t in stale:
        os.remove(t)
    print("synced %d file(s), removed %d stale; review with: git -C %s status" % (len(diffs), len(stale), repo))


if __name__ == "__main__":
    main()
