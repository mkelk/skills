"""Whole-word uses of changed names at the change's head."""
import re
import subprocess

from common import bucket, expand
from scan import CODE
import languages


def grep_lines(command, head):
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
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


def search(repo, head, rules, files, names):
    wanted = sorted(set(names))
    found = {name: {"count": 0, "uses": []} for name in wanted}
    if not wanted:
        return found
    changed = {f["path"]: expand(f["added"]) for f in files}
    lang = languages.Languages(rules["add_ons"])
    for start in range(0, len(wanted), 100):
        chunk = wanted[start:start + 100]
        cmd = ["git", "-C", repo, "grep", "--no-color", "-I", "-n", "-z", "-F", "-w"]
        for name in chunk:
            cmd.extend(("-e", name))
        cmd.extend((head, "--"))
        pattern = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in chunk) + r")\b")
        for path, number, line in grep_lines(cmd, head):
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
