#!/usr/bin/env python3
"""increments guard: a PreToolUse check for Bash, run by Infinitary's Hooks.

Reads Claude Code hook input on stdin. In a repo whose default branch carries
.increments/shared.md it:
  - stops commands the repo lists under "## Never from a crewmate" (exit 2),
  - stops a command listed under "## Needs a setting" when its own command line
    does not set the setting the line names, such as UI_PORT=4302 in front of a
    test runner whose server would otherwise take a fixed port (exit 2),
  - hands out a port block (one sheet per computer, 4400-4499 unless the
    computer's config.json says otherwise) for commands listed under
    "## Needs a block", writes the block's values into the copy's settings file,
    and stops that first call with the block named (exit 2); the next call goes,
    and puts the block's lines back first if the settings file lost them,
  - holds named single things listed under "## Other holds" for a time limit.
In a repo without the file, or on any internal error, it lets the call go.

A pattern is tried against each simple command the shell would run, as typed and
with what wraps it taken off: leading settings, wrappers such as the load line
(infinitary-load-axi run ... --), env, timeout and nice, `bash -c` and eval,
subshells and command substitutions, and a package script or binary called any
usual way (pnpm run x, pnpm -s x, npm run x, npx x, a script's own command line).
So one anchored pattern for the plain command catches its wrapped forms too.
Each reading keeps the settings in force for it (X=1 in front, env X=1, export
X=1 earlier in the same call), which is what "## Needs a setting" checks.

Also: `guard.py release <copy-folder>` frees every hold of a copy (run by a
crewmate's registered stop when its task ends), and `guard.py explain <folder> <command>`
prints, as one JSON line, what the guard would do with a command there, taking no
block and no hold (it feeds the setup view's command test).

Self-contained on purpose: only the file a hook names is kept and sent to other
computers. Reads the repo's files from its default branch with git, never from
the crewmate's copy, so a crewmate cannot loosen them.
"""
import datetime
import fcntl
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time

STATE = os.environ.get("INCREMENTS_STATE") or os.path.expanduser("~/.local/state/increments")
# 4400-4499: clear of what UI runs beside the blocks also listen on. A run on port P
# can also open helper servers on P+100, P+200 and P+300, so streams anywhere in
# 3900-4099 reach at most 4399; blocks here put theirs on 4500-4799.
DEFAULTS = {"start": 4400, "blocks": 10, "size": 10, "ttl_hours": 12}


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


SETTING_NAME = re.compile(r"\s*(?:,|\band\b)?\s*`([A-Za-z_][A-Za-z0-9_]*)`")


def setting_rules(lines):
    """bullets like: - `regex` needs `NAME`: words  ->  [(compiled, [names], words, regex)].
    Several names (`A` and `B`, or `A`, `B`) are all needed."""
    out = []
    for line in lines:
        m = re.match(r"^\s*[-*]\s+`([^`]+)`(.*)$", line)
        if not m:
            continue
        rest, names = m.group(2), []
        need = re.match(r"^\s+needs\b", rest)
        if need:
            rest = rest[need.end():]
            while True:
                n = SETTING_NAME.match(rest)
                if not n:
                    break
                names.append(n.group(1))
                rest = rest[n.end():]
        if not names:
            sys.stderr.write("increments guard: ignored a line under Needs a setting that names no setting "
                             "(write it as - `pattern` needs `NAME`: words): %s\n" % line.strip())
            continue
        try:
            rx = re.compile(m.group(1))
        except re.error:
            sys.stderr.write("increments guard: ignored an invalid pattern in the repo's shared file: %s\n" % m.group(1))
            continue
        if rx.search(""):
            continue  # a pattern that matches everything would stop all work
        words = re.sub(r"^\s*[:—–-]+\s*", "", rest).strip()
        out.append((rx, names, words, m.group(1)))
    return out


# ---------- reading a command ----------
#
# A pattern is tried against every simple command the shell would run, in several
# readings: as typed (quoted text and heredoc bodies removed), and with what wraps it
# taken off - leading settings (X=1), wrappers such as env, timeout, nice and the load
# line, `bash -c "..."` and eval, subshells and command substitutions - and with a
# package script or binary called any usual way also read in its plain spellings.
# Readings only ever add: a command stopped before is still stopped.
#
# Each reading is also kept with the settings in force for the program it reads: X=1 in
# front of it or of anything wrapping it, env and cross-env X=1 (env -i and -u take them
# away), and export X=1 earlier in the same call. A pattern sees one reading at a time, and
# the reading with the settings taken off never shows them, so "## Needs a setting" checks
# the kept settings instead of asking a pattern to look for them. The check leans open:
# an export inside a subshell or a pipeline still counts for the commands after it.

SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
KEYWORDS = {"!", "{", "}", "if", "then", "else", "elif", "do", "while", "until"}
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# wrapper -> (its options that take a value, positional words before the command)
WRAPPERS = {
    "env": ({"-u", "--unset", "-C", "--chdir"}, 0),
    "cross-env": (set(), 0),
    "timeout": ({"-s", "--signal", "-k", "--kill-after"}, 1),
    "nice": ({"-n", "--adjustment"}, 0),
    "ionice": ({"-c", "--class", "-n", "--classdata"}, 0),
    "nohup": (set(), 0),
    "setsid": (set(), 0),
    "stdbuf": ({"-i", "-o", "-e", "--input", "--output", "--error"}, 0),
    "time": ({"-f", "--format", "-o", "--output"}, 0),
    "command": (set(), 0),
    "builtin": (set(), 0),
    "exec": ({"-a"}, 0),
    "sudo": ({"-u", "--user", "-g", "--group", "-h", "--host", "-p", "--prompt", "-C", "--close-from",
              "-D", "--chdir", "-r", "--role", "-t", "--type", "-U", "--other-user", "-T",
              "--command-timeout"}, 0),
    "doas": ({"-u", "-C"}, 0),
    "xargs": ({"-a", "--arg-file", "-d", "--delimiter", "-E", "-I", "-L", "--max-lines", "-n", "--max-args",
               "-P", "--max-procs", "-s", "--max-chars"}, 0),
    "infinitary-load-axi": ({"--processors", "--memory-mib"}, 0),
}
CONCURRENTLY_TAKES = {"-n", "--names", "-c", "--prefix-colors", "-p", "--prefix", "-l", "--prefix-length",
                      "-t", "--timestamp-format", "-s", "--success", "--restart-tries", "--restart-after",
                      "-m", "--max-processes", "--default-input-target", "--name-separator"}
PNPM_TAKES = {"-C", "--dir", "--filter", "-F", "--filter-prod", "--reporter", "--loglevel",
              "--workspace-concurrency", "--resume-from", "--test-pattern", "--changed-files-ignore-pattern"}
PNPM_BUILTINS = {"install", "i", "add", "remove", "rm", "uninstall", "un", "update", "up", "upgrade", "link",
                 "ln", "unlink", "import", "rebuild", "rb", "prune", "fetch", "patch", "patch-commit",
                 "patch-remove", "audit", "list", "ls", "ll", "la", "outdated", "why", "licenses", "publish",
                 "pack", "store", "root", "bin", "config", "c", "get", "set", "init", "env", "setup", "server",
                 "deploy", "doctor", "create", "recursive", "multi", "m", "help", "approve-builds",
                 "ignored-builds", "cat-file", "cat-index", "find-hash", "self-update", "dedupe", "install-test",
                 "it", "catalog", "sbom", "login", "logout", "whoami", "version"}
YARN_BUILTINS = {"add", "install", "remove", "up", "upgrade", "info", "init", "workspaces", "node", "bin",
                 "cache", "config", "why", "pack", "publish", "set", "plugin", "version", "constraints",
                 "explain", "npm", "patch", "patch-commit", "link", "unlink", "rebuild", "dedupe", "search",
                 "import", "list", "outdated", "audit", "login", "logout", "global", "create"}
LIMIT_DEPTH, LIMIT_READINGS = 6, 20000  # nesting depth; a safety stop far above any real command


def _matching_paren(text, i):
    """index of the ')' closing the '(' at text[i], skipping quoted text; len(text) if none."""
    depth, quote, j = 0, None, i
    while j < len(text):
        c = text[j]
        if quote:
            if c == "\\" and quote == '"':
                j += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "\\":
            j += 1
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return len(text)


def scan(text):
    """Split shell text into simple commands, each a list of words (raw, value, shown).
    value is the word with quotes taken off; shown is what patterns see, quoted text as "".
    Splits on ; | & newline ( ); returns (commands, inner), inner being (index of the command
    it sits in, text) for each $(...) and `...`, quoted or not, which the shell runs too. A
    substitution stays in its word, shown as "", so X=$(cat f) cmd is one command that sets X."""
    cmds, words, inner = [], [], []
    cur = None  # [raw chars, value chars, shown chars] of the word being read

    def grow():
        nonlocal cur
        if cur is None:
            cur = [[], [], []]
        return cur

    def end_word():
        nonlocal cur
        if cur is not None:
            words.append(tuple("".join(p) for p in cur))
            cur = None

    def end_cmd():
        end_word()
        if words:
            cmds.append(list(words))
            del words[:]

    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            if text[i + 1] == "\n":
                i += 2
                continue
            w = grow()
            w[0].append(text[i:i + 2])
            w[1].append(text[i + 1])
            w[2].append(text[i:i + 2])
            i += 2
        elif c == "'":
            j = text.find("'", i + 1)
            j = n if j < 0 else j
            w = grow()
            w[0].append(text[i:j + 1])
            w[1].append(text[i + 1:j])
            w[2].append('""')
            i = j + 1
        elif c == '"':
            j, body = i + 1, []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    body.append(text[j + 1] if text[j + 1] in '"\\$`' else text[j:j + 2])
                    j += 2
                elif text.startswith("$(", j):
                    k = _matching_paren(text, j + 1)
                    inner.append((len(cmds), text[j + 2:k]))
                    body.append(text[j:k + 1])
                    j = k + 1
                elif text[j] == "`":
                    k = j + 1
                    while k < n and text[k] != "`":
                        k += 2 if text[k] == "\\" else 1
                    inner.append((len(cmds), text[j + 1:k]))
                    body.append(text[j:k + 1])
                    j = k + 1
                else:
                    body.append(text[j])
                    j += 1
            w = grow()
            w[0].append(text[i:j + 1])
            w[1].append("".join(body))
            w[2].append('""')
            i = j + 1
        elif text.startswith("$(", i) or c == "`":
            # a command substitution is part of its word (UI_PORT=$(cat port) cmd keeps its
            # setting); the command inside it is read on its own, as the shell runs it too
            if c == "`":
                k = i + 1
                while k < n and text[k] != "`":
                    k += 2 if text[k] == "\\" else 1
                inner.append((len(cmds), text[i + 1:k]))
            else:
                k = _matching_paren(text, i + 1)
                inner.append((len(cmds), text[i + 2:k]))
            w = grow()
            w[0].append(text[i:k + 1])
            w[1].append(text[i:k + 1])
            w[2].append('""')
            i = k + 1
        elif c == "#" and cur is None:
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif c in " \t\r":
            end_word()
            i += 1
        elif c == "&" and ((cur is not None and cur[0] and cur[0][-1][-1:] in ("<", ">"))
                           or text[i + 1:i + 2] == ">"):
            w = grow()  # a redirection such as 2>&1 or &>file stays in its word
            for p in w:
                p.append(c)
            i += 1
        elif c in ";|&\n()":
            end_cmd()
            i += 1
        else:
            w = grow()
            for p in w:
                p.append(c)
            i += 1
    end_cmd()
    return cmds, inner


HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n(.*?)\n[ \t]*\2\b", re.S)
SHELL_BEFORE = re.compile(r"(?:^|[;&|(`\n])\s*(?:[A-Za-z_]\w*=\S*\s+)*(?:(?:sudo|env|nohup|time)\s+)*"
                          r"(?:\S*/)?(?:ba|z|da|k)?sh\b([^;&|`\n]*)$")


def strip_heredocs(command):
    """Removes heredoc bodies (data, not commands); a body fed to a shell is returned as
    commands to read."""
    bodies = []

    def cut(m):
        before = SHELL_BEFORE.search(command, 0, m.start())
        if before and before.end() == m.start() and not re.search(r"(?:^|\s)-\w*c\b", before.group(1)):
            bodies.append(m.group(4))
        return m.group(3)  # the rest of the heredoc's own line is still commands
    return HEREDOC.sub(cut, command), bodies


class Reading:
    """What a command is read against: the copy's package.json scripts and where it runs."""

    def __init__(self, copy=None, ref=None, cwd=None):
        self.copy, self.ref = copy, ref
        rel = os.path.relpath(os.path.realpath(cwd), copy) if copy and cwd else "."
        self.start = "" if rel == "." or rel.startswith("..") else rel
        self.cwd = self.start
        self.forms, self.seen, self.expanded, self.extra = [], set(), set(), 0
        # settings: names set to a non-empty value for the program being read; shellvars: set
        # in this shell without export, which `export NAME` later hands on
        self.env, self.shellvars = frozenset(), frozenset()
        self.pairs, self.paired = [], set()  # (reading, the settings in force for it)
        self._pkgs, self._dirs = {}, None

    def add(self, form, typed=False, env=None):
        """typed: the command as typed, always kept; other readings stop at the safety limit.
        env: the settings in force for this reading, the current ones when None; False keeps
        none yet (read() keeps the typed form's once it knows them)."""
        form = form.strip()
        if form and form not in self.seen and (typed or self.extra < LIMIT_READINGS):
            self.extra += 0 if typed else 1
            self.seen.add(form)
            self.forms.append(form)
        if env is not False:
            self.keep(form, self.env if env is None else env, typed)

    def keep(self, form, env, typed=False):
        key = (form.strip(), frozenset(env))
        if key[0] and key not in self.paired and (typed or len(self.paired) < LIMIT_READINGS):
            self.paired.add(key)
            self.pairs.append(key)

    # package.json scripts, from the default branch and from the copy: both only add readings
    def package(self, d):
        if not self.copy:
            return None
        if d not in self._pkgs:
            texts = []
            try:
                with open(os.path.join(self.copy, d, "package.json")) as f:
                    texts.append(f.read())
            except Exception:
                pass
            if self.ref:
                t = show(self.copy, self.ref, (d + "/" if d else "") + "package.json")
                if t is not None:
                    texts.append(t)
            name, scripts, found = None, {}, False
            for t in texts:
                try:
                    data = json.loads(t)
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                found = True
                if isinstance(data.get("name"), str):
                    name = name or data["name"]
                for k, v in (data.get("scripts") or {}).items() if isinstance(data.get("scripts"), dict) else ():
                    if isinstance(v, str) and v not in scripts.setdefault(k, []):
                        scripts[k].append(v)
            self._pkgs[d] = (name, scripts) if found else None
        return self._pkgs[d]

    def nearest(self, d):
        d = d or ""
        while True:
            if self.package(d):
                return d
            if not d:
                return None
            d = os.path.dirname(d)

    def dirs(self):
        if self._dirs is None:
            out = git(self.copy, "ls-tree", "-r", "--name-only", self.ref)[1] if self.copy and self.ref else ""
            ds = {""}
            for line in out.splitlines():
                if (line == "package.json" or line.endswith("/package.json")) and "node_modules/" not in line:
                    ds.add(os.path.dirname(line))
            self._dirs = sorted(ds)
        return self._dirs

    def filtered(self, f):
        """package folders a pnpm --filter or a workspace name selects."""
        if not f or f.startswith("!") or f.startswith("["):
            return []
        f = f.replace("...", "").rstrip("^").strip("{}")
        if not f:
            return []
        if f.startswith(".") or f.startswith("/"):
            want = inside(self.copy, self.cwd, f)
            return [d for d in self.dirs() if fnmatch.fnmatch(d, want) or d == want]
        out = []
        for d in self.dirs():
            p = self.package(d)
            name = p[0] if p else None
            if name and (fnmatch.fnmatch(name, f) or name.split("/")[-1] == f):
                out.append(d)
        return out

    def bodies(self, script, dirs):
        out = []
        for d in dirs:
            p = self.package(d) if d is not None else None
            for b in (p[1].get(script, []) if p else []):
                out.append((d, b))
        return out


def inside(copy, cwd, path):
    """path, typed in folder cwd of the copy, relative to the copy's top ('' for the top or outside)."""
    full = os.path.normpath(os.path.join(copy or "/", cwd, path))
    rel = os.path.relpath(full, copy) if copy else "."
    return "" if rel == "." or rel == ".." or rel.startswith("../") else rel


def joined(words):
    return " ".join(w[2] for w in words)


def word(text):
    return (text, text, text)


def skip_options(words, takes, positional=0):
    i = 1
    while i < len(words):
        v = words[i][1]
        if v == "--":
            i += 1
            break
        if v.startswith("-"):
            i += 2 if v in takes else 1
            continue
        break
    return words[i + positional:]


def script_forms(r, script, args):
    shown = joined(args)
    for form in ("pnpm %s", "pnpm run %s", "npm run %s", "yarn %s"):
        r.add((form % script) + (" " + shown if shown else ""))


def run_script(r, script, args, dirs, depth, bare=True):
    """a package script called any usual way: its plain spellings, then its own command line."""
    if args and args[0][1] == "--":
        args = args[1:]
    if bare:
        script_forms(r, script, args)
    found = r.bodies(script, dirs)
    saved = r.cwd
    for d, body in found:
        text = body + "".join(" " + a[0] for a in args)
        if (d, text, r.env) in r.expanded:
            continue  # once per folder, text and settings: a script calling itself ends here
        r.expanded.add((d, text, r.env))
        r.cwd = d or ""
        read(r, text, depth + 1)
    r.cwd = saved
    return bool(found)


def run_binary(r, words, depth):
    """a package binary called any usual way (npx x, pnpm exec x, node_modules/.bin/x)."""
    if not words:
        return
    shown = joined(words[1:])
    for form in ("pnpm exec %s", "npx %s"):
        r.add((form % words[0][2]) + (" " + shown if shown else ""))
    plain(r, words, depth + 1)


def unscoped(r):
    return [d for d in dict.fromkeys([r.nearest(r.cwd), r.nearest(r.start), ""]) if d is not None]


def package_call(r, w, depth):
    """npx, pnpm, npm, yarn and bun spellings of a script or binary call. True if handled."""
    name = os.path.basename(w[0][1])
    if "node_modules/.bin/" in w[0][1]:
        run_binary(r, [word(name)] + w[1:], depth)
        return True
    if name in ("npx", "bunx", "pnpx"):
        rest = skip_options(w, {"-p", "--package", "--cache", "-c", "--call"})
        call = next((w[i + 1][1] for i in range(1, len(w) - 1) if w[i][1] in ("-c", "--call")), None)
        if call is not None:
            read(r, call, depth + 1)
        run_binary(r, rest, depth)
        return True
    if name == "pnpm":
        filters, dirs, recursive, i = [], [], False, 1
        while i < len(w) and w[i][1].startswith("-"):
            v = w[i][1]
            key, _, val = v.partition("=")
            if key in PNPM_TAKES:
                if not val:
                    i += 1
                    val = w[i][1] if i < len(w) else ""
                if key in ("--filter", "-F", "--filter-prod"):
                    filters.append(val)
                elif key in ("-C", "--dir"):
                    dirs.append(r.nearest(inside(r.copy, r.cwd, val)))
            elif v in ("-r", "--recursive"):
                recursive = True
            elif v in ("-w", "--workspace-root"):
                dirs.append("")
            i += 1
        if i >= len(w):
            return True
        sub, rest = w[i][1], w[i + 1:]
        scoped = bool(filters or dirs or recursive)
        scope = dirs + [d for f in filters for d in r.filtered(f)]
        if recursive and not filters:
            scope += r.dirs()
        if not scoped:
            scope = unscoped(r)
        if sub in ("exec", "dlx"):
            shell = any(x[1] in ("-c", "--shell-mode") for x in rest[:3])
            rest = skip_options([w[i]] + rest, {"--package", "--filter", "-F", "--reporter"})
            if shell and rest:
                read(r, " ".join(x[1] for x in rest), depth + 1)
            else:
                run_binary(r, rest, depth)
        elif sub in ("run", "run-script"):
            rest = skip_options([w[i]] + rest, {"--filter", "-F", "--reporter", "--resume-from"})
            if rest:
                run_script(r, rest[0][1], rest[1:], scope, depth, bare=not scoped)
        elif sub in ("test", "t", "tst", "start"):
            run_script(r, "start" if sub == "start" else "test", rest, scope, depth, bare=not scoped)
        elif sub not in PNPM_BUILTINS:
            if not run_script(r, sub, rest, scope, depth, bare=not scoped) and not scoped:
                run_binary(r, w[i:], depth)
        return True
    if name == "npm":
        rest = skip_options(w, {"-w", "--workspace", "--prefix", "--loglevel"})
        scope = [d for x in range(1, len(w) - 1) if w[x][1] in ("-w", "--workspace")
                 for d in r.filtered(w[x + 1][1])]
        if not rest:
            return True
        sub = rest[0][1]
        if sub in ("run", "run-script", "rum", "urn"):
            rest = skip_options(rest, {"-w", "--workspace"})
            if rest:
                run_script(r, rest[0][1], rest[1:], scope or unscoped(r), depth, bare=not scope)
        elif sub in ("test", "t", "tst", "start", "stop", "restart"):
            run_script(r, {"t": "test", "tst": "test"}.get(sub, sub), rest[1:], scope or unscoped(r), depth,
                       bare=not scope)
        elif sub in ("exec", "x"):
            call = next((rest[k + 1][1] for k in range(1, len(rest) - 1) if rest[k][1] in ("-c", "--call")), None)
            if call is not None:
                read(r, call, depth + 1)
            run_binary(r, skip_options(rest, {"-c", "--call", "--package", "-w", "--workspace"}), depth)
        return True
    if name == "yarn":
        rest = skip_options(w, {"--cwd"})
        if not rest:
            return True
        sub = rest[0][1]
        if sub == "workspace" and len(rest) >= 3:
            scope = r.filtered(rest[1][1])
            sub2 = rest[2][1]
            if sub2 in ("exec", "dlx"):
                run_binary(r, rest[3:], depth)
            elif sub2 == "run":
                if len(rest) > 3:
                    run_script(r, rest[3][1], rest[4:], scope, depth, bare=False)
            else:
                run_script(r, sub2, rest[3:], scope, depth, bare=False)
        elif sub in ("exec", "dlx"):
            run_binary(r, skip_options(rest, {"-p", "--package"}), depth)
        elif sub == "run":
            if len(rest) > 1:
                run_script(r, rest[1][1], rest[2:], unscoped(r), depth)
        elif sub not in YARN_BUILTINS:
            if not run_script(r, sub, rest[1:], unscoped(r), depth):
                run_binary(r, rest, depth)
        return True
    if name == "bun":
        if len(w) < 2:
            return True
        sub = w[1][1]
        if sub == "x":
            run_binary(r, w[2:], depth)
        elif sub == "run" and len(w) > 2:
            if not run_script(r, w[2][1], w[3:], unscoped(r), depth):
                run_binary(r, w[2:], depth)
        elif not sub.startswith("-"):
            if not run_script(r, sub, w[2:], unscoped(r), depth):
                run_binary(r, w[1:], depth)
        return True
    return False


def script_of(r, words):
    """A command that is a root package script's own command line, such as
    `tsx scripts/app.ts deploy` for "app": "tsx scripts/app.ts", read as that script."""
    root = r.package("") if r.copy else None
    if not root:
        return
    norm = [re.sub(r"^\./", "", x[1]) for x in words]
    for script, bodies in root[1].items():
        for body in bodies:
            cmds, inner = scan(body)
            if len(cmds) != 1 or inner:
                continue
            bw = [x for x in cmds[0]]
            while bw and ASSIGN.match(bw[0][1]):
                bw = bw[1:]
            want = [re.sub(r"^\./", "", x[1]) for x in bw]
            if want and norm[:len(want)] == want:
                script_forms(r, script, words[len(want):])


TRACKED = {"DEPLOY_HOST"}  # settings whose value is kept too, as the item "NAME=value", for the grant check


def forget(env, name):
    return frozenset(i for i in env if i != name and not i.startswith(name + "="))


def assign(env, value, track=False):
    """NAME=value: NAME is set when the value is not empty, unset when it is. With track, a
    tracked setting also keeps its value as the item NAME=value; only a setting written in front
    of a command (or after env) is tracked, never an export or a bare NAME=value, because only
    that reaches the command for sure."""
    name, _, val = value.partition("=")
    env = forget(env, name)
    if not val:
        return env
    return env | {name} | ({value} if track and name in TRACKED else set())


def untrack(env):
    return frozenset(i for i in env if not any(i.startswith(t + "=") for t in TRACKED))


def env_parse(w):
    """env's options, with bundled short ones (-vu NAME, -iu NAME) read: returns
    (unset names, starts clean, split string or None, index of the first word after the options)."""
    unset, clean, split, k = [], False, None, 1
    while k < len(w):
        v = w[k][1]
        if v == "--":
            k += 1
            break
        if v in ("-", "--ignore-environment"):
            clean = True
        elif v.startswith("--"):
            key, eq, val = v.partition("=")
            if key in ("--unset", "--chdir", "--split-string") and not eq and k + 1 < len(w):
                k += 1
                val = w[k][1]
            if key == "--unset":
                unset.append(val)
            elif key == "--split-string":
                split = val
        elif v.startswith("-") and len(v) > 1:
            for i, c in enumerate(v[1:], 1):
                if c == "i":
                    clean = True
                elif c in "uCS":
                    val = v[i + 1:]
                    if not val and k + 1 < len(w):
                        k += 1
                        val = w[k][1]
                    if c == "u":
                        unset.append(val)
                    elif c == "S":
                        split = val
                    break
        else:
            break
        k += 1
    return unset, clean, split, k


def shell_settings(r, words):
    """export, unset and a bare NAME=value change the settings of the commands after them in
    the same shell; a bare NAME=value reaches a program only once exported."""
    while words and (words[0][1] in KEYWORDS or words[0][1] in ("command", "builtin")):
        words = words[1:]
    if not words:
        return
    first = words[0][1]
    if all(ASSIGN.match(x[1]) for x in words):
        for x in words:
            name = x[1].partition("=")[0]
            r.shellvars = assign(r.shellvars, x[1])
            if name in r.env:
                r.env = assign(r.env, x[1])
    elif first == "export":
        drop = any(x[1] == "-n" for x in words[1:])
        for x in words[1:]:
            name, eq, _ = x[1].partition("=")
            if x[1].startswith("-") or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                continue
            if drop:
                r.env = forget(r.env, name)
            elif eq:
                r.env, r.shellvars = assign(r.env, x[1]), assign(r.shellvars, x[1])
            elif name in r.shellvars:
                r.env = r.env | {i for i in r.shellvars if i == name or i.startswith(name + "=")}
    elif first == "unset":
        names = {x[1] for x in words[1:] if not x[1].startswith("-")}
        for n in names:
            r.env, r.shellvars = forget(r.env, n), forget(r.shellvars, n)


def plain(r, words, depth):
    """Reads one simple command through what wraps it and adds each reading. Returns the
    settings in force for the program it runs; what it reads inside sees them too."""
    saved = r.env
    try:
        return unwrap(r, words, depth)
    finally:
        r.env = saved


def unwrap(r, words, depth):
    if depth > LIMIT_DEPTH:
        return r.env
    w = list(words)
    for _ in range(16):
        while w and (ASSIGN.match(w[0][1]) or w[0][1] in KEYWORDS):
            if w[0][1] not in KEYWORDS:
                r.env = assign(r.env, w[0][1], track=True)
            w = w[1:]
        if not w:
            return r.env
        name = os.path.basename(w[0][1])
        if name in SHELLS:
            has_c, k = False, 1
            while k < len(w) and w[k][1][:1] in ("-", "+") and w[k][1] not in ("-", "--"):
                v = w[k][1]
                if v.startswith("--"):
                    k += 2 if v in ("--rcfile", "--init-file") else 1
                    continue
                has_c = has_c or (v.startswith("-") and "c" in v[1:])
                k += 2 if ("o" in v[1:] or "O" in v[1:]) else 1
            if has_c and k < len(w):
                read(r, w[k][1], depth + 1)
                return r.env
            here = next((x for x in w[1:] if x[1].startswith("<<<")), None)
            if here is not None:
                idx = w.index(here)
                text = here[1][3:] or (w[idx + 1][1] if idx + 1 < len(w) else "")
                read(r, text, depth + 1)
            break
        if name in ("eval", "cross-env-shell"):
            read(r, " ".join(x[1] for x in w[1:]), depth + 1)
            return r.env
        if name == "watch":
            rest = skip_options(w, {"-n", "--interval", "-q", "--equexit"})
            read(r, " ".join(x[1] for x in rest), depth + 1)
            return r.env
        if name == "concurrently":
            k = 1
            while k < len(w):
                v = w[k][1]
                if v.startswith("-"):
                    k += 2 if v in CONCURRENTLY_TAKES else 1
                    continue
                m = re.match(r"^(npm|pnpm|yarn|bun):(.+)$", v)
                read(r, "%s run %s" % m.groups() if m else v, depth + 1)
                k += 1
            return r.env
        if name == "command" and any(x[1] in ("-v", "-V") for x in w[1:3]):
            return r.env
        if name == "infinitary-load-axi":
            if len(w) < 2 or w[1][1] != "run":
                return r.env
            w = w[1:]
        spec = WRAPPERS.get(name)
        if not spec:
            break
        if name == "env":
            unset, clean, split, k = env_parse(w)
            if clean:
                r.env = frozenset()
            for n in unset:
                r.env = forget(r.env, n)
            if split is not None:
                read(r, " ".join([split] + [x[0] for x in w[k:]]), depth + 1)
                return r.env
            w = w[k:]
            continue
        elif name in ("sudo", "doas"):
            r.env = untrack(r.env)  # they start the command with their own settings
        w = skip_options(w, spec[0], spec[1])
    if not w:
        return r.env
    r.add(joined(w))
    if not package_call(r, w, depth):
        script_of(r, w)
    return r.env


def read(r, command, depth=0):
    if depth > LIMIT_DEPTH:
        return
    saved = r.env, r.shellvars  # what a shell exports ends with it
    try:
        text, bodies = strip_heredocs(command)
        cmds, inner = scan(text)
        for body in bodies:
            read(r, body, depth + 1)
        for i, words in enumerate(cmds + [None]):
            for _, sub in (x for x in inner if x[0] == i):
                read(r, sub, depth + 1)  # in order, so an earlier cd counts, as in the shell
            if words is None:
                break
            typed = joined(words)
            r.add(typed, typed=True, env=False)
            if words[0][1] in ("cd", "pushd") and len(words) > 1 and r.copy:
                r.cwd = inside(r.copy, r.cwd, words[1][1])
                r.keep(typed, r.env, typed=True)
                continue
            shell_settings(r, words)
            # the typed form runs the same program as its last reading, with the same settings
            r.keep(typed, plain(r, words, depth), typed=True)
    finally:
        r.env, r.shellvars = saved


def reading(command, copy=None, ref=None, cwd=None):
    r = Reading(copy, ref, cwd)
    read(r, command)
    return r


def segments(command, copy=None, ref=None, cwd=None):
    """Every reading of every simple command in a shell command, with quoted text and
    heredoc bodies removed, so a pattern word inside a commit message or an echo does not match."""
    return reading(command, copy, ref, cwd).forms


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


def settings_path(copy, settings):
    path = os.path.realpath(os.path.join(copy, settings))
    if not path.startswith(copy + os.sep):
        raise ValueError("%s points outside the copy" % settings)
    return path


def assigned(text, key):
    """the values the settings file gives key, in order, with quotes and a trailing comment taken off."""
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*(?:export\s+)?%s\s*=(.*)$" % re.escape(key), line)
        if not m:
            continue
        v = m.group(1).strip()
        if v[:1] in ("'", '"'):
            end = v.find(v[0], 1)
            v = v[1:end] if end > 0 else v[1:]
        else:
            v = re.sub(r"\s+#.*$", "", v)
        out.append(v)
    return out


def lost(copy, settings, pairs):
    """the block's lines the settings file no longer has, or gives another value."""
    path = settings_path(copy, settings)
    text = ""
    if os.path.exists(path):
        with open(path) as f:
            text = f.read()
    return [(k, v) for k, v in pairs if not assigned(text, k) or any(x != v for x in assigned(text, k))]


def write_settings(copy, settings, pairs):
    path = settings_path(copy, settings)
    text = ""
    if os.path.exists(path):
        with open(path) as f:
            text = f.read()
    lines = text.splitlines()
    for key, val in pairs:
        new, found = "%s=%s" % (key, val), False
        for i, l in enumerate(lines):
            if re.match(r"^\s*(?:export\s+)?%s\s*=" % re.escape(key), l):
                lines[i], found = new, True  # every line for the key, so a later one cannot win
        if not found:
            lines.append(new)
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


# ---------- asks and grants ----------
#
# "## Never from a crewmate" stops a command. A repo may let some of those commands wait for the
# captain's yes instead, with "## Ask the captain first": a command that matches a Never pattern
# and a pattern there is held (exit 0, permissionDecision ask) instead of stopped. A Never match
# with no match there is still stopped, so a guard that does not know the section (an older kept
# copy) stops them all: the repo's file fails closed.
#   "## Crewmates may run": a held command matching it goes, for every task.
#   "## A grant may cover": what a grant, made with `guard.py grant`, may name. A held command
#   goes while a live grant for its copy and conversation names an entry matching it and its own
#   DEPLOY_HOST setting is the grant's host, set in front of the command (an export does not count). The grant
#   command is itself always held for the
#   captain's yes, and a command naming grants.json is stopped.

GRANT_MAX_HOURS = 12
GRANT_HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
GRANTS_NAME = "grants.json"


def grants_file():
    return os.path.join(STATE, GRANTS_NAME)


def read_grants():
    """every grant in the file, live or not; nothing is written."""
    try:
        with open(grants_file()) as f:
            data = json.load(f)
        return [g for g in data.get("grants", [])
                if isinstance(g, dict) and isinstance(g.get("copy"), str) and isinstance(g.get("host"), str)
                and isinstance(g.get("conversation", ""), str) and isinstance(g.get("end"), (int, float))
                and isinstance(g.get("entries"), list) and all(isinstance(e, str) for e in g["entries"])]
    except Exception:
        return []


def live_grants(copy=None):
    now = time.time()
    return [g for g in read_grants()
            if isinstance(g.get("end"), (int, float)) and g["end"] > now and os.path.isdir(g.get("copy", ""))
            and (copy is None or g.get("copy") == copy)]


def write_grants(grants):
    path = grants_file()
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"grants": grants}, f, indent=2)
    os.replace(tmp, path)


def session_trusted(session):
    """The hook's session id is the one the shell sees as CLAUDE_CODE_SESSION_ID; only then does
    a grant's conversation mean anything to this check."""
    return bool(session) and session == os.environ.get("CLAUDE_CODE_SESSION_ID")


def grant_for(g, copy, session):
    if g.get("copy") != copy:
        return False
    conv = g.get("conversation") or ""
    return not conv or not session_trusted(session) or conv == session


def calls_grant(command, depth=0):
    """True if the command runs guard.py with the word grant after it, however it is wrapped."""
    if depth > 4:
        return False
    text, bodies = strip_heredocs(command)
    cmds, inner = scan(text)
    if any(calls_grant(b, depth + 1) for b in bodies) or any(calls_grant(t, depth + 1) for _, t in inner):
        return True
    for words in cmds:
        vals = [w[1] for w in words]
        for i, v in enumerate(vals):
            # a word the shell fills in later ($G, `...`) may be grant, so it is held too
            if os.path.basename(v) == "guard.py" and ("grant" in vals[i + 1:]
                                                     or any(re.search(r"[$`]", x) for x in vals[i + 1:])):
                return True
            if " " in v and calls_grant(v, depth + 1):
                return True
    return False


def host_of(env):
    """the DEPLOY_HOST value in force for a reading, or None."""
    for i in env:
        if i.startswith("DEPLOY_HOST="):
            return i.split("=", 1)[1]
    return None


def judge(r, secs_of, copy, session):
    """Decides the commands the repo reserves. secs_of(name) -> section lines. Returns one of
      ("never", words, src, form)         stop
      ("ask", reasons)                     held for the captain's yes; reasons: dicts
      ("standing", words) / ("granted", words)   goes
      None                                 nothing here is reserved."""
    nevers = patterns(secs_of("never from a crewmate"))
    asks = patterns(secs_of("ask the captain first"))
    crew = patterns(secs_of("crewmates may run"))
    cover = patterns(secs_of("a grant may cover"))
    grants = [g for g in live_grants(copy) if grant_for(g, copy, session)]
    held, seen = [], set()
    for form, env in r.pairs:
        if (form, env) in seen:
            continue
        seen.add((form, env))
        n = next((p for p in nevers if p[0].search(form)), None)
        if n is None:
            continue
        a = next((p for p in asks if p[0].search(form)), None)
        if a is None:
            return ("never", n[1], n[2], form)
        held.append((form, env, n, a))
    if not held:
        return None
    asking, granted, words = [], False, ""
    for form, env, n, a in held:
        words = words or a[1] or n[1]
        if any(p[0].search(form) for p in crew):
            continue
        host = host_of(env)
        by = [g for g in grants if host and g.get("host") == host
              and any(e == p[2] and p[0].search(form) for p in cover for e in g.get("entries", []))]
        if by:
            granted = True
            continue
        asking.append({"form": form, "words": a[1] or n[1], "src": a[2], "host": host,
                       "entries": [p[2] for p in cover if p[0].search(form)]})
    if asking:
        return ("ask", asking)
    return ("granted" if granted else "standing", words)


def ask_words(reasons, session):
    """the words of a held command: the repo's own, the consent card, and the grant line when one could cover it."""
    why = next((x["words"] for x in reasons if x["words"]), "") or "The repo holds it for the captain's yes."
    why = why.rstrip() + ("" if why.rstrip().endswith((".", "!", "?")) else ".")
    out = ("Held by the increments guard for the captain's yes: %s Infinitary now shows the captain a consent "
           "card with this exact command; their yes lets this one call run, once, and a no stops it." % why)
    entries = []
    for x in reasons:
        if not x["entries"]:
            entries = []
            break
        entries += [e for e in x["entries"] if e not in entries]
    if entries:
        host = next((x["host"] for x in reasons if x["host"]), None) or "<alias>"
        out += (" To let this task run it without a card each time, ask the captain for a grant on one consent "
                "card, with this exact line: python3 %s grant --host %s --hours %d %s . The grant is bound to "
                "this copy%s, ends after at most %d hours or when the task closes, and the command must then "
                "set DEPLOY_HOST=%s itself." % (shlex.quote(os.path.abspath(__file__)), host, GRANT_MAX_HOURS,
                                                 " ".join(shlex.quote(e) for e in entries),
                                                 " and conversation" if session_trusted(session) else " alone",
                                                 GRANT_MAX_HOURS, host))
    if not session_trusted(session):
        out += (" The hook's session id does not match the shell's CLAUDE_CODE_SESSION_ID, so a grant binds "
                "to this copy alone.")
    return out


def grant_ask_words(command, session):
    m = re.search(r"guard\.py['\"]?\s+(grant\b.*)$", command, re.S)
    line = (m.group(1) if m else command).strip().splitlines()[0][:300]
    out = ("Held by the increments guard for the captain's yes: this command makes a grant. A grant lets this "
           "copy run the named held commands, against the one host it names, without a consent card each time, "
           "for at most %d hours or until the task closes. Only the captain's yes on this card makes one: %s"
           % (GRANT_MAX_HOURS, line))
    if not session_trusted(session):
        out += (" The hook's session id does not match the shell's CLAUDE_CODE_SESSION_ID, so this grant binds "
                "to the copy alone, not to one conversation.")
    return out


def emit_ask(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                             "permissionDecisionReason": reason}}))


def grant(args):
    """guard.py grant --host <alias> --hours <n> <entry>...: records a grant for this copy and conversation.
    The hook holds this call for the captain's yes; it also checks what the hook cannot."""
    import argparse
    ap = argparse.ArgumentParser(prog="guard.py grant", add_help=False)
    ap.add_argument("--host", required=True)
    ap.add_argument("--hours", required=True)
    ap.add_argument("entries", nargs="+")
    try:
        a = ap.parse_args(args)
    except SystemExit:
        sys.stderr.write("usage: guard.py grant --host <alias> --hours <n> <entry>...\n")
        return 1
    if not GRANT_HOST.match(a.host):
        sys.stderr.write("increments guard: refused: the host must be a plain alias, such as example-prod.\n")
        return 1
    try:
        hours = float(a.hours)
    except ValueError:
        hours = -1
    if not 0 < hours <= GRANT_MAX_HOURS:
        sys.stderr.write("increments guard: refused: a grant ends in more than 0 and at most %d hours.\n" % GRANT_MAX_HOURS)
        return 1
    copy = toplevel(os.getcwd())
    ref = default_ref(copy) if copy else None
    shared = show(copy, ref, ".increments/shared.md") if ref else None
    if shared is None:
        sys.stderr.write("increments guard: refused: this folder is not a copy of a repo with increments on.\n")
        return 1
    secs = sections(shared)
    listed = [p[2] for p in patterns(resolve(copy, ref, secs.get("a grant may cover", [])))]
    bad = [e for e in a.entries if e not in listed]
    if bad:
        sys.stderr.write("increments guard: refused: not on the default branch's list under \"A grant may cover\": "
                         "%s. That list: %s\n" % (", ".join(bad), "; ".join(listed) or "empty"))
        return 1
    sheet = Sheet()
    try:
        now = time.time()
        conv = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        keep = [g for g in live_grants()
                if not (g.get("copy") == copy and (g.get("conversation") or "") == conv)]
        end = now + hours * 3600
        keep.append({"copy": copy, "conversation": conv, "host": a.host, "entries": list(dict.fromkeys(a.entries)),
                     "since": now, "end": end})
        write_grants(keep)
    finally:
        sheet.close()
    print("Grant recorded for this copy%s: host %s, until %s, covering %s."
          % (" and conversation" if conv else " alone", a.host, stamp(end), ", ".join(dict.fromkeys(a.entries))))
    return 0


# ---------- main ----------

def stop(msg):
    sys.stderr.write(msg.rstrip() + "\n")
    sys.exit(2)


def restore(copy, ports, base):
    """A copy that holds a block gets the block's lines back when its settings file lost them,
    for example when a fresh-copy step copied another checkout's file over it; then the call goes."""
    settings, pairs = block_values(ports, base)
    if not pairs:
        return
    try:
        gone = lost(copy, settings, pairs)
        if gone:
            write_settings(copy, settings, gone)
    except Exception as e:
        stop("Stopped by the increments guard: this copy holds port block %d, but its settings file %s "
             "does not have the block's lines and I could not write them (%s). Make %s a file of this "
             "copy's own with these lines, then run the command again: %s."
             % (base, settings, e, settings, "; ".join("%s=%s" % p for p in pairs)))
    if gone:
        sys.stderr.write("increments guard: %s had lost block %d's lines; I wrote %s back. The call goes on.\n"
                         % (settings, base, ", ".join("%s=%s" % p for p in gone)))


def release(copy):
    copy = os.path.realpath(copy)
    sheet = Sheet()
    try:
        sheet.data["holds"] = [h for h in sheet.data["holds"] if h.get("copy") != copy]
        sheet.data["other"] = [h for h in sheet.data["other"] if h.get("copy") != copy]
        sheet.prune()
        sheet.save()
        if os.path.exists(grants_file()):
            write_grants([g for g in live_grants() if g.get("copy") != copy])
    finally:
        sheet.close()


def explain(copy, command):
    """What the guard would do with a command in a copy, with no side effect: no block is handed out,
    no hold is taken, nothing is written. Returns a dict for the setup view's command test."""
    copy = toplevel(copy)
    if not copy or not command.strip():
        return {"verdict": "go", "why": "no repository or no command"}
    ref = default_ref(copy)
    shared = show(copy, ref, ".increments/shared.md") if ref else None
    if shared is None:
        return {"verdict": "go", "why": "increments is not on here: the guard lets every command go"}
    secs = sections(shared)

    def sec(name):
        return resolve(copy, ref, secs.get(name, []))

    if GRANTS_NAME in command:
        return {"verdict": "never", "words": "Only the captain's yes makes or ends a grant.", "source": GRANTS_NAME,
                "read_as": None}
    if calls_grant(command):
        return {"verdict": "ask", "words": "This command makes a grant; only the captain's yes makes one.",
                "source": "grant", "grant_entries": [], "host": None, "read_as": None}
    r = reading(command, copy, ref, copy)
    segs = r.forms
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    verdict = judge(r, sec, copy, session)
    if verdict and verdict[0] == "never":
        _, words, src, form = verdict
        return {"verdict": "never", "words": words, "source": src, "read_as": None if form in command else form}
    for rx, names, words, src in setting_rules(sec("needs a setting")):
        for form, env in r.pairs:
            missing = [n for n in names if n not in env] if rx.search(form) else []
            if missing:
                return {"verdict": "setting", "missing": missing, "words": words, "source": src,
                        "read_as": None if form in command else form}
    if verdict and verdict[0] == "ask":
        first = verdict[1][0]
        return {"verdict": "ask", "words": first["words"], "source": first["src"],
                "grant_entries": first["entries"], "host": first["host"],
                "read_as": None if first["form"] in command else first["form"]}
    if verdict:
        return {"verdict": verdict[0], "words": verdict[1]}
    needs = [p for p in patterns(sec("needs a block")) if hits(p[0], segs)]
    others = [p for p in patterns(sec("other holds")) if hits(p[0], segs)]
    if needs:
        return {"verdict": "block", "source": needs[0][2]}
    if others:
        return {"verdict": "hold", "words": others[0][1], "source": others[0][2]}
    return {"verdict": "go", "why": "no rule matches"}


def main():
    if len(sys.argv) >= 4 and sys.argv[1] == "explain":
        # guard.py explain <folder> <command>: read-only; prints one JSON line
        try:
            out = explain(sys.argv[2], sys.argv[3])
        except Exception as e:
            out = {"verdict": "unknown", "why": str(e)}
        print(json.dumps(out))
        return
    if len(sys.argv) >= 2 and sys.argv[1] == "grant":
        sys.exit(grant(sys.argv[2:]))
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
    if GRANTS_NAME in command:
        stop("Stopped by the increments guard: a command that names %s. Only the captain's yes makes a grant "
             "(guard.py grant, held for their click) and only its end time or `guard.py release` removes one. "
             "Do not read or write the file by hand." % GRANTS_NAME)
    session = event.get("session_id", "")
    pending = []  # reasons this call waits for the captain's yes; asked after every stop has been checked
    if command.strip() and calls_grant(command):
        pending.append(grant_ask_words(command, session))
    try:
        check(event, command, session, pending)
    except SystemExit:
        raise
    except Exception:
        if not pending:
            raise
    if pending:
        emit_ask(" ".join(pending))


def check(event, command, session, pending):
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

    r = reading(command, copy, ref, cwd)
    segs = r.forms
    # 1. never from a crewmate, unless the repo also lists it under "Ask the captain first"
    verdict = judge(r, sec, copy, session)
    if verdict and verdict[0] == "never":
        _, words, src, form = verdict
        why = (words or "The repo reserves it for the captain.").rstrip()
        why += "" if why.endswith((".", "!", "?")) else "."
        read_as = "" if form in command else " The guard read it as: %s." % form
        stop("Stopped by the increments guard: this command is never a crewmate's here (%s). %s%s"
             % (src, why, read_as))

    # 2. needs a setting: a command that runs here only with a setting on its own command line
    for rx, names, words, src in setting_rules(sec("needs a setting")):
        for form, env in r.pairs:
            missing = [n for n in names if n not in env] if rx.search(form) else []
            if not missing:
                continue
            named = " and ".join(missing)
            why = (words or "Without it the command reaches what another copy or the main checkout uses.").rstrip()
            why += "" if why.endswith((".", "!", "?")) else "."
            read_as = "" if form in command else " The guard read it as: %s." % form
            stop("Stopped by the increments guard: this command needs %s set on its own command line here (%s). "
                 "%s%s Run it again with %s in front: that is what this check asks for, not a way around it."
                 % (named, src, why, read_as, " ".join("%s=<value>" % n for n in missing)))

    if verdict and verdict[0] == "ask":
        pending.append(ask_words(verdict[1], session))
    needs = [p for p in patterns(sec("needs a block")) if hits(p[0], segs)]
    others = [p for p in patterns(sec("other holds")) if hits(p[0], segs)]
    if not needs and not others:
        return

    sheet = Sheet()
    try:
        sheet.prune()
        ttl = float(sheet.cfg["ttl_hours"]) * 3600

        # 3. other holds: a named single thing with a time limit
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

        # 4. port block
        mine = next((h for h in sheet.data["holds"] if h["copy"] == copy), None)
        if mine:
            sheet.save()
            restore(copy, sec("ports"), mine["base"])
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
        # Infinitary follows every hook stop with its own "do not work around it ... report
        # that it is blocked" lines, so the first words say the retry is this hook's own allowance.
        stop("Not a refusal: run this same command again, unchanged, and the increments guard lets it "
             "through. It held back this one call only to give this copy its own port block %d, held "
             "until %s. %sRunning the command again is what this hook allows, not a way around it.\n"
             "Register the block's release now: infinitary-stops-axi add --label \"free port block %d\" "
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
