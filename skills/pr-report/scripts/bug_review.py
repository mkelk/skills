#!/usr/bin/env python3
"""Read changed files for the bug review and prepare its independent disproof pass."""
import hashlib, json, os, sys, tempfile
from contextlib import contextmanager
from common import blob
import keys


def load(work, name):
    with open(os.path.join(work, name), encoding="utf-8") as f:
        return json.load(f)


def save(work, name, data):
    with open(os.path.join(work, name), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


@contextmanager
def read_lock(work):
    with open(os.path.join(work, "bug-reads.lock"), "a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            if not lock.read(1):
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def record_read(work, path, sha):
    with read_lock(work):
        try:
            reads = load(work, "bug-reads.json")
        except FileNotFoundError:
            reads = {}
        reads[path] = sha
        fd, name = tempfile.mkstemp(prefix=".bug-reads-", dir=work, text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(reads, f, indent=2, ensure_ascii=False)
                f.write("\n")
            os.replace(name, os.path.join(work, "bug-reads.json"))
        finally:
            if os.path.exists(name):
                os.unlink(name)


def stamp(finding):
    return hashlib.sha256(json.dumps(finding, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_file(work, path, before=False):
    facts = load(work, "facts.json")
    f = next((f for f in facts["files"] if f["path"] == path), None)
    if f is None or f["binary"]:
        raise ValueError("The changed file is missing or binary; it cannot be read as text.")
    side = "old" if before or f["status"] == "D" else "new"
    source = f["old_path"] if side == "old" else path
    sha = facts["change"]["base" if side == "old" else "head"]
    lines = blob(facts["repo"], sha, source)
    if lines is None:
        raise ValueError("The file cannot be read at the recorded commit.")
    hits = {x["line"] for x in keys.scan(source, dict(enumerate(lines, 1)))}
    rendered = [keys.hide(source, line) for line in lines]
    rendered = [keys.HIDDEN if n in hits and rendered[n-1] == line else rendered[n-1]
                for n, line in enumerate(lines, 1)]
    for number, line in enumerate(rendered, 1):
        print("%d: %s" % (number, line))
    sys.stdout.flush()
    # A broken output pipe must not count as a file the reviewer received.
    if not before or f["status"] == "D":
        record_read(work, path, sha)


def prepare(work):
    review = load(work, "bug-review.json")
    findings = review["findings"]
    if not isinstance(findings, list):
        raise ValueError("findings must be a list")
    change = load(work, "facts.json")["change"]
    save(work, "bug-disproof-input.json", {"base": change["base"], "head": change["head"],
                                            "findings": [dict(f, stamp=stamp(f)) for f in findings]})
    print("Prepared %d findings for an independent disproof pass." % len(findings))


def main():
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in ("read", "read-before", "prepare"):
        raise SystemExit("Use bug_review.py read or read-before <work folder> <changed path>, or prepare <work folder>.")
    try:
        if sys.argv[1] in ("read", "read-before") and len(sys.argv) == 4:
            read_file(sys.argv[2], sys.argv[3], before=sys.argv[1] == "read-before")
        elif sys.argv[1] == "prepare" and len(sys.argv) == 3:
            prepare(sys.argv[2])
        else:
            raise ValueError("Wrong number of arguments.")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise SystemExit("Bug review: %s" % e)


if __name__ == "__main__":
    main()
