"""Whole-word uses of changed names at the change's head."""
import re
import subprocess

from common import bucket, expand
from scan import CODE
import languages


def grep_lines(command, head, patterns):
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    # git reads every pattern before it searches, so writing first cannot block on a full output pipe.
    process.stdin.write((patterns + "\n").encode("utf-8"))
    process.stdin.close()
    buffer = b""
    try:
        while True:
            block = process.stdout.read1(65536)
            if not block:
                break
            buffer += block
            while True:
                path_end = buffer.find(b"\0")
                line_end = buffer.find(b"\0", path_end + 1) if path_end >= 0 else -1
                text_end = buffer.find(b"\n", line_end + 1) if line_end >= 0 else -1
                if text_end < 0:
                    break
                path = buffer[:path_end].decode("utf-8", "replace").removeprefix(head + ":")
                number = int(buffer[path_end + 1:line_end])
                line = buffer[line_end + 1:text_end].decode("utf-8", "replace")
                buffer = buffer[text_end + 1:]
                yield path, number, line
        if buffer:
            raise ValueError("Git returned an incomplete source search result.")
        if process.wait() not in (0, 1):
            raise ValueError("Git could not search the change's source files.")
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.terminate()
            process.wait()


# Bytes of escaped names in one pattern: git refuses a regular expression that compiles much larger.
PATTERN_ROOM = 16000
# A word to git's own -w: ASCII letters, digits and the underscore.
WORD = "0-9A-Za-z_"


def escaped(name):
    return re.sub(r"([.^$*+?()\[{|\\])", r"\\\1", name)


def room(name):
    return len(escaped(name).encode("utf-8")) + 1


def groups(names):
    """The names in order, in as few groups as one pattern each can hold."""
    group, size = [], 0
    for name in names:
        if group and size + room(name) > PATTERN_ROOM:
            yield group
            group, size = [], 0
        group.append(name)
        size += room(name)
    if group:
        yield group


def word_lines(repo, head, names):
    """(path, line number, line) for every line at head that holds one of the names as a whole word. One joined
    pattern, because git grep with many fixed strings and -w took minutes on a large change."""
    base = ["git", "-C", repo, "grep", "--no-color", "-I", "-n", "-z"]
    # git exits 128 where it was built without Perl patterns.
    perl = subprocess.run(["git", "-C", repo, "grep", "-q", "-P", "-e", "x", head, "--"],
                          capture_output=True).returncode in (0, 1)
    for group in groups(names):
        joined = "|".join(map(escaped, group))
        pattern = ("(?<![%s])(?:%s)(?![%s])" if perl else "(^|[^%s])(%s)($|[^%s])") % (WORD, joined, WORD)
        # Read from standard input: one argument may not be as long as a thousand names.
        command = base + ["-P" if perl else "-E", "-f", "-", head, "--"]
        yield from grep_lines(command, head, pattern)


def search(repo, head, rules, files, names):
    wanted = sorted(set(names))
    found = {name: {"count": 0, "uses": []} for name in wanted}
    if not wanted:
        return found
    changed = {f["path"]: expand(f["added"]) for f in files}
    lang = languages.Languages(rules["add_ons"])
    for chunk in groups(wanted):
        pattern = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in chunk) + r")\b")
        for path, number, line in word_lines(repo, head, chunk):
            if bucket(rules, path) not in ("backend", "frontend") or not re.search(CODE, path):
                continue
            if number in changed.get(path, set()):
                continue
            for name in set(pattern.findall(line)):
                declaration = re.search(r"\b(?:class|record|interface|enum|function)\s+" + re.escape(name) + r"\b", line)
                property_declaration = path.lower().endswith(".cs") and re.match(
                    r"^\s*(?:(?:public|private|protected|internal|static|virtual|override|required)\s+)+"
                    r"[\w.<>,?\[\]]+\s+" + re.escape(name) + r"\s*(?:\{|$)", line)
                if declaration or property_declaration or lang.declared(line) == name:
                    continue
                count = len(re.findall(r"\b" + re.escape(name) + r"\b", line))
                item = found[name]
                item["count"] += count
                if len(item["uses"]) < 5:
                    item["uses"].append({"path": path, "line": number})
    for name, item in found.items():
        if len(name) < 4 or item["count"] > 30:
            item["uses"] = []
    return found
