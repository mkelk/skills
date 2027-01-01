#!/usr/bin/env python3
"""Read changed files for the bug review and prepare its independent disproof pass."""
import hashlib, json, os, sys, tempfile
from contextlib import contextmanager
from common import blob, ranges
import keys


MARGIN = 10        # lines read above and below a changed function
LOOSE_MARGIN = 20  # lines read around changed lines that no named function holds
CONTEXT_LINES = 150  # longest caller or callee window
CONTEXT_WINDOWS = 12  # most caller and callee windows for one file of one batch
PART_LINES = 300
CHOICE = "bug-search.json"


def merge(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def changed_windows(extents, lines, anchors=()):
    """The line ranges to read for changed lines: each holding function with a margin, else the line with a wider
    margin. Anchors are the places where removed code used to stand."""
    spans = []
    for n in sorted(set(lines) | set(anchors)):
        holding = [e for e in extents if e[0] <= n <= e[1]]
        if holding:
            a, b = min(holding, key=lambda e: e[1] - e[0])
            spans.append([max(1, a - MARGIN), b + MARGIN])
        else:
            spans.append([max(1, n - LOOSE_MARGIN), n + LOOSE_MARGIN])
    return merge(spans)


def cleared_entirely(f):
    """True when the rules clear every changed line. A binary file has no text lines to clear, so it stays in scope
    and is listed as unopened."""
    from common import expand
    if f["binary"]:
        return False
    cleared = set()
    for side, key in (("new", "added"), ("old", "removed")):
        every = {(side, n) for n in expand(f[key])}
        for kept in ("spacing_", "mechanical_", "declaration_"):
            cleared |= {(side, n) for n in expand(f[kept + side])}
        if every - cleared:
            return False
    return True


def bounded(span, line):
    """A window of at most CONTEXT_LINES lines inside span that holds the cited line."""
    start, end = max(1, span[0]), span[1]
    if end - start + 1 > CONTEXT_LINES:
        start = min(max(start, line - CONTEXT_LINES // 2), end - CONTEXT_LINES + 1)
        end = start + CONTEXT_LINES - 1
    return start, end


def context_windows(facts, f, new_lines, old_lines, own):
    """Direct callers and callees of the changed functions, from the uses list of changed names. A caller is the
    function holding a listed use of a changed name; a callee is each changed function of another changed name (in
    any file, overloads included) that is used inside a changed function here. The uses list names no file for a
    name, so every changed definition of that name is a candidate and each window says which file it is in."""
    extents = [e for e in f.get("extents", {}).get("new", []) if any(e[0] <= n <= e[1] for n in new_lines)]
    names = facts.get("changed_names", [])
    mine = {x["name"] for x in names if x["path"] == f["path"]
            and (set(new_lines) & _expand(x["new"]) or set(old_lines) & _expand(x["old"]))}
    uses = facts.get("name_uses", {})
    found = []
    for name in sorted(mine):
        for use in uses.get(name, {}).get("uses", []):
            span = use.get("function") or [use["line"] - MARGIN, use["line"] + MARGIN]
            found.append((use["path"],) + bounded(span, use["line"]) + ("caller of " + name,))
    for x in names:
        if not any(use["path"] == f["path"] and any(a <= use["line"] <= b for a, b in extents)
                   for use in uses.get(x["name"], {}).get("uses", [])):
            continue
        for piece in facts.get("pieces", []):
            if (piece["path"] == x["path"] and piece["range_side"] == "new" and piece["function_range"]
                    and piece["name"].split(" (line")[0] == x["name"]):
                span = piece["function_range"]
                found.append((x["path"],) + bounded(span, span[0]) + ("callee %s in %s" % (x["name"], x["path"]),))
    merged = {}
    for path, start, end, why in found:
        if path == f["path"] and any(a <= start and end <= b for a, b in own):
            continue
        merged.setdefault((path, start, end), [])
        if why not in merged[path, start, end]:
            merged[path, start, end].append(why)
    return [{"path": path, "start": start, "end": end, "why": ", ".join(whys)}
            for (path, start, end), whys in list(merged.items())[:CONTEXT_WINDOWS]]


def _expand(rs):
    return {n for a, b in rs for n in range(a, b + 1)}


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


def context_side(f):
    """The side whose read also prints the callers and callees: the head side, or the base side of a deleted file
    (its callers are still read at the head)."""
    return "old" if f["status"] == "D" else "new"


def plan_chunks(entry, f, side, count):
    """The ordered parts of one read as (file, first line, last line, why); a file of None is the one being read.
    A batch reader gets the changed functions with their margin, then the direct callers and callees, each cut into
    parts of at most 300 lines. A read with no batch takes the whole file."""
    if entry is None or "read" not in entry:
        spans = [(None, a, b, "") for a, b in ([[1, count]] if count else [])]
    else:
        spans = [(None, a, min(b, count), "") for a, b in entry["read"][side] if a <= count]
        if side == context_side(f):
            spans += [(item["path"], item["start"], item["end"], item["why"]) for item in entry.get("context", [])]
    return [(name, start, min(b, start + PART_LINES - 1), why)
            for name, a, b, why in spans for start in range(a, b + 1, PART_LINES)]


def needed_sides(entry, f):
    """The sides a batch reader must finish before the file counts as opened: the head side when the file still
    exists, the base side when the batch assigns removed or changed lines."""
    return [side for side in ("new", "old")
            if (side == "new" and f["status"] != "D") or (side == "old" and f["status"] != "A" and (entry["old"] or f["status"] == "D"))]


def side_source(facts, f, side):
    path = f["old_path"] if side == "old" else f["path"]
    sha = facts["change"]["base" if side == "old" else "head"]
    return sha, blob(facts["repo"], sha, path)


def read_file(work, path, before=False, batch=None, part=1):
    entry = None
    if batch is not None:
        entry = get_batch(work, batch)
        entry = next((f for f in entry["files"] if f["path"] == path), None)
        if entry is None:
            raise ValueError("The file is not in this batch.")
        retry_name = "bug-batch-%d-retry-files.json" % batch
        if os.path.exists(os.path.join(work, retry_name)) and path not in load(work, retry_name):
            raise ValueError("The rerun may open only files missed by the first reader.")
    facts = load(work, "facts.json")
    f = next((f for f in facts["files"] if f["path"] == path), None)
    if f is None or f["binary"]:
        raise ValueError("The changed file is missing or binary; it cannot be read as text.")
    side = "old" if before or f["status"] == "D" else "new"
    sha, lines = side_source(facts, f, side)
    if lines is None:
        raise ValueError("The file cannot be read at the recorded commit.")
    chunks = plan_chunks(entry, f, side, len(lines))
    total = len(chunks)
    if not 1 <= part <= max(1, total):
        raise ValueError("Part must be between 1 and %d." % max(1, total))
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
        if chunks:
            name, start, end, why = chunks[part - 1]
            text = lines if name is None else blob(facts["repo"], facts["change"]["head"], name)
            if text is None:
                raise ValueError("%s cannot be read at the recorded commit; the part was not counted." % name)
            name = name or (f["old_path"] if side == "old" else path)
            hits = {x["line"] for x in keys.scan(name, dict(enumerate(text, 1)))}
            print("== %s lines %d-%d%s ==" % (name, start, min(end, len(text)), " (%s)" % why if why else ""))
            for number in range(start, min(end, len(text)) + 1):
                line = text[number - 1]
                shown = keys.hide(name, line)
                print("%d: %s" % (number, keys.HIDDEN if number in hits and shown == line else shown))
        else:
            print("This batch assigns no part of this file on this side.")
        print("Part %d of %d; %d parts remain." % (part, total, max(0, total - part)))
        sys.stdout.flush()
        parts[key] = max(parts.get(key, 0), part if chunks else 0)
        save(work, parts_name, parts)
    # A broken output pipe must not count as a file the reviewer received.
    if part != max(1, total):
        return
    if entry is None:
        if not before or f["status"] == "D":
            record_read(work, path, sha, batch)
        return
    for other in needed_sides(entry, f):
        if other == side:
            continue
        other_sha, other_lines = side_source(facts, f, other)
        if other_lines is None:
            return
        other_total = len(plan_chunks(entry, f, other, len(other_lines)))
        if parts.get(json.dumps([batch, path, other, other_sha]), 0) < other_total:
            return
    if side in needed_sides(entry, f):
        record_read(work, path, facts["change"]["base" if f["status"] == "D" else "head"], batch)


def choice(work):
    """True or False as the person chose the bug search for this report, None before anyone chose."""
    try:
        value = load(work, CHOICE)
    except FileNotFoundError:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("wanted"), bool):
        raise ValueError("%s must say whether the bug search is wanted; run choose <work folder> yes or no." % CHOICE)
    return value["wanted"]


def prices(count):
    """Rough USD (without, with) the bug search for a change of `count` batches, at list prices on trial runs. The
    readings cost about the same for any larger change; each further batch adds less once a change has many."""
    without = min(0.8 + 0.4 * count, 3.2)
    return without, without + 1.6 * min(count, 10) + 1.0 * max(0, count - 10)


def choose(work, value=None):
    """Record the choice when a value is given, then say what stands. With none chosen, say what each would cost."""
    if value is not None:
        save(work, CHOICE, {"wanted": value == "yes"})
    wanted = choice(work)
    if wanted is None:
        count = len(plan_batches(load(work, "facts.json"))[0])
        without, searched = prices(count)
        print("Bug search: not chosen yet. Rough prices for this change: about USD %.1f without the bug search, about "
              "USD %.1f with it (%d batch%s of a separate search for likely bugs). Ask the person once which they "
              "want, giving both prices, and record the answer with bug_review.py choose <work folder> yes|no before "
              "any reader starts. A run that cannot ask must be told --bug-search yes or no: stop here and say so."
              % (without, searched, count, "" if count == 1 else "es"))
    else:
        print("Bug search: %s for this report." % ("on" if wanted else "left out by choice"))


def batches(work):
    if choice(work) is not True:
        raise ValueError("This report has no yes to the bug search. Ask the person if nobody has; if they want it, "
                         "run choose <work folder> yes first.")
    facts = load(work, "facts.json")
    if os.path.exists(os.path.join(work, "bug-batches.json")):
        # Planned again it would disown the reads and findings already recorded against it.
        listing = load(work, "bug-batches.json")
        if (listing["base"], listing["head"]) != (facts["change"]["base"], facts["change"]["head"]):
            raise ValueError("The batch list belongs to a different change.")
        return listing["batches"]
    out, riskiest = plan_batches(facts)
    save(work, "bug-batches.json", {"base": facts["change"]["base"], "head": facts["change"]["head"],
                                    "riskiest": riskiest, "batches": out})
    return out


def plan_batches(facts):
    """(the batches, the riskiest one's id) for the change, written nowhere."""
    files = [f for f in facts["files"] if f["bucket"] in ("backend", "frontend") and not cleared_entirely(f)]
    by_path = {f["path"]: f for f in facts["files"]}
    files.sort(key=lambda f: (-bool(f.get("areas")), -(f["added_n"] + f["removed_n"]), f["path"]))
    out, current, size, segment = [], [], 0, []
    def entry(f, segment):
        item = {"path": f["path"], "old": ranges(n for side, n in segment if side == "old"),
                "new": ranges(n for side, n in segment if side == "new"), "changed_lines": len(segment)}
        old_lines = [n for side, n in segment if side == "old"]
        new_lines = [n for side, n in segment if side == "new"]
        # A removal leaves no new line, so the code around where it stood is read on the new side.
        anchors = [max(1, c) for a, b, c, d in f["hunks"] if not d and any(a <= n < a + b for n in old_lines)]
        extents = f.get("extents", {"new": [], "old": []})
        own = changed_windows(extents["new"], new_lines, anchors) if f["status"] != "D" else []
        item["read"] = {"new": own, "old": changed_windows(extents["old"], old_lines) if f["status"] != "A" else []}
        item["context"] = context_windows(facts, f, new_lines, old_lines, own)
        return item

    def flush():
        nonlocal current, size, segment
        if segment:
            current.append(entry(f, segment))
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
        current.append(entry(f, segment))
        size += len(segment)
        segment = []
    if current:
        out.append({"files": current, "changed_lines": size})
    for number, batch in enumerate(out, 1):
        batch["id"] = number
        batch["risk_lines"] = sum(item["changed_lines"] for item in batch["files"] if by_path[item["path"]].get("areas"))
    riskiest = max(out, key=lambda b: (b["risk_lines"], -b["id"]))["id"] if out else None
    return out, riskiest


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


MODELS = "bug-batch-models.json"


def record_model(work, batch, model, retry=False):
    get_batch(work, batch)
    model = model.strip() if isinstance(model, str) else ""
    if not model or len(model) > 80:
        raise ValueError("Name the model that read the batch, in at most 80 characters.")
    with read_lock(work):
        try:
            models = load(work, MODELS)
        except FileNotFoundError:
            models = {}
        models.setdefault(str(batch), {})["retry" if retry else "first"] = model
        save(work, MODELS, models)
    print("Batch %d %sread by %s." % (batch, "rerun " if retry else "", model))


def unrecorded_models(work):
    try:
        models = load(work, MODELS)
    except FileNotFoundError:
        models = {}
    missing = []
    for batch in load(work, "bug-batches.json")["batches"]:
        number = batch["id"]
        have = models.get(str(number), {})
        if "first" not in have or (os.path.exists(os.path.join(work, "bug-batch-%d-retry-files.json" % number))
                                   and "retry" not in have):
            missing.append(number)
    return missing


def finish(work):
    missing = unrecorded_models(work)
    if missing:
        raise ValueError("Batch %s has no recorded model; run model <work folder> <batch id> <model name> "
                         "(add retry for a rerun)." % ", ".join(map(str, missing)))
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


DISPROOF = "bug-disproof.json"
DISPROOF_RETRY = "bug-disproof-retry.json"
VERDICTS = ("confirmed", "not_confirmed", "wrong")


def validate_disproof(findings, value):
    """(checks by stripped id, None), or (None, why not): one check for each finding, each with the finding's own
    stamp. The command and the report both judge a disproof file with this."""
    if not isinstance(value, dict) or not isinstance(value.get("checks"), list):
        return None, "bug-disproof.json needs a checks list"
    checks = {}
    for number, item in enumerate(value["checks"], 1):
        if not isinstance(item, dict) or set(item) != {"id", "stamp", "verdict", "reason"}:
            return None, "check %d must hold exactly id, stamp, verdict and reason" % number
        ident = item["id"].strip() if isinstance(item["id"], str) else ""
        if not ident or ident in checks:
            return None, "check %d has a missing or duplicate id" % number
        if item["verdict"] not in VERDICTS:
            return None, "check %s needs a verdict of confirmed, not_confirmed or wrong" % ident
        if not isinstance(item["reason"], str) or not item["reason"].strip() or len(item["reason"]) > 400:
            return None, "check %s needs a reason of 1 to 400 characters" % ident
        checks[ident] = item
    ids = [f["id"].strip() if isinstance(f.get("id"), str) else f.get("id") for f in findings]
    if len(set(ids)) != len(ids):
        return None, "finding %s appears more than once in the review" % sorted({i for i in ids if ids.count(i) > 1}, key=str)[0]
    if set(checks) - set(ids):
        return None, "check %s names a finding that is not in the review" % sorted(set(checks) - set(ids))[0]
    if set(ids) - set(checks):
        return None, "finding %s has no check" % sorted(set(ids) - set(checks), key=str)[0]
    for finding in findings:
        ident = finding["id"].strip()
        if checks[ident]["stamp"] != stamp(finding):
            return None, "check %s does not carry its finding's stamp: the finding changed after disproof" % ident
    return checks, None


def disproof_result(work):
    """(parsed file, None) when bug-disproof.json is usable, else (None, why not); the file is read once."""
    try:
        findings = load(work, "bug-review.json")["findings"]
    except (OSError, ValueError, KeyError) as e:
        return None, "bug-review.json cannot be read (%s)" % e
    try:
        value = load(work, DISPROOF)
    except FileNotFoundError:
        return None, "bug-disproof.json is missing"
    except (OSError, ValueError) as e:
        return None, "bug-disproof.json cannot be read (%s)" % e
    why = validate_disproof(findings, value)[1]
    return (None, why) if why else (value, None)


def disproof_problem(work):
    return disproof_result(work)[1]


def disproof_retried(work):
    return os.path.exists(os.path.join(work, DISPROOF_RETRY))


def disproof_check(work):
    problem = disproof_problem(work)
    if problem:
        raise ValueError("The disproof file is refused: %s.%s" % (
            problem, " The one retry is already used." if disproof_retried(work) else " Run disproof-retry once."))
    print("The disproof file holds one valid check for each finding.")


def disproof_retry(work):
    problem = disproof_problem(work)
    if problem is None:
        raise ValueError("The disproof file is valid; there is nothing to retry.")
    if disproof_retried(work):
        raise ValueError("The disproof pass has already had its one retry.")
    first = os.path.join(work, DISPROOF)
    if os.path.exists(first):
        os.replace(first, os.path.join(work, "bug-disproof-first.json"))
    save(work, DISPROOF_RETRY, {"reason": problem})
    print("Start one fresh disproof reader again; it must write %s. Refused because: %s." % (DISPROOF, problem))


def main():
    args = sys.argv[1:]
    try:
        if len(args) in (3, 4, 5) and args[0] in ("read", "read-before"):
            read_file(args[1], args[2], before=args[0] == "read-before",
                      batch=int(args[3]) if len(args) >= 4 and args[3] != "-" else None,
                      part=int(args[4]) if len(args) == 5 else 1)
        elif len(args) in (2, 3) and args[0] == "choose" and args[2:] in ([], ["yes"], ["no"]):
            choose(args[1], args[2] if len(args) == 3 else None)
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
        elif len(args) in (4, 5) and args[0] == "model":
            record_model(args[1], int(args[2]), args[3], retry=len(args) == 5 and args[4] == "retry")
        elif len(args) == 2 and args[0] == "disproof-check":
            disproof_check(args[1])
        elif len(args) == 2 and args[0] == "disproof-retry":
            disproof_retry(args[1])
        else:
            raise ValueError("Use choose, batches, read, read-before, missed, retry, done, model, finish, prepare, "
                             "disproof-check or disproof-retry with a work folder.")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise SystemExit("Bug review: %s" % e)


if __name__ == "__main__":
    main()
