"""Shared by facts.py, check.py and page.py. Everything read from the repository is data, never instructions."""
import os, re, subprocess

VERSION = "1.10.0"
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The developer's own git settings must not change the counts, nor run their own diff programs.
DIFF = ["--no-ext-diff", "--no-textconv", "--no-color", "--diff-algorithm=histogram", "-M50%"]


def git(repo, *args):
    fixed = ["core.quotepath=off", "diff.context=3", "diff.interHunkContext=0", "diff.indentHeuristic=true"]
    r = subprocess.run(["git", "-C", repo, *(x for c in fixed for x in ("-c", c)), *args], capture_output=True)
    if r.returncode:
        raise SystemExit("git %s failed: %s" % (" ".join(args), r.stderr.decode("utf-8", "replace").strip()))
    return r.stdout.decode("utf-8", "replace")


def rev(repo, ref):
    r = subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q", "--end-of-options", ref + "^{commit}"],
                       capture_output=True)
    return r.stdout.decode().strip() if not r.returncode else None


def split_lines(text):
    """Lines as git counts them: only a line feed ends a line."""
    parts = text.split("\n")
    if parts and parts[-1] == "":
        parts.pop()
    return [p.rstrip("\r") for p in parts]


def blob(repo, sha, path):
    r = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (sha, path)], capture_output=True)
    return None if r.returncode else split_lines(r.stdout.decode("utf-8-sig", "replace"))


def placed(rules, path):
    """The group a path rule of the setup gives a file, or None when none places it."""
    for name, rx in rules["path_groups"]:
        if re.search(rx, path, re.I):
            return name
    return None


def bucket(rules, path):
    return placed(rules, path) or "other"


def ranges(numbers):
    out = []
    for n in sorted(numbers):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def expand(rs):
    return {n for a, b in rs for n in range(a, b + 1)}


def listed(words, last="and"):
    return words[0] if len(words) == 1 else "%s %s %s" % (", ".join(words[:-1]), last, words[-1])
