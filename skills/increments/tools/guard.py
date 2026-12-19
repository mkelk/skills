#!/usr/bin/env python3
"""increments guard: a PreToolUse check for Bash, run by Infinitary's Hooks.

Reads Claude Code hook input on stdin. In a repo whose default branch carries
.increments/shared.md it:
  - stops commands the repo lists under "## Never from a crewmate" (exit 2),
  - hands out a port block (one sheet per computer) for commands listed under
    "## Needs a block", writes the block's values into the copy's settings file,
    and stops that first call with the block named (exit 2); the next call goes,
  - holds named single things listed under "## Other holds" for a time limit.
In a repo without the file, or on any internal error, it lets the call go.

Also: `guard.py release <copy-folder>` frees every hold of a copy (run by a
crewmate's registered stop when its task ends).

Self-contained on purpose: only the file a hook names is kept and sent to other
computers. Reads the repo's files from its default branch with git, never from
the crewmate's copy, so a crewmate cannot loosen them.
"""
import datetime
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import time

STATE = os.environ.get("INCREMENTS_STATE") or os.path.expanduser("~/.local/state/increments")
DEFAULTS = {"start": 4300, "blocks": 10, "size": 10, "ttl_hours": 12}


# ---------- git and markdown helpers ----------

def git(copy, *args):
    r = subprocess.run(["git", "-C", copy] + list(args), capture_output=True, text=True)
    return r.returncode, r.stdout


def toplevel(cwd):
    code, out = git(cwd, "rev-parse", "--show-toplevel")
    return os.path.realpath(out.strip()) if code == 0 and out.strip() else None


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


def sections(text):
    """heading text (lowercase) -> list of lines, for '## ' headings."""
    out, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
        if m:
            cur = m.group(1).strip().lower()
            out.setdefault(cur, [])
        elif cur is not None:
            out[cur].append(line)
    return out


def heading_block(text, heading):
    """lines under a heading of any level, until the next heading of the same or higher level."""
    lines, want, level, got = text.splitlines(), heading.strip().lower(), None, []
    for line in lines:
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            if level is None:
                if m.group(2).strip().lower() == want:
                    level = len(m.group(1))
                continue
            if len(m.group(1)) <= level:
                break
        if level is not None:
            got.append(line)
    return got


def resolve(copy, ref, lines):
    """A section may say `see <file> -> <heading>`; follow it once."""
    body = [l for l in lines if l.strip()]
    if len(body) == 1:
        m = re.match(r"^\s*(?:[-*]\s+)?see\s+`?([^`\s]+)`?\s*(?:→|->)\s*(.+?)\s*$", body[0], re.I)
        if m:
            text = show(copy, ref, m.group(1))
            if text is not None:
                return heading_block(text, m.group(2).strip("`# "))
            return []
    return lines


def patterns(lines):
    """bullets like: - `regex`: words  ->  [(compiled, words)]"""
    out = []
    for line in lines:
        m = re.match(r"^\s*[-*]\s+`([^`]+)`\s*(?:[:—–-]+\s*(.*))?$", line)
        if not m:
            continue
        try:
            rx = re.compile(m.group(1))
        except re.error:
            sys.stderr.write("increments guard: ignored an invalid pattern in the repo's shared file: %s\n" % m.group(1))
            continue
        if rx.search(""):
            continue  # a pattern that matches everything would stop all work
        out.append((rx, (m.group(2) or "").strip(), m.group(1)))
    return out


def segments(command):
    """Split a shell command into simple commands, with quoted text and heredoc bodies
    removed, so a pattern word inside a commit message or an echo does not match.
    A `bash -c "..."` segment keeps its quoted program text."""
    command = re.sub(r"<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n.*?\n\s*\1\b", "", command, flags=re.S)
    raws, cur, quote, i = [], [], None, 0
    while i < len(command):
        c = command[i]
        if quote:
            cur.append(c)
            if c == "\\" and quote == '"' and i + 1 < len(command):
                i += 1
                cur.append(command[i])
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
            cur.append(c)
        elif c == "\\" and i + 1 < len(command):
            cur.append(c)
            i += 1
            cur.append(command[i])
        elif c in ";\n|&":
            raws.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    raws.append("".join(cur))
    out = []
    for raw in raws:
        if re.match(r"^\s*(?:\w+=\S*\s+)*(?:\S*/)?(?:ba|z|da)?sh\s+-\w*c\s", raw):
            out.append(raw.strip())
            continue
        stripped = re.sub(r"\"(?:[^\"\\]|\\.)*\"|'[^']*'", '""', raw).strip()
        if stripped:
            out.append(stripped)
    return out


def hits(rx, segs):
    return any(rx.search(sg) for sg in segs)


# ---------- the sheet ----------

class Sheet:
    def __init__(self):
        os.makedirs(STATE, exist_ok=True)
        self.lock = open(os.path.join(STATE, "ports.lock"), "a+")
        deadline = time.time() + 3
        while True:  # never wait on a stuck holder: give up and let the call go
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    raise RuntimeError("the port sheet is locked by another check")
                time.sleep(0.05)
        self.path = os.path.join(STATE, "ports.json")
        try:
            with open(self.path) as f:
                self.data = json.load(f)
        except Exception:
            self.data = {}
        self.data.setdefault("holds", [])
        self.data.setdefault("other", [])
        cfg = dict(DEFAULTS)
        try:
            with open(os.path.join(STATE, "config.json")) as f:
                cfg.update(json.load(f))
        except Exception:
            pass
        self.cfg = cfg

    def live(self, hold):
        return hold.get("until", 0) > time.time() and os.path.isdir(hold.get("copy", ""))

    def prune(self):
        self.data["holds"] = [h for h in self.data["holds"] if self.live(h)]
        self.data["other"] = [h for h in self.data["other"] if self.live(h)]

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)

    def close(self):
        fcntl.flock(self.lock, fcntl.LOCK_UN)
        self.lock.close()


def stamp(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%H:%M")


# ---------- settings file ----------

def block_values(lines, base):
    """returns (settings_file, [(key, value)]) from the ## Ports section."""
    settings, pairs = ".env", []
    for line in lines:
        m = re.match(r"^\s*settings file:\s*`?([^`\s]+)`?\s*$", line, re.I)
        if m:
            settings = m.group(1)
            continue
        m = re.match(r"^\s*[-*]\s+`?([A-Za-z_][A-Za-z0-9_]*)`?\s*=\s*`?(.+?)`?\s*$", line)
        if not m:
            continue
        key, expr = m.group(1), m.group(2)
        em = re.match(r"^base(?:\s*\+\s*(\d+))?$", expr)
        if em:
            pairs.append((key, str(base + int(em.group(1) or 0))))
        else:
            val = re.sub(r"\{base(?:\s*\+\s*(\d+))?\}",
                         lambda x: str(base + int(x.group(1) or 0)), expr)
            pairs.append((key, val))
    return settings, pairs


def write_settings(copy, settings, pairs):
    path = os.path.realpath(os.path.join(copy, settings))
    if not path.startswith(copy + os.sep):
        raise ValueError("settings file outside the copy")
    text = ""
    if os.path.exists(path):
        with open(path) as f:
            text = f.read()
    lines = text.splitlines()
    for key, val in pairs:
        new = "%s=%s" % (key, val)
        for i, l in enumerate(lines):
            if re.match(r"^\s*(?:export\s+)?%s\s*=" % re.escape(key), l):
                lines[i] = new
                break
        else:
            lines.append(new)
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


# ---------- main ----------

def stop(msg):
    sys.stderr.write(msg.rstrip() + "\n")
    sys.exit(2)


def release(copy):
    copy = os.path.realpath(copy)
    sheet = Sheet()
    try:
        sheet.data["holds"] = [h for h in sheet.data["holds"] if h.get("copy") != copy]
        sheet.data["other"] = [h for h in sheet.data["other"] if h.get("copy") != copy]
        sheet.prune()
        sheet.save()
    finally:
        sheet.close()


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "release":
        release(sys.argv[2])
        return
    try:
        event = json.load(sys.stdin)
    except Exception:
        return
    if event.get("tool_name", "Bash") != "Bash":
        return
    command = (event.get("tool_input") or {}).get("command") or ""
    cwd = event.get("cwd") or os.getcwd()
    copy = toplevel(cwd)
    if not copy or not command.strip():
        return
    ref = default_ref(copy)
    if not ref:
        return
    shared = show(copy, ref, ".increments/shared.md")
    if shared is None:
        return
    secs = sections(shared)

    def sec(name):
        return resolve(copy, ref, secs.get(name, []))

    segs = segments(command)
    # 1. never from a crewmate
    for rx, words, src in patterns(sec("never from a crewmate")):
        if hits(rx, segs):
            stop("Stopped by the increments guard: this command is never a crewmate's here (%s). %s"
                 % (src, words or "The repo reserves it for the captain."))

    needs = [p for p in patterns(sec("needs a block")) if hits(p[0], segs)]
    others = [p for p in patterns(sec("other holds")) if hits(p[0], segs)]
    if not needs and not others:
        return

    sheet = Sheet()
    try:
        sheet.prune()
        ttl = float(sheet.cfg["ttl_hours"]) * 3600

        # 2. other holds: a named single thing with a time limit
        for rx, words, src in others:
            m = re.match(r"^\s*(.+?)\s*,\s*(\d+)\s*min", words)
            name, minutes = (m.group(1), int(m.group(2))) if m else (words or src, 30)
            held = next((h for h in sheet.data["other"] if h["name"] == name), None)
            if held and held["copy"] != copy:
                stop("Stopped by the increments guard: '%s' is held by another copy until %s. "
                     "Wait, or do something else first." % (name, stamp(held["until"])))
            if not held:
                sheet.data["other"].append({"name": name, "copy": copy,
                                            "until": time.time() + minutes * 60})
        if not needs:
            sheet.save()
            return

        # 3. port block
        mine = next((h for h in sheet.data["holds"] if h["copy"] == copy), None)
        if mine:
            sheet.save()
            return
        c = sheet.cfg
        taken = {h["base"] for h in sheet.data["holds"]}
        free = [c["start"] + i * c["size"] for i in range(c["blocks"]) if c["start"] + i * c["size"] not in taken]
        if not free:
            who = ", ".join("%d (%s until %s)" % (h["base"], os.path.basename(h["copy"]), stamp(h["until"]))
                            for h in sheet.data["holds"])
            stop("Stopped by the increments guard: all %d port blocks are held: %s. "
                 "Wait for one to free, or stop what you started." % (c["blocks"], who))
        base = free[0]
        settings, pairs = block_values(sec("ports"), base)
        until = time.time() + ttl
        sheet.data["holds"].append({"base": base, "copy": copy, "since": time.time(), "until": until,
                                    "session": event.get("session_id", "")})
        sheet.save()
        wrote = ""
        if pairs:
            try:
                write_settings(copy, settings, pairs)
                wrote = "Your settings file %s now has %s. " % (
                    settings, ", ".join("%s=%s" % p for p in pairs))
            except Exception as e:
                wrote = "I could not write %s (%s); put these lines in it yourself: %s. " % (
                    settings, e, "; ".join("%s=%s" % p for p in pairs))
        me = os.path.abspath(__file__)
        stop("Block %d is yours until %s. %sRun the command again.\n"
             "Register its release now: infinitary-stops-axi add --label \"free port block %d\" "
             "%s" % (base, stamp(until), wrote, base,
                     shlex.quote("python3 %s release %s || true" % (shlex.quote(me), shlex.quote(copy)))))
    finally:
        sheet.close()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # fail open, visibly: any other non-zero exit lets the call go
        sys.stderr.write("increments guard could not run (%s); the call goes on.\n" % e)
        sys.exit(1)
