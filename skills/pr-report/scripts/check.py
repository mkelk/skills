#!/usr/bin/env python3
"""Puts Claude's judgement together with the measured facts and refuses anything that does not hold.

The facts are measured again from the repository here, so nothing edited in the work folder can change them.
Judgement may only move lines to closer reading or raise a radar level.

usage: check.py <work folder with facts.json and judgement.json>
"""
import difflib, hashlib, json, os, re, sys, tempfile
from common import git, blob, expand, ranges, bucket
from facts import measure, changed_files
import hosts, keys, setupfile, bug_review

LEVELS = ["low", "medium", "high"]
GENERAL = {"reach": "Reach", "behaviour": "Behaviour", "undo": "Undo", "proof": "Proof", "newness": "Newness"}
RULE_NAMES = {
    "spacing": ("Mechanical lines", "Each line is spacing, a comment, punctuation, a C# attribute, or a plain C# property declaration"),
    "generated": ("Generated database files", "The migration model and the snapshot agree"),
    "translations": ("Translations", "A script compared the keys, placeholders, scripts and links"),
    "assets": ("Icons", "A script searched each icon for scripts and outside links"),
    "docs": ("Documentation", "Documentation only"),
    "small": ("A small change", "The change is small and stays away from the sensitive areas"),
}


# What readers.py keeps in the work folder: the two lists as handed in, and when.
READINGS = "readings.json"
SEALED = {"first": "first.sealed.json", "second": "second.sealed.json"}

# The most rows of code a part shows of one group of lines. The page says when it leaves lines out.
CODE_ROOM = 200
NEW_FILE_LINES = 200
# Above the reading line, a place that only a large new file or a flagged checklist item requires stays while the
# lines there number at most this many, and for a large new file at most this percentage of the change's code.
REQUIRED_CEILING = 3000
LARGE_FILE_PERCENT = 60
THIRD_REASON = 400
SHORTENED = " … (shortened)"


class Refused(Exception):
    pass


def directions(rules):
    """The setup's sensitive areas, then the five every change is measured on."""
    return dict({a["id"]: a["name"][:1].upper() + a["name"][1:] for a in rules["sensitive"]}, **GENERAL)


def shape(value, keys, where, required=()):
    if not isinstance(value, dict):
        raise Refused("%s must be an object" % where)
    extra = set(value) - set(keys)
    if extra:
        raise Refused("%s has keys this report does not take: %s" % (where, ", ".join(sorted(extra))))
    missing = [k for k in required if k not in value]
    if missing:
        raise Refused("%s lacks %s" % (where, ", ".join(missing)))
    return value


def text(value, where, limit=900):
    if not isinstance(value, str) or not value.strip():
        raise Refused("%s must be a sentence" % where)
    if len(value) > limit:
        raise Refused("%s is longer than %d characters" % (where, limit))
    return value.strip()


def file_of(files, path, where):
    if path not in files:
        raise Refused("%s names %r, which this change does not touch" % (where, path))
    return files[path]


def lines_in(files, r, where):
    """The changed lines a range takes. A range of new lines takes the lines removed at the same spot along."""
    shape(r, ("path", "side", "start", "end"), where, ("path", "start", "end"))
    f = file_of(files, r["path"], where)
    side, start, end = r.get("side", "new"), r["start"], r["end"]
    if side not in ("new", "old") or not isinstance(start, int) or not isinstance(end, int) or not 1 <= start <= end:
        raise Refused("%s is not a range of lines" % where)
    found = set()
    if side == "old":
        found |= {(f["path"], "old", n) for n in expand(f["removed"]) if start <= n <= end}
    else:
        found |= {(f["path"], "new", n) for n in expand(f["added"]) if start <= n <= end}
        gone = expand(f["removed"])
        for a, b, c, d in f["hunks"]:
            if b and c <= end and c + max(d, 1) - 1 >= start:
                found |= {(f["path"], "old", n) for n in range(a, a + b) if n in gone}
    return found


def proofs_of(value, where, real, facts, files, required=False):
    """Links that back a statement. A statement with none says it has no link to the code."""
    if value is None:
        value = []
    if not isinstance(value, list) or len(value) > 6:
        raise Refused("%s proof must be a list of at most six" % where)
    if required and not value:
        raise Refused("%s needs proof: the line, test or file that shows it" % where)
    change, out = facts["change"], []
    for x in value:
        shape(x, ("path", "side", "line", "end"), where + " proof", ("path", "line"))
        start, end = x["line"], x.get("end", x["line"])
        if not isinstance(start, int) or not isinstance(end, int):
            raise Refused("%s proof needs line numbers" % where)
        old = x.get("side") == "old"
        path = x["path"]
        if old and path in files:
            path = files[path]["old_path"]
        url = real(change["base"] if old else change["head"], path, start, end, where)
        out.append({"url": url, "label": "%s:%d%s" % (path.rsplit("/", 1)[-1], start, " before" if old else ""),
                    "at": "%s:%d-%d%s %s" % (path, start, end, " before" if old else "", real.cited[url])})
    return out


def pair_up(old, new, a, b, c, d):
    """Within one hunk, put a removed line beside the added line most like it, keeping both in order."""
    if b * d == 0 or b * d > 2500 or b == d == 1:
        return [("change", a + k if k < b else None, c + k if k < d else None) for k in range(max(b, d))]
    score = {}
    for i in range(b):
        for j in range(d):
            r = difflib.SequenceMatcher(None, old[a - 1 + i].strip(), new[c - 1 + j].strip(), autojunk=False).ratio()
            if r >= 0.5 and old[a - 1 + i].strip():
                score[i, j] = r
    best = [[0] * (d + 1) for _ in range(b + 1)]
    for i in range(b - 1, -1, -1):
        for j in range(d - 1, -1, -1):
            best[i][j] = max(best[i + 1][j], best[i][j + 1], best[i + 1][j + 1] + score.get((i, j), -1))
    rows, i, j = [], 0, 0
    while i < b or j < d:
        if (i, j) in score and best[i][j] == best[i + 1][j + 1] + score[i, j]:
            rows.append(("change", a + i, c + j))
            i, j = i + 1, j + 1
        elif i < b and (j == d or best[i][j] == best[i + 1][j]):
            rows.append(("change", a + i, None))
            i += 1
        else:
            rows.append(("change", None, c + j))
            j += 1
    return rows


def cut(line, limit):
    return line if len(line) <= limit else line[:limit] + "\u2026"


def safe_line(f, side, n, line, limit):
    """A line as the page may show it: a key or password in it is hidden. A line the scan found with no pattern to
    hide (the body of a private key) is hidden whole."""
    path = f["path"] if side == "new" else f["old_path"]
    plain = keys.hide(path, line)
    if plain == line and n in expand(f["key_lines"][side]):
        plain = keys.HIDDEN
    return cut(plain, limit)


def aligned(repo, change, f):
    """The file before and after the change, and its lines paired as (kind, old number, new number)."""
    old = blob(repo, change["base"], f["old_path"]) or [] if f["status"] != "A" else []
    new = blob(repo, change["head"], f["path"]) or [] if f["status"] != "D" else []
    pairs, i, j = [], 1, 1
    # git's own alignment: unchanged lines pair one to one, and each hunk pairs its two sides in order. The last,
    # empty hunk sits after the last line of each side, so that the unchanged lines run to the end and no further.
    for a, b, c, d in f["hunks"] + [[len(old), 0, len(new), 0]]:
        first_old, first_new = a if b else a + 1, c if d else c + 1
        while i < first_old and j < first_new:
            pairs.append(("same", i, j))
            i, j = i + 1, j + 1
        pairs += pair_up(old, new, a, b, c, d)
        i, j = first_old + b, first_new + d
    return old, new, pairs


def rows_of(f, old, new, pairs):
    moved_old, moved_new = expand(f["moved_old"]), expand(f["moved_new"])
    return [{"kind": kind, "old": o, "new": w,
             "old_text": safe_line(f, "old", o, old[o - 1], 400) if o and o <= len(old) else None,
             "new_text": safe_line(f, "new", w, new[w - 1], 400) if w and w <= len(new) else None,
             "moved": (o in moved_old) or (w in moved_new)} for kind, o, w in pairs]


def side_by_side(repo, change, f, r, taken):
    """Rows of old and new code around one range: (kind, old number, old text, new number, new text, moved)."""
    old, new, pairs = aligned(repo, change, f)
    is_old = r.get("side") == "old"
    wanted = [n for n, (_, o, w) in enumerate(pairs)
              if (o if is_old else w) is not None and r["start"] <= (o if is_old else w) <= r["end"]]
    if not wanted:
        return []
    lo, hi = max(0, wanted[0] - 2), min(len(pairs), wanted[-1] + 3)
    return rows_of(f, old, new, pairs[lo:hi][:40])


def windows(repo, change, f, lines, room):
    """The rows around some changed lines of one file, two unchanged rows on each side, with a gap row where rows are
    left out, at most room rows, and how many of the lines they show. A changed row holding none of the lines is
    marked other, so that the page can show it as context."""
    old, new, pairs = aligned(repo, change, f)
    hit = [k for k, (_, o, w) in enumerate(pairs) if ("old", o) in lines or ("new", w) in lines]
    spans = []
    for k in hit:
        if spans and k - 2 <= spans[-1][1]:
            spans[-1][1] = min(len(pairs), k + 3)
        else:
            spans.append([max(0, k - 2), min(len(pairs), k + 3)])
    rows, shown = [], 0
    for lo, hi in spans:
        # A run that does not fit whole stays out, so that what is shown always ends where its context ends.
        if rows and len(rows) + 1 + hi - lo > room:
            break
        if rows:
            rows.append({"kind": "gap"})
        for row in rows_of(f, old, new, pairs[lo:hi][:room]):
            mine = sum(1 for side in ("old", "new") if (side, row[side]) in lines)
            row["other"] = row["kind"] == "change" and not mine
            shown += mine
            rows.append(row)
    return rows, shown


def fingerprint(repo, change, files, lines, exact=False):
    """Changes when any line of a point changes, and not when code around it only shifts. Unless exact, a line that
    is only indented differently counts as the same."""
    h, cache = hashlib.sha256(), {}
    for path, side, n in sorted(lines):
        f = files[path]
        if (path, side) not in cache:
            cache[path, side] = blob(repo, change["base"] if side == "old" else change["head"],
                                     f["old_path"] if side == "old" else path) or []
        line = cache[path, side][n - 1]
        h.update(("%s|%s|%s\n" % (path, side, line if exact else line.strip())).encode())
    return h.hexdigest()[:16]


def function_name(f, lines):
    new = {n for path, side, n in lines if side == "new" and path == f["path"]}
    hits = {name: len(new & expand(rs)) for name, rs in f["functions"].items()}
    return max(hits, key=hits.get) if hits and max(hits.values()) else ""


def reader_list(value, key, where, files):
    """What one reader raised, before the two lists were put together: [(id, title, lines, slips)]. A range that takes in
    no changed line goes to slips instead of refusing the page, because a reader's list is never edited once it is
    sealed or handed in: the judgement keeps the item by its number or drops it with a reason, and the page names the
    slip."""
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get(key), list):
        raise Refused("%s.json must hold a list called %s" % (where, key))
    out = []
    for i, p in enumerate(value[key], 1):
        if not isinstance(p, dict):
            raise Refused("%s.json: item %d is not an object" % (where, i))
        lines, slips = set(), []
        for r in (p.get("ranges") or [p]):
            r = {k: r[k] for k in ("path", "side", "start", "end") if k in r} if isinstance(r, dict) else {}
            try:
                got = lines_in(files, r, "%s %d" % (where, i))
            except Refused:
                got = set()
            if not got:
                slips.append(r)
            lines |= got
        out.append((str(p.get("id", i)), text(p.get("title"), "%s %d title" % (where, i), 200), lines, slips))
    return out


def line_count(n):
    return "%d line%s" % (n, "" if n == 1 else "s")


def range_words(r):
    """Where a reader's range points, in words for the page."""
    if not isinstance(r.get("path"), str):
        return "a range that names no file"
    start, end = r.get("start"), r.get("end")
    lines = ("line %s" % start if start == end else "lines %s to %s" % (start, end)) if start is not None else "no lines"
    return "%s, %s%s" % (r["path"], lines, " before the change" if r.get("side") == "old" else "")


VERDICTS = ("confirmed", "harmless", "wrong", "not_confirmed")
# Verdicts that take a fault off the list of faults and leave the person to decide it.
CLEARED = ("wrong", "harmless")


def shortened(reason, limit):
    """A reason over the limit, cut at a word and marked: a wordy reader must not cost the person the page."""
    if not isinstance(reason, str):
        return reason
    reason = reason.strip()
    if len(reason) <= limit:
        return reason
    cut = reason[:limit - len(SHORTENED) + 1]
    words = cut.rsplit(None, 1)
    return (words[0] if len(words) > 1 else cut[:-1]) + SHORTENED


def third_stamp(place):
    """Ties the third reader's verdict to the words and lines it was given, so a place changed afterwards is read again."""
    given = {k: place.get(k) for k in ("title", "answer", "proof", "ranges")}
    return hashlib.sha256(json.dumps(given, sort_keys=True).encode()).hexdigest()[:12]


def third_input(judgement):
    """What the third reader is given for each probable fault. Never the question or the answers: it decides whether
    the code does what is said and whether the stated harm can happen, never how serious it is."""
    return [{"place": i, "stamp": third_stamp(p), **{k: p.get(k) for k in ("title", "answer", "proof", "ranges")}}
            for i, p in enumerate(judgement["places"], 1) if p.get("kind") == "fault"]


def third_verdicts(third, places):
    """{place number: (verdict, reason)}. Every fault place needs one verdict, and no other place may have one."""
    if third is None:
        return None
    if not isinstance(third, dict) or not isinstance(third.get("checks"), list):
        raise Refused("third.json must hold a list called checks")
    faults = {i: p for i, p in enumerate(places, 1) if p.get("kind") == "fault"}
    got = {}
    for c in third["checks"]:
        shape(c, ("place", "stamp", "verdict", "reason"), "a third reader check", ("place", "stamp", "verdict", "reason"))
        n = c["place"]
        if n not in faults:
            raise Refused("the third reader judged place %s, which is not a fault" % n)
        if n in got:
            raise Refused("the third reader judged place %s twice" % n)
        if c["verdict"] not in VERDICTS:
            raise Refused("a third reader verdict is confirmed, harmless, wrong or not_confirmed")
        if c["stamp"] != third_stamp(faults[n]):
            raise Refused("place %d changed after the third reader looked at it; run the third reader again" % n)
        got[n] = (c["verdict"], text(shortened(c["reason"], THIRD_REASON),
                                       "the third reader's reason for place %d" % n, THIRD_REASON))
    missing = sorted(set(faults) - set(got))
    if missing:
        raise Refused("the third reader gave no verdict on fault place %s" % ", ".join(map(str, missing)))
    return got


def build(facts, judgement, repo, rules, first=None, second=None, third=None, bug=None, disproof=None, bug_reads=None,
          bug_scope=None, disproof_gap=None):
    files = {f["path"]: f for f in facts["files"]}
    change = facts["change"]
    host, DIRECTIONS = hosts.host(rules), directions(rules)
    ids = [a["id"] for a in rules["sensitive"]]
    shape(judgement, ("title", "summary", "places", "skim", "radar", "proof", "release", "asked",
                      "notes", "checklist", "parts", "arrows", "skim_reasons", "dropped", "walk", "terms", "reading_line"), "judgement",
          ("title", "summary", "places", "asked", "parts", "walk"))
    links, peek = [], {}
    def real(sha, path, start, end, where):
        body = blob(repo, sha, path)
        if body is None or not 1 <= start <= end <= len(body):
            raise Refused("%s points at %s lines %s-%s, which do not exist" % (where, path, start, end))
        url = host.link(sha, path, start, end)
        links.append({"url": url, "sha": sha, "path": path, "start": start, "end": end})
        real.cited[url] = hashlib.sha256("\n".join(body[start - 1:end]).encode()).hexdigest()[:16]
        side = "old" if sha == change["base"] and sha != change["head"] else "new"
        unknown_file = None if path in files else {"path": path, "old_path": path, "key_lines": {
            side: ranges(hit["line"] for hit in keys.scan(path, dict(enumerate(body, 1))))}}
        look = [safe_line(files[path] if path in files else unknown_file,
                      side, start + k, line, 110) for k, line in enumerate(body[start - 1:min(end, start + 7)])]
        peek[url] = "%s, line %d\n%s%s" % (path.rsplit("/", 1)[-1], start, "\n".join(look), "\n..." if end > start + 7 else "")
        return url
    real.cited = {}

    every, spaced, cleared = set(), set(), set()
    for f in facts["files"]:
        for side, key, sp in (("new", "added", "spacing_new"), ("old", "removed", "spacing_old")):
            every |= {(f["path"], side, n) for n in expand(f[key])}
            spaced |= {(f["path"], side, n) for n in expand(f[sp])}
            spaced |= {(f["path"], side, n) for n in expand(f["mechanical_" + side])}
            cleared |= {(f["path"], side, n) for n in expand(f["declaration_" + side])}

    group = {}
    for line in every:
        f = files[line[0]]
        group[line] = "spacing" if line in spaced or line in cleared else f["bucket"] if f["proven"] else "skim"

    floor = set()
    for f in facts["files"]:
        if f["bucket"] == "migration":
            floor |= {l for l in every - spaced if l[0] == f["path"]}
    for c in facts["removed_conditions"]:
        if c["bucket"] == "backend" and c["areas"]:
            floor.add((c["path"], "old", c["line"]))

    secret_lines = {(h["path"], "new", h["line"]) for h in facts["keys"]}
    floor |= secret_lines

    places = judgement["places"]
    if not isinstance(places, list) or len(places) > 10:
        raise Refused("places must be a list of at most ten")
    verdicts = third_verdicts(third, places)
    removed = {(c["path"], "old", c["line"]) for c in facts["removed_conditions"] if c["areas"]}
    item_ids = [c["id"] for c in rules["checklist"]]
    out_places, close = [], set()
    for i, p in enumerate(places, 1):
        where = "place %d" % i
        shape(p, ("title", "kind", "question", "text", "answer", "proof", "options", "checklist", "second", "tags",
                  "ranges", "show"), where, ("title", "kind", "text", "answer", "ranges"))
        kind = p["kind"]
        if kind not in ("settled", "fault", "decide"):
            raise Refused("%s: kind is settled, fault or decide" % where)
        if not isinstance(p["ranges"], list) or not p["ranges"]:
            raise Refused("%s needs at least one range of lines" % where)
        mine = set()
        for r in p["ranges"]:
            got = lines_in(files, r, where) - (spaced - floor)
            if not got:
                raise Refused("%s: %s %s-%s holds no changed line" % (where, r["path"], r["start"], r["end"]))
            mine |= got
        whole_mine = set(mine)
        mine -= close
        close |= mine
        question, options = None, []
        if kind == "settled":
            if whole_mine & secret_lines:
                raise Refused("%s holds lines that look like a key or a password, so a person decides it: use fault "
                              "or decide" % where)
            if whole_mine & removed:
                raise Refused("%s removes a condition in code about a sensitive area (%s), so a person decides it"
                              % (where, ", ".join(ids)))
        else:
            question = text(p.get("question"), where + " question", 240)
            if question.count("?") != 1 or not question.endswith("?"):
                raise Refused("%s must ask exactly one question" % where)
            options = p.get("options")
            if not isinstance(options, list) or not 3 <= len(options) <= 4:
                raise Refused("%s needs three or four answers" % where)
            for o in options:
                shape(o, ("label", "effect", "record"), where + " answer", ("label", "effect", "record"))
                if o["effect"] not in ("green", "red", "open"):
                    raise Refused("%s: an answer's effect is green, red or open" % where)
            if {o["effect"] for o in options} != {"green", "red", "open"}:
                raise Refused("%s needs an answer for each of green, red and open" % where)
            options = [{"label": text(o["label"], where + " answer", 140), "effect": o["effect"],
                        "record": text(o["record"], where + " record", 240)} for o in options]
            # The page knows the chosen answer by its record sentence.
            if len({o["record"] for o in options}) != len(options):
                raise Refused("%s: two answers share a record sentence" % where)
        ticked = p.get("checklist", [])
        if any(c not in item_ids for c in ticked):
            raise Refused("%s names a checklist item that does not exist" % where)
        out_places.append({"source_index": i, "rank_kind": kind, "title": text(p["title"], where + " title", 140),
                           "kind": kind, "question": question,
                           "options": options, "text": text(p["text"], where + " text", 600),
                           "answer": text(p["answer"], where + " answer", 600),
                           "proof": proofs_of(p.get("proof"), where, real, facts, files, required=kind != "decide"),
                           "lines": len(mine), "all_lines": whole_mine, "checklist": ticked,
                           "second": [str(x) for x in p.get("second", [])],
                           "tags": [text(t, where + " tag", 40) for t in p.get("tags", [])][:4],
                           "ranges": p["ranges"], "show": p.get("show") or p["ranges"][:2], "third": None})
        if verdicts and i in verdicts:
            said, why = verdicts[i]
            # A fault the third reader clears is still asked, as a point only a person can settle. The lines it
            # covers stay in the same group: this reader can mark a fault, never hide it or lower a reading.
            out_places[-1]["third"] = {"verdict": said, "reason": why}
            if said in CLEARED:
                out_places[-1]["kind"] = "decide"
    # A new code file this large is never left wholly to skim: its code, not only its spacing, is in some place.
    big = sorted(f["path"] for f in facts["files"]
                 if f["status"] == "A" and f["bucket"] in ("backend", "frontend") and not f["proven"]
                 and f["added_n"] >= NEW_FILE_LINES and not any(path == f["path"] for path, _, _ in close))
    if big:
        raise Refused("a new code file of %d or more added lines needs at least one place that covers its code: %s"
                      % (NEW_FILE_LINES, ", ".join(big)))
    missed = floor - close
    if missed:
        named = sorted({(p, s) for p, s, _ in missed})
        raise Refused("these lines must be in a place (database changes, removed server conditions in sensitive files, lines that look like a key or a password): %s"
                      % "; ".join("%s (%s) %s" % (p, s, ", ".join("%d-%d" % tuple(r) for r in
                                  ranges(n for q, t, n in missed if (q, t) == (p, s)))) for p, s in named))
    for line in close:
        group[line] = "close"

    moved = set()
    for r in judgement.get("skim", []):
        moved |= lines_in(files, r, "skim")
    for line in moved:
        if group[line] != "close":
            group[line] = "skim"

    radar = {}
    given = judgement.get("radar", {})
    shape(given, DIRECTIONS, "radar")
    for key, name in DIRECTIONS.items():
        measured = facts["radar"][key]
        g = shape(given.get(key, {}), ("level", "why", "proof"), "radar " + key)
        level = g.get("level", measured["level"])
        if level not in LEVELS:
            raise Refused("radar %s: level must be low, medium or high" % key)
        if LEVELS.index(level) < LEVELS.index(measured["level"]):
            raise Refused("radar %s is measured %s and may only be raised" % (key, measured["level"]))
        radar[key] = {"name": name, "level": level, "why": text(g["why"], "radar " + key, 300) if "why" in g else None,
                      "measured": measured["why"],
                      "proof": proofs_of(g.get("proof"), "radar " + key, real, facts, files)}

    # Every claim about the change that is not measured has to point at something real.
    outside = facts["outside"]
    direct = {(p, "new", n) for p, rs in outside["files"].items() for n in expand(rs)}
    for i, p in enumerate(out_places, 1):
        p["links"], p["code"] = [], []
        for r in p["ranges"]:
            f = files[r["path"]]
            old = r.get("side") == "old"
            sha, path = (change["base"], f["old_path"]) if old else (change["head"], f["path"])
            p["links"].append({"label": "%s, lines %d to %d%s" % (path.rsplit("/", 1)[-1], r["start"], r["end"],
                                                                   " before the change" if old else ""),
                               "url": real(sha, path, r["start"], r["end"], "place %d" % i)})
        shown = set()
        for r in p.pop("show")[:3]:
            lines_in(files, r, "place %d show" % i)
            f = files[r["path"]]
            rows = side_by_side(repo, change, f, r, p["all_lines"])
            if rows:
                p["code"].append({"path": r["path"], "rows": rows})
            shown |= {(r["path"], side, row[side]) for row in rows for side in ("old", "new") if row[side]}
        mine = p.pop("all_lines")
        named = set()
        for item in facts.get("changed_names", []):
            lines = {(item["path"], side, n) for side in ("old", "new") for n in expand(item[side])}
            if mine & lines:
                named.add(item["name"])
        p["uses"] = []
        for name in sorted(named):
            item = facts["name_uses"][name]
            locations = [{"path": use["path"], "line": use["line"],
                          "url": real(change["head"], use["path"], use["line"], use["line"], "name use")}
                         for use in item["uses"]]
            p["uses"].append({"name": name, "count": item["count"], "locations": locations})
        p["shown"], p["covered"] = len(mine & shown), len(mine)
        p["outside"] = len(mine & direct)
        p["keys"] = len(mine & secret_lines)
        p["moved"] = sum(1 for path, side, n in mine
                         if n in expand(files[path]["moved_new" if side == "new" else "moved_old"]))
        p["paths"] = sorted({path for path, _, _ in mine})
        p["fingerprint"] = fingerprint(repo, change, files, mine)
        p["exact"] = fingerprint(repo, change, files, mine, exact=True)
        lead = max(p["paths"], key=lambda q: sum(x[0] == q for x in mine))
        p["key"] = [lead, function_name(files[lead], mine)]
        p["mine"] = mine
        for piece in facts["pieces"]:
            extent = piece.get("function_range")
            lines = {(piece["path"], side, n) for side in ("new", "old") for n in expand(piece[side])}
            if not extent or not mine & lines:
                continue
            side = piece["range_side"]
            f = files[piece["path"]]
            sha, path = (change["base"], f["old_path"]) if side == "old" else (change["head"], f["path"])
            p["links"].append({"label": "%s (%s, lines %d to %d%s)" %
                               (piece["name"], path.rsplit("/", 1)[-1], extent[0], extent[1],
                                " before the change" if side == "old" else ""),
                               "url": real(sha, path, extent[0], extent[1], "function range")})

    # What each reader raised on its own, told from the lines, not from what anyone says afterwards.
    firsts = reader_list(first, "places", "first", files)
    seconds = reader_list(second, "findings", "second", files)
    dropped = {}
    for d in judgement.get("dropped", []):
        shape(d, ("from", "id", "why"), "dropped", ("from", "id", "why"))
        dropped[d["from"], str(d["id"])] = text(d["why"], "dropped", 300)
    not_points, slips = [], []
    for who, listed in (("first", firsts), ("second", seconds)):
        for ident, title, lines, bad in listed or []:
            if who == "second":
                kept = [p for p in out_places if ident in p["second"]]
                for p in kept:
                    if lines and not p["mine"] & lines:
                        raise Refused("a place names second finding %s but shares no line with it" % ident)
            else:
                kept = [p for p in out_places if p["mine"] & lines]
            if not kept and (who, ident) not in dropped:
                if lines:
                    raise Refused("%s reader's %s %r is in no place; keep it or drop it with a reason" % (who, ident, title))
                raise Refused("%s reader's %s %r points at %s, which holds no changed line. Do not edit %s.json: %s in "
                              "dropped with a reason" % (who, ident, title, range_words(bad[0]), who,
                              "name it in the second list of the place it belongs to, or put it" if who == "second" else "put it"))
            if bad:
                slips.append({"who": who, "id": ident, "title": title, "where": [range_words(r) for r in bad],
                              "kept": bool(kept)})
            if not kept:
                not_points.append({"who": who, "title": title, "why": dropped[who, ident]})
    if seconds is not None:
        known = {i for i, _, _, _ in seconds}
        for p in out_places:
            if set(p["second"]) - known:
                raise Refused("a place names a second finding that does not exist")
    for p in out_places:
        a = any(p["mine"] & lines for _, _, lines, _ in firsts or [])
        b = bool(p["second"])
        p["found"] = None if seconds is None or firsts is None else "both" if a and b else "second" if b else "first"
    kind_order = {"fault": 0, "decide": 1, "settled": 2}
    out_places.sort(key=lambda p: (p["found"] != "both", kind_order[p["rank_kind"]]))
    eligible = every - spaced - cleared
    place_eligible = {line for line in eligible if files[line[0]]["bucket"] in ("backend", "frontend")}
    limit = max(40, len(place_eligible) * 24 // 100)
    spent, above, crossed, ranked = set(), set(), False, []
    large_uncovered = {f["path"] for f in facts["files"] if f["status"] == "A" and
                       f["bucket"] in ("backend", "frontend") and not f["proven"] and f["added_n"] >= NEW_FILE_LINES}
    checklist_values = judgement.get("checklist", {})
    flagged = ({key for key, value in checklist_values.items() if isinstance(value, dict) and value.get("flag")}
               if isinstance(checklist_values, dict) else set())
    for p in out_places:
        lines = p["mine"] & place_eligible
        required_large = {path for path, _, _ in p["mine"]} & large_uncovered
        held = len(spent | lines)
        required = bool(p["mine"] & floor) or held <= REQUIRED_CEILING and bool(
            set(p["checklist"]) & flagged
            or required_large and held <= max(40, len(place_eligible) * LARGE_FILE_PERCENT // 100))
        large_uncovered -= required_large
        fits = len(spent | lines) <= limit
        p["below_line"] = not required and (crossed or not fits)
        if p["below_line"]:
            crossed = True
        else:
            spent |= lines
            above |= p["mine"]
        grouped = {}
        for path, side, number in lines:
            grouped.setdefault((path, side), set()).add(number)
        ranked.append({"place": p["source_index"], "required": required, "above": not p["below_line"],
                       "lines": [{"path": path, "side": side, "ranges": ranges(numbers)}
                                 for (path, side), numbers in sorted(grouped.items())]})
        del p["mine"]
    for line in close - above:
        group[line] = "skim"
    reading_line = {"share": 0.24, "minimum": 40, "ceiling": REQUIRED_CEILING, "eligible": len(place_eligible),
                    "limit": limit,
                    "above_lines": len(spent), "places": ranked}

    proof = None
    if judgement.get("proof"):
        pr = shape(judgement["proof"], ("columns", "rows", "note"), "proof", ("columns", "rows"))
        columns = pr["columns"]
        if not columns or any(c not in rules["user_types"] for c in columns):
            raise Refused("proof columns must come from the setup's user types: %s; leave proof out when it has none"
                          % (", ".join(rules["user_types"]) or "it has none"))
        rows = []
        for row in pr["rows"]:
            shape(row, ("what", "cells"), "proof row", ("what", "cells"))
            if len(row["cells"]) != len(columns):
                raise Refused("a proof row needs one cell per user type")
            cells = []
            for c in row["cells"]:
                shape(c, ("state", "path", "line"), "proof cell", ("state",))
                if c["state"] not in ("tested", "none", "refused", "na"):
                    raise Refused("a proof cell is tested, none, refused or na")
                url = None
                if c["state"] in ("tested", "refused"):
                    if "path" not in c or "line" not in c or bucket(rules, c["path"]) != "tests":
                        raise Refused("a tested or refused cell names a test file and line")
                    url = real(change["head"], c["path"], c["line"], c["line"], "proof")
                cells.append({"state": c["state"], "url": url})
            rows.append({"what": text(row["what"], "proof row", 140), "cells": cells})
        proof = {"columns": columns, "rows": rows,
                 "note": text(pr["note"], "proof note", 400) if pr.get("note") else None}

    asked, seen = [], set()
    for a in judgement["asked"]:
        shape(a, ("issue", "text", "proof"), "asked row", ("issue", "text"))
        if a["issue"] != "Not in an issue":
            number = re.fullmatch(r"#(\d+)", a["issue"])
            if not number or int(number.group(1)) not in change["issues"]:
                raise Refused("asked names %s, which the history does not tie to this change" % a["issue"])
            seen.add(int(number.group(1)))
        asked.append({"issue": a["issue"], "text": text(a["text"], "asked", 300),
                      "proof": proofs_of(a.get("proof"), "asked", real, facts, files)})
    if set(change["issues"]) - seen:
        raise Refused("asked lacks a row for %s" % ", ".join("#%d" % n for n in sorted(set(change["issues"]) - seen)))

    release = None
    if judgement.get("release"):
        rl = shape(judgement["release"], ("intro", "steps", "note"), "release", ("intro", "steps"))
        release = {"intro": text(rl["intro"], "release intro", 400),
                   "steps": [{"title": text(shape(s, ("title", "text", "proof"), "release step", ("title", "text"))["title"], "step", 80),
                              "text": text(s["text"], "step", 300),
                              "proof": proofs_of(s.get("proof"), "release step", real, facts, files)} for s in rl["steps"]][:4],
                   "note": text(rl["note"], "release note", 400) if rl.get("note") else None}

    answers = judgement.get("checklist", {})
    shape(answers, [c["id"] for c in rules["checklist"]], "checklist")
    checklist = []
    for item in rules["checklist"]:
        hits = facts["checklist_hits"].get(item["id"], [])
        a = answers.get(item["id"])
        if hits and not a:
            raise Refused("checklist %s has hits and needs an answer" % item["id"])
        row = {"id": item["id"], "title": item["title"], "question": item["question"], "answer": None, "flag": False,
               "places": [n for n, p in enumerate(out_places, 1) if item["id"] in p["checklist"]],
               "proof": []}
        if a:
            shape(a, ("answer", "flag", "proof"), "checklist " + item["id"], ("answer", "flag"))
            row.update(answer=text(a["answer"], "checklist " + item["id"], 500), flag=bool(a["flag"]),
                       proof=proofs_of(a.get("proof"), "checklist " + item["id"], real, facts, files))
        checklist.append(row)

    small = facts["small"]
    whole = bool(small["ok"]) and not facts["gates"] and not close and not moved and (all(v["level"] != "high" or k == "proof" and facts["radar"][k]["level"] == "high"
                                                                  for k, v in radar.items())
                                                              and not any(row["flag"] for row in checklist))
    if whole:
        for line in group:
            if group[line] == "skim":
                group[line] = "small"

    # Every line in exactly one group, counted against git's own total.
    total = sum(f["added_n"] + f["removed_n"] for f in changed_files(repo, change["base"], change["head"]))
    counts = {"close": 0, "skim": 0, "unread": 0}
    for g in group.values():
        counts[g if g in ("close", "skim") else "unread"] += 1
    if set(group) != every or sum(counts.values()) != total:
        raise Refused("the three groups hold %d lines, but the change has %d" % (sum(counts.values()), total))

    def unread_rules(paths):
        """For the lines of these files that can probably be approved unread: each rule, its lines and what it found."""
        by_group, out = {}, []
        for (path, _, _), g in group.items():
            if path in paths:
                by_group.setdefault(g, {}).setdefault(path, 0)
                by_group[g][path] += 1
        for rule, (label, meaning) in RULE_NAMES.items():
            if rule not in by_group:
                continue
            held = by_group[rule]
            results = sorted({files[p]["proof"] for p in held if files[p]["proof"]})
            if rule == "spacing":
                result = meaning
            elif rule == "small":
                result = small["reason"]
            else:
                result = "; ".join(results) or meaning
            out.append({"label": label, "lines": sum(held.values()), "result": result, "files": sorted(held)})
        return out

    unread = unread_rules(set(files))

    notes = []
    for x in judgement.get("notes", [])[:8]:
        x = {"text": x} if isinstance(x, str) else shape(x, ("text", "proof"), "note", ("text",))
        notes.append({"text": text(x["text"], "note", 500), "proof": proofs_of(x.get("proof"), "note", real, facts, files)})

    # The map: every changed file in exactly one named part, every arrow on a real line that names what it calls.
    parts = judgement["parts"]
    if not isinstance(parts, list) or not 1 <= len(parts) <= 8:
        raise Refused("parts must be a list of one to eight")
    for x in parts:
        shape(x, ("name", "match", "column", "what"), "part", ("name", "match", "column", "what"))
    names = [text(x["name"], "part name", 34) for x in parts]
    def part_of(path):
        return next((i for i, x in enumerate(parts) if any(re.search(rx, path) for rx in x["match"])), None)
    where_is = {f["path"]: part_of(f["path"]) for f in facts["files"]}
    lost = [p for p, i in where_is.items() if i is None]
    if lost:
        raise Refused("%d changed files are in no part, first %s" % (len(lost), lost[0]))
    by_part = [{"name": names[i], "what": text(x["what"], "part", 200), "column": int(x["column"]),
                "files": [], "lines": 0, "close": 0, "skim": 0, "unread": 0, "places": [], "url": None}
               for i, x in enumerate(parts)]
    for (path, _, _), g in group.items():
        row = by_part[where_is[path]]
        row["lines"] += 1
        row[g if g in ("close", "skim") else "unread"] += 1
    for f in facts["files"]:
        by_part[where_is[f["path"]]]["files"].append(f["path"])
    for row in by_part:
        if not row["files"]:
            raise Refused("part %r holds no changed file" % row["name"])
        code = [files[p] for p in row["files"] if files[p]["added"] and files[p]["bucket"] != "generated"]
        if not code:
            code = [files[p] for p in row["files"] if files[p]["added"]]
        if code:
            f = max(code, key=lambda f: f["added_n"])
            start, end = f["added"][0]
            row["url"] = real(change["head"], f["path"], start, end, "part " + row["name"])
    for n, p in enumerate(out_places, 1):
        for i in sorted({where_is[q] for q in p["paths"]}):
            by_part[i]["places"].append(n)
    arrows = []
    for x in judgement.get("arrows", [])[:12]:
        shape(x, ("from", "to", "label", "path", "line", "symbol"), "arrow", ("from", "to", "label", "path", "line", "symbol"))
        if x["from"] not in names or x["to"] not in names or x["from"] == x["to"]:
            raise Refused("an arrow goes from one named part to another")
        url = real(change["head"], x["path"], x["line"], x["line"], "arrow")
        if part_of(x["path"]) != names.index(x["from"]) or x["symbol"] not in blob(repo, change["head"], x["path"])[x["line"] - 1]:
            raise Refused("the arrow %s to %s: %s line %d is not in the first part or does not name %s"
                          % (x["from"], x["to"], x["path"], x["line"], x["symbol"]))
        arrows.append({"from": names.index(x["from"]), "to": names.index(x["to"]),
                       "label": text(x["label"], "arrow", 60), "url": url,
                       "at": "%s:%d" % (x["path"].rsplit("/", 1)[-1], x["line"])})

    # Skim always says why: each part with skim lines, and each sensitive server file there, has its own reason.
    reasons = judgement.get("skim_reasons", {})
    pieces = {"%s:%s" % (p["path"], p["name"]): p for p in facts["pieces"]}
    if not isinstance(reasons, dict):
        raise Refused("skim_reasons must be an object of keys and sentences")
    unknown = sorted(set(reasons) - set(names) - set(files) - set(pieces))
    if unknown:
        raise Refused("skim_reasons has keys this report does not take: %s. A key is the name of a part, the path of a "
                      "changed file, or a function written path:name exactly as candidates.md lists it"
                      % ", ".join(json.dumps(k) for k in unknown))
    # A changed function no place holds is named with why it needs no question, so that none is passed over unsaid.
    unasked = {}
    for key, p in pieces.items():
        lines = {(p["path"], side, n) for side in ("new", "old") for n in expand(p[side])}
        if not lines & close:
            unasked[key] = lines
    skim_files = {path for (path, _, _), g in group.items() if g == "skim"}
    sensitive = sorted(p for p in skim_files if files[p]["bucket"] in ("backend", "frontend") and files[p]["areas"])
    need = [row["name"] for row in by_part if row["skim"]] + sensitive + list(unasked)
    missing = [k for k in need if k not in reasons]
    if missing:
        # Say what each missing reason is about, so that it can be written without reading this code.
        skims = {row["name"]: row["skim"] for row in by_part}
        def wanted(key):
            if key in unasked:
                p = pieces[key]
                return ("why this function needs no question, read from its own changed lines (%s); or put those lines "
                        "in a place" % "; ".join("%s %s" % (side, ", ".join("%d-%d" % tuple(r) for r in p[side]))
                                                for side in ("new", "old") if p[side]))
            if key in skims:
                return "why the rest of this part only needs skimming: %s to skim" % line_count(skims[key])
            return ("why the lines to skim in this file about %s need no more: %s"
                    % (" and ".join(files[key]["areas"]), line_count(sum(1 for (q, _, _), g in group.items() if q == key and g == "skim"))))

        raise Refused("skim_reasons lacks %d %s. Add %s to skim_reasons in judgement.json under the exact key shown, "
                      "each one sentence written by references/writing.md, and run page.py again:\n%s"
                      % (len(missing), "entry" if len(missing) == 1 else "entries", "it" if len(missing) == 1 else "them",
                         "\n".join("  %s: \"<%s>\"," % (json.dumps(k), wanted(k)) for k in missing)))
    # One sentence on two functions says nothing about either, and can call the larger change what only the smaller is.
    said = {}
    for key in unasked:
        said.setdefault(" ".join(text(reasons[key], "skim reason", 300).split()).casefold().rstrip("."), []).append(key)
    shared = [", ".join(keys) for keys in said.values() if len(keys) > 1]
    if shared:
        raise Refused("skim_reasons gives one sentence to several listed functions, write each from that function's own "
                      "changed lines: %s" % "; ".join(shared))
    for row in by_part:
        row["reason"] = text(reasons[row["name"]], "skim reason", 300) if row["skim"] else None
    # Each part shows its lines to skim, and those that can probably be approved unread, side by side, so that the
    # person can look at them on the page itself. The lines in points are shown with their points.
    held = {"skim": {}, "unread": {}}
    for (path, side, n), g in group.items():
        if g != "close":
            held["skim" if g == "skim" else "unread"].setdefault(path, set()).add((side, n))
    for row in by_part:
        row["code"] = {}
        for k, lines in held.items():
            blocks, left, room = [], [], CODE_ROOM
            for path in sorted(p for p in row["files"] if p in lines):
                rows, shown = windows(repo, change, files[path], lines[path], room) if room >= 8 else ([], 0)
                if rows:
                    blocks.append({"path": path, "rows": rows, "shown": shown, "lines": len(lines[path])})
                    room -= len(rows)
                if shown < len(lines[path]):
                    left.append(path)
            row["code"][k] = {"blocks": blocks, "left": left}
        row["unread_by"] = unread_rules(set(row["files"])) if row["unread"] else []
    names_of = dict({a["id"]: a["name"] for a in rules["sensitive"]}, database="the database", settings="settings and pipeline")
    sensitive = [{"path": p, "areas": [names_of[a] for a in files[p]["areas"]],
                  "lines": sum(1 for (q, _, _), g in group.items() if q == p and g == "skim"),
                  "why": text(reasons[p], "skim reason", 300)} for p in sensitive]

    listed = []
    for key, lines in unasked.items():
        p = pieces[key]
        sha, path, first = ((change["head"], p["path"], p["new"][0][0]) if p["new"]
                            else (change["base"], files[p["path"]]["old_path"], p["old"][0][0]))
        listed.append({"path": p["path"], "name": p["name"], "lines": len(lines), "removed": not p["new"],
                       "line": first, "url": real(sha, path, first, first, "skim reason"),
                       "why": text(reasons[key], "skim reason", 300)})

    walk = text(judgement["walk"], "walk", 400)

    terms = judgement.get("terms", {})
    if not isinstance(terms, dict) or len(terms) > 30:
        raise Refused("terms must map at most thirty words to what they mean")
    terms = {text(k, "term", 40): text(v, "term %s" % k, 220) for k, v in terms.items()}

    # Every file the page names can be opened: as it is after the change, or before it when the change removes it.
    per_file = {}
    for (path, _, _), g in group.items():
        held = per_file.setdefault(path, {"close": 0, "skim": 0, "unread": 0})
        held[g if g in ("close", "skim") else "unread"] += 1
    shown_files = {}
    for f in facts["files"]:
        gone = f["status"] == "D"
        url = host.link(change["base"] if gone else change["head"], f["old_path"] if gone else f["path"])
        diff = host.diff_url(change["number"], f["path"]) if change["number"] else None
        shown_files[f["path"]] = dict(per_file.get(f["path"], {"close": 0, "skim": 0, "unread": 0}), url=url, diff=diff,
                                      gone=gone, added=f["added_n"], removed=f["removed_n"], areas=f["areas"])
    outside_model = {"fingerprint": fingerprint(repo, change, files, direct),
                     "exact": fingerprint(repo, change, files, direct, exact=True),
                     "merges": outside["merges"], "lines": outside["lines"], "last_day": outside["last_day"],
                     "date": outside["date"], "files": sorted(((p, len(expand(rs))) for p, rs in outside["files"].items()),
                                                            key=lambda x: -x[1])}
    # A missing or unreadable file stays visible even when the bug reader found nothing.
    if bug_reads is not None and not isinstance(bug_reads, dict):
        raise Refused("bug-reads.json must be an object")
    reads = bug_reads or {}
    unread_bug = sorted(f["path"] for f in facts["files"]
                        if (bug_scope is None or f["path"] in bug_scope) and
                        reads.get(f["path"]) != change["base" if f["status"] == "D" else "head"])
    findings, disproved = [], []
    if bug is not None:
        shape(bug, ("findings",), "bug review", ("findings",))
        if not isinstance(bug["findings"], list):
            raise Refused("bug review findings must be a list")
        if not all(isinstance(item, dict) for item in bug["findings"]):
            raise Refused("bug review findings must be objects")
        if disproof_gap is not None and disproof is None:
            ids = [x.get("id").strip() if isinstance(x.get("id"), str) else x.get("id") for x in bug["findings"]]
            if len(set(ids)) != len(ids):
                raise Refused("a finding id appears more than once in the review")
            checks = {}
        elif not isinstance(disproof, dict) or not isinstance(disproof.get("checks"), list):
            raise Refused("the independent bug disproof pass is missing")
        else:
            checks, why = bug_review.validate_disproof(bug["findings"], disproof)
            if why:
                raise Refused(why)
        for item in bug["findings"]:
            shape(item, ("id", "path", "side", "start", "end", "function", "what_goes_wrong", "seriousness"),
                  "bug finding", ("id", "path", "start", "end", "function", "what_goes_wrong", "seriousness"))
            ident = text(item["id"], "bug finding id", 40)
            verdict = checks.get(ident) or {"verdict": "unchecked", "reason": disproof_gap}
            if type(item["seriousness"]) is not int or item["seriousness"] not in (1, 2, 3):
                raise Refused("bug seriousness must be 1, 2 or 3")
            side = item.get("side", "new")
            if side not in ("new", "old") or type(item["start"]) is not int or type(item["end"]) is not int:
                raise Refused("bug finding needs a valid side and line range")
            path = text(item["path"], "bug finding path", 500)
            actual = files[path]["old_path"] if side == "old" and path in files else path
            url = real(change["base"] if side == "old" else change["head"], actual, item["start"], item["end"], "bug finding")
            row = {"id": ident, "path": path, "side": side, "start": item["start"], "end": item["end"], "url": url,
                   "function": text(item["function"], "bug finding function", 160),
                   "what": text(item["what_goes_wrong"], "bug finding", 600), "seriousness": item["seriousness"],
                   "verdict": verdict["verdict"], "reason": verdict["reason"]}
            (disproved if verdict["verdict"] == "wrong" else findings).append(row)
    return {
        "bug_wanted": True, "bug_review_ran": bug is not None, "bug_findings": findings, "bug_disproved": disproved, "bug_unread": unread_bug,
        "bug_batched": bug_scope is not None, "bug_scope_files": bool(bug_scope), "bug_disproof_missing": disproof_gap,
        "change": change, "totals": {"lines": total, "files": len(files)}, "counts": counts, "whole": whole,
        "untested": facts["radar"]["proof"]["level"] == "high",
        "small": small, "title": text(judgement["title"], "title", 160),
        "summary": text(judgement["summary"], "summary", 500),
        "places": out_places, "reading_line": reading_line,
        "radar": radar, "proof": proof, "release": release, "asked": asked, "unread": unread, "checklist": checklist,
        "notes": notes, "programs": facts["programs"], "database": facts["database"], "history": facts["history"],
        "last_day": facts["last_day"], "removed_tests": facts["removed_tests"],
        "failed_rules": [(f["path"], f["proof"]) for f in facts["files"] if f["proof"] and not f["proven"]],
        "binaries": [f["path"] for f in facts["files"] if f["binary"]],
        "pipeline_notes": [n["text"] for n in rules["pipeline_notes"]
                           if any(f["bucket"] == n["when_group"] and re.search(n["path"], f["path"]) for f in facts["files"])],
        "links": links, "parts": by_part, "arrows": arrows, "not_points": not_points, "slips": slips,
        "sensitive_skim": sensitive, "unasked": listed, "walk": walk, "outside": outside_model, "second_ran": seconds is not None,
        "second_sealed": None,
        "third_ran": verdicts is not None, "faults": sum(p["kind"] == "fault" or bool(p["third"] and p["third"]["verdict"] in CLEARED) for p in out_places),
        "moved": sum(len(expand(f["moved_new"])) for f in facts["files"]),
        "terms": terms, "peek": peek, "files": shown_files,
        "repo_name": rules["name"], "noun": host.noun.lower(), "areas": rules["sensitive"], "gates": facts["gates"],
        "gitlab": facts["gitlab"] if isinstance(facts.get("gitlab"), dict) and facts["gitlab"].get("source") in ("gitlab", "saved") else
                  {"source": "none", "why": (facts.get("gitlab") or {}).get("why") or "no GitLab text was read for this report"},
        "label": host.label(change["number"]) if change["number"] else "Branch %s" % change["branch"],
        "change_url": host.change_url(change["number"]) if change["number"] else "",
        "report_may_leave": rules["report_may_leave"], "setup": facts["setup"], "setup_changed": facts["setup_changed"],
        "warnings": facts.get("warnings", []), "unplaced": facts["unplaced"], "not_named": facts["not_named"],
    }


def checked(work):
    def read(name):
        try:
            with open(os.path.join(work, name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError) as e:
            raise Refused("%s cannot be read: %s" % (name, e))
    stored, judgement = read("facts.json"), read("judgement.json")
    first = read("first.json")
    second = read("second.json") if os.path.exists(os.path.join(work, "second.json")) else None
    sealed = reading_order(work, read)
    third = read("third.json") if os.path.exists(os.path.join(work, "third.json")) else None
    try:
        rules, facts = measure(stored["repo"], stored["target"], stored.get("config"), stored.get("ends"))
    except setupfile.Missing:
        raise Refused("there is no setup file any more; start the setup talk")
    except setupfile.Newer as e:
        raise Refused("the setup file %s was added after this change began; run facts.py again with --config" % e)
    except setupfile.Unusable as e:
        raise Refused("the setup file cannot be used: %s" % e)
    if (facts["change"]["base"], facts["change"]["head"]) != (stored["change"]["base"], stored["change"]["head"]):
        raise Refused("the change has moved since facts.py ran; run facts.py and read the change again")
    try:
        # Kept from when facts.py ran: the key is not needed, and not wanted, to make the page.
        facts["gitlab"] = stored.get("gitlab")
        # After a "no", whatever an earlier search left in the folder is neither shown nor required to be whole.
        try:
            wanted = bug_review.choice(work) is not False
        except (OSError, ValueError) as e:
            raise Refused(str(e))
        bug = read("bug-review.json") if wanted and os.path.exists(os.path.join(work, "bug-review.json")) else None
        # The validator that disproof-check uses judges the file here, so malformed JSON cannot stop the page after the
        # one retry; build validates the parsed result again to get the checks by id.
        disproof, disproof_gap = None, None
        if bug is not None:
            disproof, problem = bug_review.disproof_result(work)
            if problem and not bug_review.disproof_retried(work):
                raise Refused("the independent bug disproof pass is refused: %s; run bug_review.py disproof-check, "
                              "then disproof-retry once" % problem)
            disproof_gap = problem
        bug_reads = read("bug-reads.json") if wanted and os.path.exists(os.path.join(work, "bug-reads.json")) else None
        bug_scope = None
        if wanted and os.path.exists(os.path.join(work, "bug-batches.json")):
            bug_reads = dict(bug_reads or {})
            listing = read("bug-batches.json")
            bug_scope = {f["path"] for batch in listing["batches"] for f in batch["files"]}
            for path in bug_review.unfinished_files(work):
                bug_reads.pop(path, None)
        model = build(facts, judgement, stored["repo"], rules, first, second, third, bug, disproof, bug_reads, bug_scope,
                      disproof_gap)
    except (KeyError, TypeError, AttributeError, ValueError, IndexError, re.error) as e:
        raise Refused("judgement.json has the wrong shape near %s" % e)
    if judgement.get("reading_line") != model["reading_line"]:
        judgement["reading_line"] = model["reading_line"]
        fd, path = tempfile.mkstemp(prefix=".judgement-", dir=work, text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(judgement, f, indent=2, ensure_ascii=False)
                f.write("\n")
            os.replace(path, os.path.join(work, "judgement.json"))
        finally:
            if os.path.exists(path):
                os.unlink(path)
    model["second_sealed"] = sealed
    model["bug_wanted"] = wanted
    return model


def reading_order(work, read):
    """Whether the second reader sealed its list, or None without a second list. The first list must be as it was
    handed in, and the second as it was opened, or the page could pass off a first list written after the second was
    read."""
    there = {n: os.path.exists(os.path.join(work, n)) for n in ("second.json", SEALED["second"], READINGS)}
    if not there["second.json"] and not there[SEALED["second"]]:
        return None
    if not there[READINGS]:
        if not there["second.json"]:
            raise Refused("the second reader's list is still sealed. Once first.json is written, run readers.py open %s: "
                          "it hands in first.json and opens the list" % work)
        raise Refused("second.json was not opened by readers.py, so nothing shows that first.json was written before it "
                      "was read. Run readers.py open --unsealed %s: it records first.json as handed in now, and the page "
                      "says that the second list was not sealed" % work)
    readings = read(READINGS)
    for name, who, when, why in (("first.json", "first", "handed in", "The judgement may change, first.json may not"),
                                 ("second.json", "second", "opened", "A reader's list is never edited; a fix goes in "
                                                                     "judgement.json")):
        try:
            with open(os.path.join(work, name), "rb") as f:
                same = hashlib.sha256(f.read()).hexdigest() == readings[who]["sha256"]
        except (OSError, KeyError, TypeError):
            same = False
        if not same:
            raise Refused("%s has changed since it was %s. %s: run readers.py restore %s to put it back"
                          % (name, when, why, work))
    return bool(readings["second"].get("sealed_by_reader"))


def plan(work):
    with open(os.path.join(work, "facts.json"), encoding="utf-8") as f:
        stored = json.load(f)
    _, facts = measure(stored["repo"], stored["target"], stored.get("config"), stored.get("ends"))
    if (facts["change"]["base"], facts["change"]["head"]) != (stored["change"]["base"], stored["change"]["head"]):
        raise Refused("the change has moved since facts.py ran; run facts.py and read the change again")
    required = []
    for f in facts["files"]:
        if f["bucket"] == "migration":
            for side, key, spacing in (("new", "added", "spacing_new"), ("old", "removed", "spacing_old")):
                required.append({"path": f["path"], "side": side, "ranges": ranges(expand(f[key]) - expand(f[spacing]))})
    required.extend({"path": c["path"], "side": "old", "ranges": [[c["line"], c["line"]]]}
                    for c in facts["removed_conditions"] if c["bucket"] == "backend" and c["areas"])
    required.extend({"path": h["path"], "side": "new", "ranges": [[h["line"], h["line"]]]} for h in facts["keys"])
    result = {"base": facts["change"]["base"], "head": facts["change"]["head"], "functions": facts["pieces"],
              "files": [{k: f[k] for k in ("path", "old_path", "status", "bucket", "areas", "added", "removed",
                                           "added_n", "removed_n", "proven", "key_lines", "hidden", "spacing_new",
                                           "spacing_old", "mechanical_new", "mechanical_old", "declaration_new", "declaration_old")}
                        for f in facts["files"]], "required": required,
              "large_new_files": [f["path"] for f in facts["files"] if f["status"] == "A" and
                                  f["bucket"] in ("backend", "frontend") and not f["proven"] and f["added_n"] >= NEW_FILE_LINES],
              "checklist_hits": facts["checklist_hits"], "warnings": facts["warnings"]}
    with open(os.path.join(work, "check-plan.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print("Planned %d files, %d functions and %d required ranges." %
          (len(result["files"]), len(result["functions"]), len(result["required"])))


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "plan":
        try:
            plan(sys.argv[2])
        except (OSError, ValueError, KeyError, TypeError, Refused) as e:
            raise SystemExit("Refused: %s" % e)
        return
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    try:
        model = checked(sys.argv[1])
    except Refused as e:
        raise SystemExit("Refused: %s" % e)
    c = model["counts"]
    print("Passed. %d lines: %d read closely, %d skim, %d can probably be approved unread. %d links point at real lines."
          % (model["totals"]["lines"], c["close"], c["skim"], c["unread"], len(model["links"])))


if __name__ == "__main__":
    main()
