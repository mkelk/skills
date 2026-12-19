#!/usr/bin/env python3
"""increments docs_owed: a PreToolUse check for prepare_change, open_change, show_merge_card.

Reads Claude Code hook input on stdin. In a repo whose default branch carries
.increments/method.md with a "## Docs" section, it stops (exit 2) a change whose
branch moved paths the method file calls code and committed none it calls docs,
unless a commit on the branch has a line starting `Docs-none:` with a reason on
that same line. Code counts committed or not; docs count only once committed,
because the pull request carries only commits.
In a repo without the file, with no code paths listed, or on any internal error,
it lets the call go.

Method file, "## Docs" section, plain lines:
    code: apps/, packages/
    ignore: **/*.test.ts, **/fixtures/
    docs: docs/current/
    Rule: every notable change updates the living docs
A path entry is a folder prefix or a glob. Self-contained on purpose: only the
file a hook names is kept and sent to other computers. Reads the repo's files
from its default branch, never from the crewmate's copy.
"""
import json
import re
import subprocess
import sys

TOOLS = re.compile(r"^mcp__infinitary__(prepare_change|open_change|show_merge_card)$")


def git(copy, *args):
    r = subprocess.run(["git", "-C", copy] + list(args), capture_output=True, text=True)
    return r.returncode, r.stdout


def toplevel(cwd):
    code, out = git(cwd, "rev-parse", "--show-toplevel")
    return out.strip() if code == 0 and out.strip() else None


def default_ref(copy):
    code, out = git(copy, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    if code == 0 and out.strip():
        return out.strip().replace("refs/remotes/", "", 1)
    for ref in ("origin/main", "origin/master", "main", "master"):
        if git(copy, "rev-parse", "--verify", "-q", ref)[0] == 0:
            return ref
    return None


def show(copy, ref, path):
    code, out = git(copy, "show", "%s:%s" % (ref, path))
    return out if code == 0 else None


def heading_block(text, heading, prefer=2):
    lines, want, level, got = text.splitlines(), heading.strip().lower(), None, []
    levels = [len(m.group(1)) for l in lines for m in [re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", l)]
              if m and m.group(2).strip().lower() == want]
    if not levels:
        return []
    target = prefer if prefer in levels else levels[0]
    for line in lines:
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            if level is None:
                if m.group(2).strip().lower() == want and len(m.group(1)) == target:
                    level = len(m.group(1))
                continue
            if len(m.group(1)) <= level:
                break
        if level is not None:
            got.append(line)
    return got


def docs_section(copy, ref, text):
    lines = heading_block(text, "docs")
    body = [l for l in lines if l.strip()]
    if len(body) == 1:
        m = re.match(r"^\s*(?:[-*]\s+)?see\s+`?([^`\s]+)`?\s*(?:→|->)\s*(.+?)\s*$", body[0], re.I)
        if m:
            other = show(copy, ref, m.group(1))
            return heading_block(other, m.group(2).strip("`# ")) if other is not None else []
    return lines


def split_commas(text):
    """split on commas outside braces"""
    out, depth, cur = [], 0, ""
    for c in text:
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        if c == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += c
    return out + [cur]


def entries(lines, key):
    out = []
    for line in lines:
        m = re.match(r"^\s*(?:[-*]\s+)?%s:\s*(.*)$" % key, line, re.I)
        if m:
            out += [p.strip().strip("`") for p in split_commas(m.group(1)) if p.strip()]
    return out


def glob_re(p):
    if p.endswith("/"):
        p += "**"
    out, i = "", 0
    while i < len(p):
        if p.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif p.startswith("**", i):
            out += ".*"
            i += 2
        elif p[i] == "*":
            out += "[^/]*"
            i += 1
        elif p[i] == "?":
            out += "[^/]"
            i += 1
        elif p[i] == "{":
            j = p.index("}", i) if "}" in p[i:] else -1
            if j < 0:
                out += re.escape(p[i])
                i += 1
            else:
                out += "(?:" + "|".join(re.escape(x) for x in p[i + 1:j].split(",")) + ")"
                i = j + 1
        else:
            out += re.escape(p[i])
            i += 1
    return re.compile("^" + out + "$")


def match(path, pats):
    for p in pats:
        if any(c in p for c in "*?{"):
            if glob_re(p).match(path):
                return True
        elif path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/"):
            return True
    return False


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:
        return
    if not TOOLS.match(event.get("tool_name", "")):
        return
    copy = toplevel(event.get("cwd") or ".")
    if not copy:
        return
    ref = default_ref(copy)
    if not ref:
        return
    text = show(copy, ref, ".increments/method.md")
    if text is None:
        return
    lines = docs_section(copy, ref, text)
    code, ignore, docs = entries(lines, "code"), entries(lines, "ignore"), entries(lines, "docs")
    if not code:
        return
    rule = ""
    for l in lines:
        m = re.match(r"^\s*(?:[-*]\s+)?rule:\s*(.*)$", l, re.I)
        if m:
            rule = m.group(1).strip()

    rc, out = git(copy, "diff", "--name-only", "%s...HEAD" % ref)
    if rc != 0:
        rc, out = git(copy, "diff", "--name-only", ref, "HEAD")
    committed = {l for l in out.splitlines() if l}
    pending = set()  # edits not committed yet: code still counts, docs do not
    _, st = git(copy, "status", "--porcelain", "-uall")
    for l in st.splitlines():
        p = l[3:].split(" -> ")[-1].strip().strip('"')
        if p:
            pending.add(p)
    changed = committed | pending
    if not changed:
        return

    code_moved = sorted(p for p in changed if match(p, code) and not match(p, ignore))
    # the plan a run commits is not documentation of the change
    plans = []
    for l in heading_block(text, "plans"):
        m = re.match(r"^\s*(?:[-*]\s+)?where:\s*`?([^`\s<]+)", l, re.I)
        if m:
            plans.append(m.group(1))
    docs_moved = [p for p in committed if match(p, docs) and not match(p, plans)]
    if not code_moved or docs_moved:
        return
    _, log = git(copy, "log", "%s..HEAD" % ref, "--format=%B")
    # [ \t]*, not \s*: a bare "Docs-none:" line must not borrow the next line as its reason
    if re.search(r"^Docs-none:[ \t]*\S", log, re.M):
        return
    shown = ", ".join(code_moved[:5]) + (" and %d more" % (len(code_moved) - 5) if len(code_moved) > 5 else "")
    unsent = sorted(p for p in pending - committed if match(p, docs) and not match(p, plans))
    sys.stderr.write(
        "Stopped by the increments docs check: this branch changed code (%s) but committed no docs (%s).\n"
        "%s%sUpdate the docs the method file's docs map names and commit them, or add a commit line "
        "starting 'Docs-none: <reason>', the reason on the same line, if no doc is owed, then try again.\n"
        % (shown, ", ".join(docs) or "none listed",
           ("Docs edited but not committed, so the pull request would not carry them: %s.\n" % ", ".join(unsent[:5]))
           if unsent else "",
           ("Repo rule: %s\n" % rule) if rule else ""))
    sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        sys.stderr.write("increments docs check could not run (%s); the call goes on.\n" % e)
        sys.exit(1)
