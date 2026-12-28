#!/usr/bin/env python3
"""Read changed files for the bug review and prepare its independent disproof pass."""
import hashlib, json, os, sys, tempfile
from contextlib import contextmanager
from common import blob, ranges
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


def read_file(work, path, before=False, batch=None, part=1):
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
    total = max(1, (len(rendered) + 299) // 300)
    if not 1 <= part <= total:
        raise ValueError("Part must be between 1 and %d." % total)
    key = json.dumps([batch, path, side, sha])
    parts_name = "bug-read-parts.json"
    with read_lock(work):
        try:
            parts = load(work, parts_name)
        except FileNotFoundError:
            parts = {}
        next_part = parts.get(key, 0) + 1
        if part > next_part:
            raise ValueError("Read part %d next." % next_part)
        start = (part - 1) * 300
        for number, line in enumerate(rendered[start:start + 300], start + 1):
            print("%d: %s" % (number, line))
        print("Part %d of %d; %d parts remain." % (part, total, total - part))
        sys.stdout.flush()
        parts[key] = max(parts.get(key, 0), part)
        save(work, parts_name, parts)
    # A broken output pipe must not count as a file the reviewer received.
    if part == total and (not before or f["status"] == "D"):
        record_read(work, path, sha, batch)


def batches(work):
    if os.path.exists(os.path.join(work, "bug-batches.json")):
        raise ValueError("The batch list already exists; start a new review in a new work folder.")
    facts = load(work, "facts.json")
    files = [f for f in facts["files"] if f["bucket"] in ("backend", "frontend")]
    files.sort(key=lambda f: (-bool(f.get("areas")), -(f["added_n"] + f["removed_n"]), f["path"]))
    out, current, size, segment = [], [], 0, []
    def flush():
        nonlocal current, size, segment
        if segment:
            current.append({"path": f["path"], "old": ranges(n for side, n in segment if side == "old"),
                            "new": ranges(n for side, n in segment if side == "new"), "changed_lines": len(segment)})
            size += len(segment)
        if current:
            out.append({"files": current, "changed_lines": size})
        current, size, segment = [], 0, []
    for f in files:
        if current and (len(current) == 20 or size == 1500):
            flush()
        hunks = [[("old", n) for n in range(a, a + b)] + [("new", n) for n in range(c, c + d)]
                 for a, b, c, d in f["hunks"]] or [[]]
        for hunk in hunks:
            while hunk:
                if (current and len(current) == 20) or size + len(segment) == 1500:
                    flush()
                room = 1500 - size - len(segment)
                if len(hunk) <= 1500 and len(hunk) > room and (current or segment):
                    flush()
                    continue
                segment.extend(hunk[:room])
                hunk = hunk[room:]
        current.append({"path": f["path"], "old": ranges(n for side, n in segment if side == "old"),
                        "new": ranges(n for side, n in segment if side == "new"), "changed_lines": len(segment)})
        size += len(segment)
        segment = []
    if current:
        out.append({"files": current, "changed_lines": size})
    for number, entry in enumerate(out, 1):
        entry["id"] = number
    save(work, "bug-batches.json", {"base": facts["change"]["base"], "head": facts["change"]["head"], "batches": out})
    return out


def get_batch(work, batch):
    listing = load(work, "bug-batches.json")
    facts = load(work, "facts.json")
    if (listing["base"], listing["head"]) != (facts["change"]["base"], facts["change"]["head"]):
        raise ValueError("The batch list belongs to a different change.")
    entry = next((b for b in listing["batches"] if b["id"] == batch), None)
    if entry is None:
        raise ValueError("The batch does not exist.")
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


def batch_findings(work, name, allowed):
    try:
        value = load(work, name)
    except (OSError, ValueError) as e:
        raise ValueError("%s cannot be read: %s" % (name, e)) from e
    if not isinstance(value, dict) or not isinstance(value.get("findings"), list):
        raise ValueError("%s needs a findings list" % name)
    facts = load(work, "facts.json")
    files = {f["path"]: f for f in facts["files"]}
    ids = set()
    prefix = "B%s-%s-" % (name.split("-")[2].split(".")[0], "2" if "-retry." in name else "1")
    for number, finding in enumerate(value["findings"], 1):
        if not isinstance(finding, dict):
            raise ValueError("%s: finding %d must be an object" % (name, number))
        ident = finding.get("id")
        label = ident.strip() if isinstance(ident, str) and ident.strip() else str(number)
        where = "%s: finding %s" % (name, label)
        extra = set(finding) - {"id", "path", "side", "start", "end", "function", "what_goes_wrong", "seriousness"}
        if extra:
            raise ValueError("%s has keys this report does not take: %s" % (where, ", ".join(sorted(extra))))
        if not isinstance(ident, str) or not ident.strip():
            raise ValueError("%s id must be a sentence" % where)
        if len(prefix + ident.strip()) > 40:
            raise ValueError("%s id is longer than 40 characters after its batch prefix" % where)
        if ident.strip() in ids:
            raise ValueError("%s has a duplicate id" % where)
        path, side = finding.get("path"), finding.get("side", "new")
        if not isinstance(path, str) or path not in allowed:
            raise ValueError("%s path must name a file in this batch" % where)
        if side not in ("old", "new") or type(finding.get("start")) is not int or type(finding.get("end")) is not int:
            raise ValueError("%s needs a valid side and line range" % where)
        if type(finding.get("seriousness")) is not int or finding["seriousness"] not in (1, 2, 3):
            raise ValueError("%s: seriousness must be 1, 2 or 3" % where)
        for key, limit in (("function", 160), ("what_goes_wrong", 600)):
            if not isinstance(finding.get(key), str) or not finding[key].strip():
                raise ValueError("%s %s must be a sentence" % (where, key))
            if len(finding[key]) > limit:
                raise ValueError("%s %s is longer than %d characters" % (where, key, limit))
        sha = facts["change"]["base" if side == "old" else "head"]
        actual = files[path]["old_path"] if side == "old" else path
        source = blob(facts["repo"], sha, actual)
        if source is None or not 1 <= finding["start"] <= finding["end"] <= len(source):
            raise ValueError("%s points at %s lines %s-%s, which do not exist" %
                             (where, actual, finding["start"], finding["end"]))
        ids.add(ident.strip())
    return value["findings"]


def batch_runs(work, batch):
    entry = get_batch(work, batch)
    allowed = {f["path"] for f in entry["files"]}
    def read_findings(name, paths):
        try:
            return batch_findings(work, name, paths), None
        except ValueError as e:
            return None, str(e)
    first, first_error = read_findings("bug-batch-%d.json" % batch, allowed)
    retry_name = "bug-batch-%d-retry-files.json" % batch
    retried = os.path.exists(os.path.join(work, retry_name))
    retry_files = set(load(work, retry_name)) if retried else set()
    second, second_error = read_findings("bug-batch-%d-retry.json" % batch, retry_files) if retried else (None, None)
    return allowed, first, retried, retry_files, second, first_error, second_error


def done(work, batch):
    _, _, retried, _, _, first_error, second_error = batch_runs(work, batch)
    error = second_error if retried else first_error
    name = "bug-batch-%d%s.json" % (batch, "-retry" if retried else "")
    if error and not os.path.exists(os.path.join(work, name)):
        raise ValueError("Batch %d has no findings file; %s" %
                         (batch, "the rerun remains incomplete" if retried else "run retry"))
    if error:
        raise ValueError(error)
    missing = unfinished_batch(work, batch)
    if missing:
        raise ValueError("Batch %d has unopened or unfinished files: %s" % (batch, ", ".join(sorted(missing))))
    print("Batch %d: every file was recorded opened and findings were handed in." % batch)


def retry(work, batch):
    allowed, first, retried, _, _, _, _ = batch_runs(work, batch)
    if retried:
        raise ValueError("The missed files have already been sent for their one rerun.")
    missing = set(missing_batch_files(work, batch)) if first is not None else allowed
    if not missing:
        raise ValueError("This batch has no missed files.")
    with read_lock(work):
        if first is None:
            save(work, "bug-batch-%d-reads.json" % batch, {})
        try:
            parts = load(work, "bug-read-parts.json")
        except FileNotFoundError:
            parts = {}
        parts = {key: value for key, value in parts.items()
                 if not (json.loads(key)[0] == batch and json.loads(key)[1] in missing)}
        save(work, "bug-read-parts.json", parts)
        save(work, "bug-batch-%d-retry-files.json" % batch, sorted(missing))
    print("\n".join(sorted(missing)))


def unfinished_batch(work, number):
    allowed, first, retried, retry_files, second, _, _ = batch_runs(work, number)
    missing = set(missing_batch_files(work, number))
    if first is None and not retried:
        missing |= allowed
    if retried and second is None:
        missing |= retry_files
    return missing


def unfinished_files(work):
    return sorted({path for batch in load(work, "bug-batches.json")["batches"]
                   for path in unfinished_batch(work, batch["id"])})


def finish(work):
    findings = []
    for batch in load(work, "bug-batches.json")["batches"]:
        number = batch["id"]
        _, first, retried, _, second, _, second_error = batch_runs(work, number)
        if retried and second_error:
            print(second_error)
        if unfinished_batch(work, number) and not retried:
            raise ValueError("Batch %d needs its one rerun before the review can finish." % number)
        for run, source in enumerate((first, second), 1):
            for finding in source or []:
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
        if len(args) in (3, 4, 5) and args[0] in ("read", "read-before"):
            read_file(args[1], args[2], before=args[0] == "read-before",
                      batch=int(args[3]) if len(args) >= 4 and args[3] != "-" else None,
                      part=int(args[4]) if len(args) == 5 else 1)
        elif len(args) == 2 and args[0] == "batches":
            planned = batches(args[1])
            print("Planned %d batches." % len(planned))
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
