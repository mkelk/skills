#!/usr/bin/env python3
"""A first look at a repository for the setup talk: what git alone can show before anyone is asked anything.

usage: scan.py [repo]
"""
import collections, re, sys
from common import git, rev
from setupfile import FIX_WORDS

CODE = r"\.(tsx?|jsx?|mjs|cjs|py|go|rs|java|kt|cs|rb|php|swift|c|h|cpp|sh|sql|vue|svelte|cshtml|razor)$"
TESTS = r"(\.(test|spec)\.[jt]sx?$|(^|/)(tests?|__tests__|e2e)/|(^|/)test_[^/]*\.py$|_test\.(go|py)$|Tests?\.(cs|java|kt)$)"
GENERATED = r"(\.lock$|-lock\.(ya?ml|json)$|/generated/|\.snap$|\.min\.(js|css)$|\.Designer\.cs$)"
# Words in a path that often mark code where a mistake costs more. A proposal to ask about, never a finding.
HINTS = {"money": r"(billing|payment|invoice|price|pricing|subscription|checkout|budget|cost)",
         "sign-in and access": r"(auth|login|session|permission|invite|consent|admin|token)",
         "messages to people": r"(mail|smtp|sms|notification|unsubscribe|webhook)",
         "people's data": r"(delet|export|gdpr|privacy|retention|personal)",
         "release": r"(deploy|Dockerfile|compose|^\.github/|^\.gitlab)"}


def counted(values, limit=8):
    return ", ".join("%s (%d)" % (k, n) for k, n in collections.Counter(values).most_common(limit)) or "none"


def folder(path):
    parts = path.split("/")[:-1]
    return "/".join(parts[:3]) or "."


def look(repo):
    main = next((r for r in ("origin/HEAD", "origin/main", "origin/master", "main", "master", "HEAD") if rev(repo, r)), None)
    if not main:
        raise SystemExit("This repository has no commit yet.")
    files = [f for f in git(repo, "ls-tree", "-r", "--name-only", "-z", main).split("\0") if f]
    out = ["%d files on %s. Kinds: %s" % (len(files), main, counted(
        [f.rsplit(".", 1)[-1] if "." in f.rsplit("/", 1)[-1] else "(no ending)" for f in files]))]

    try:
        # A web address may carry a sign-in; it must not be shown or saved.
        url = re.sub(r"//[^@/]*@", "//", git(repo, "remote", "get-url", "origin").strip())
    except SystemExit:
        url = "none"
    out.append("Host address: %s" % url)

    rows = [r.split("\t") for r in git(repo, "log", "--first-parent", "-n", "400", "--format=%P%x09%s", main).split("\n") if r]
    numbered = sum(1 for p, s in rows if len(p.split()) <= 1 and re.search(r"\(#\d+\)$", s))
    merges = [s for p, s in rows if len(p.split()) > 1]
    out.append("Last %d changes on the main line: %d single commits ending (#number), which can be a pull request's or an "
               "issue's, %d merge commits, %d of them naming a number."
               % (len(rows), numbered, len(merges), sum(bool(re.search(r"[#!]\d+", s)) for s in merges)))

    tests = [f for f in files if re.search(TESTS, f)]
    out.append("Test files: %d, mostly in %s" % (len(tests), counted([folder(f) for f in tests], 4)))
    generated = [f for f in files if re.search(GENERATED, f)]
    out.append("Files that look generated: %d, such as %s" % (len(generated), ", ".join(generated[:5]) or "none"))
    code = [f for f in files if re.search(CODE, f) and not re.search(TESTS, f) and not re.search(GENERATED, f)]
    out.append("Code by folder: %s" % counted([folder(f) for f in code], 12))
    out.append("Database changes in: %s" % counted([folder(f) for f in files if re.search(r"(^|/)migrations?/", f, re.I)], 3))
    units = [f for f in files if re.search(r"(^|/)(Dockerfile[^/]*|[^/]+\.csproj|package\.json|go\.mod|Cargo\.toml|pyproject\.toml)$", f)]
    out.append("Build units: %s" % (", ".join(units[:14]) or "none"))

    fixed, n = collections.Counter(), 0
    for block in git(repo, "log", "--since=90 days ago", "--no-merges", "--name-only", "--format=%x01%s", main).split("\x01")[1:]:
        subject, *names = [l for l in block.split("\n") if l]
        if re.search(FIX_WORDS, subject, re.I) and len(names) <= 25:
            n += 1
            fixed.update({folder(x) for x in names if re.search(CODE, x) and not re.search(TESTS, x)})
    out.append("Fixes in the last 90 days: %d. Folders fixed most: %s"
               % (n, ", ".join("%s (%d)" % x for x in fixed.most_common(8)) or "none"))

    out.append("Paths with words that may mark costly code (proposals to ask about, not findings):")
    for name, pattern in HINTS.items():
        hits = [f for f in code if re.search(pattern, f, re.I)]
        out.append("  %s: %d files%s" % (name, len(hits), ", such as " + ", ".join(hits[:5]) if hits else ""))
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) > 2:
        raise SystemExit(__doc__)
    print(look(sys.argv[1] if len(sys.argv) == 2 else "."))
