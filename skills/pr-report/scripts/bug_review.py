#!/usr/bin/env python3
"""Read changed files for the bug review and prepare its independent disproof pass."""
import hashlib, json, os, sys, tempfile
from contextlib import contextmanager
from common import blob, expand, ranges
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


def record_read(work, path, sha, batch=None):
    with read_lock(work):
        names = ["bug-reads.json"]
        if batch is not None:
            names.append("bug-batch-%d-reads.json" % batch)
        for destination in names:
            try:
                reads = load(work, destination)
            except FileNotFoundError:
                reads = {}
            reads[path] = sha
            fd, name = tempfile.mkstemp(prefix=".bug-reads-", dir=work, text=True)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(reads, f, indent=2, ensure_ascii=False)
                    f.write("\n")
                os.replace(name, os.path.join(work, destination))
            finally:
                if os.path.exists(name):
                    os.unlink(name)


def stamp(finding):
    return hashlib.sha256(json.dumps(finding, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_file(work, path, before=False, batch=None):
    if batch is not None:
        entry = get_batch(work, batch)
        if path not in [f["path"] for f in entry["files"]]:
            raise ValueError("The file is not in this batch.")
        retry_name = "bug-batch-%d-retry-files.json" % batch
        if os.path.exists(os.path.join(work, retry_name)) and path not in load(work, retry_name):
            raise ValueError("The rerun may open only files missed by the first reader.")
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
        record_read(work, path, sha, batch)


def batches(work, limit=None):
    if os.path.exists(os.path.join(work, "bug-batches.json")):
        raise ValueError("The batch list already exists; start a new review in a new work folder.")
    facts = load(work, "facts.json")
    files = [f for f in facts["files"] if f["bucket"] in ("backend", "frontend")]
    files.sort(key=lambda f: (-bool(f.get("areas")), -(f["added_n"] + f["removed_n"]), f["path"]))
    out, current, size = [], [], 0
    for f in files:
        changed = [("old", n) for n in sorted(expand(f["removed"]))] + [("new", n) for n in sorted(expand(f["added"]))]
        remaining = len(changed)
        offset = 0
        while remaining or (not offset and not remaining):
            if current and (len(current) == 20 or size == 1500):
                out.append({"files": current, "changed_lines": size})
                current, size = [], 0
            take = min(remaining, 1500 - size)
            segment = changed[offset:offset + take]
            current.append({"path": f["path"], "old": ranges(n for side, n in segment if side == "old"),
                            "new": ranges(n for side, n in segment if side == "new"), "changed_lines": take})
            size += take
            remaining -= take
            offset += take
            if not remaining:
                break
    if current:
        out.append({"files": current, "changed_lines": size})
    for number, entry in enumerate(out, 1):
        entry["id"] = number
        entry["selected"] = limit is None or number <= limit
    save(work, "bug-batches.json", {"base": facts["change"]["base"], "head": facts["change"]["head"], "batches": out})
    return out


def get_batch(work, batch):
    listing = load(work, "bug-batches.json")
    facts = load(work, "facts.json")
    if (listing["base"], listing["head"]) != (facts["change"]["base"], facts["change"]["head"]):
        raise ValueError("The batch list belongs to a different change.")
    entry = next((b for b in listing["batches"] if b["id"] == batch), None)
    if entry is None or not entry["selected"]:
        raise ValueError("The selected batch does not exist.")
    return entry


def missing_batch_files(work, batch):
    entry = get_batch(work, batch)
    facts = load(work, "facts.json")
    files = {f["path"]: f for f in facts["files"]}
    try:
        reads = load(work, "bug-batch-%d-reads.json" % batch)
    except FileNotFoundError:
        reads = {}
    return [item["path"] for item in entry["files"]
            if reads.get(item["path"]) != facts["change"]["base" if files[item["path"]]["status"] == "D" else "head"]]


def done(work, batch):
    missing = missing_batch_files(work, batch)
    if missing:
        raise ValueError("Batch %d has unopened files: %s" % (batch, ", ".join(missing)))
    print("Batch %d: every file was recorded opened." % batch)


def retry(work, batch):
    missing = missing_batch_files(work, batch)
    name = "bug-batch-%d-retry-files.json" % batch
    if os.path.exists(os.path.join(work, name)):
        raise ValueError("The missed files have already been sent for their one rerun.")
    if not missing:
        raise ValueError("This batch has no missed files.")
    save(work, name, missing)
    print("\n".join(missing))


def unfinished_files(work):
    listing = load(work, "bug-batches.json")
    missing = set()
    for batch in listing["batches"]:
        if batch["selected"]:
            missing.update(missing_batch_files(work, batch["id"]))
        else:
            missing.update(f["path"] for f in batch["files"])
    return sorted(missing)


def finish(work):
    listing = load(work, "bug-batches.json")
    findings = []
    for batch in listing["batches"]:
        if not batch["selected"]:
            continue
        number = batch["id"]
        missing = missing_batch_files(work, number)
        retry_name = "bug-batch-%d-retry-files.json" % number
        attempted_retry = os.path.exists(os.path.join(work, retry_name))
        if missing and not attempted_retry:
            raise ValueError("Batch %d needs its one rerun before the review can finish." % number)
        sources = [("bug-batch-%d.json" % number, {f["path"] for f in batch["files"]})]
        if attempted_retry:
            sources.append(("bug-batch-%d-retry.json" % number, set(load(work, retry_name))))
        for run, (name, allowed) in enumerate(sources, 1):
            value = load(work, name)
            if not isinstance(value.get("findings"), list):
                raise ValueError("%s needs a findings list." % name)
            for finding in value["findings"]:
                if finding.get("path") not in allowed or not isinstance(finding.get("id"), str):
                    raise ValueError("%s has a finding without a batch file or id." % name)
                findings.append(dict(finding, id="B%d-%d-%s" % (number, run, finding["id"])))
    save(work, "bug-review.json", {"findings": findings})
    print("Combined %d findings; %d files remain unread." % (len(findings), len(unfinished_files(work))))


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
    args = sys.argv[1:]
    try:
        if len(args) in (3, 4) and args[0] in ("read", "read-before"):
            read_file(args[1], args[2], before=args[0] == "read-before", batch=int(args[3]) if len(args) == 4 else None)
        elif len(args) in (2, 3) and args[0] == "batches":
            limit = int(args[2]) if len(args) == 3 else None
            if limit is not None and limit < 1:
                raise ValueError("The batch limit must be positive.")
            planned = batches(args[1], limit)
            print("Planned %d batches; %d selected." % (len(planned), sum(b["selected"] for b in planned)))
        elif len(args) == 3 and args[0] == "done":
            done(args[1], int(args[2]))
        elif len(args) == 3 and args[0] == "missed":
            print("\n".join(missing_batch_files(args[1], int(args[2]))))
        elif len(args) == 3 and args[0] == "retry":
            retry(args[1], int(args[2]))
        elif len(args) == 2 and args[0] == "finish":
            finish(args[1])
        elif len(args) == 2 and args[0] == "prepare":
            prepare(args[1])
        else:
            raise ValueError("Use batches, read, read-before, missed, retry, done, finish or prepare with a work folder.")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise SystemExit("Bug review: %s" % e)


if __name__ == "__main__":
    main()
