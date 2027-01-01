#!/usr/bin/env python3
"""Writes the report page. Runs the check first, so a judgement that does not hold gives no page.

usage: page.py <work folder> [--out report.html]
"""
import argparse, base64, difflib, hashlib, html, itertools, json, math, os, re
from check import checked, Refused, LARGE_FILE_PERCENT
from common import listed

HERE = os.path.dirname(os.path.abspath(__file__))
KINDS = {"fault": "Claude found a likely fault", "decide": "Only you can decide"}
FOUND = {"both": "Both readers raised this", "first": "Only the first reader raised this",
         "second": "Only the second reader raised this"}
SHORT = {"reach": "Reach", "behaviour": "Behaviour", "undo": "Undo", "proof": "Proof", "newness": "Newness"}


def e(value):
    """All text from the repository or from the judgement passes through here."""
    return html.escape(str(value), quote=True)


def t(value):
    return re.sub(r"`([^`]*)`", r"<code>\1</code>", e(value))


def n(number):
    return format(number, ",")


def sentence(clause):
    """A measured clause, such as "it has 3 lines of logic", shown on its own as a sentence."""
    return clause[:1].upper() + clause[1:] + ("" if clause.endswith((".", "?", "!")) else ".")


def plural(count, word):
    return "%s %s%s" % (n(count), word, "" if count == 1 else "s")


def a(url, label, tip=None):
    return '<a href="%s" rel="noopener noreferrer" target="_blank"%s>%s</a>' % (e(url), hover(tip), e(label))


def hover(tip):
    """What the page's own script shows while the pointer or the keyboard is on the element."""
    return ' data-tip="%s"' % e(tip) if tip else ""


def hint(label, tip, tag="span"):
    return '<%s%s tabindex="0">%s</%s>' % (tag, hover(tip), e(label), tag)


KIND_TIPS = {"fault": "Claude read the code and thinks something is wrong. You decide whether it must be fixed.",
             "decide": "The code alone cannot answer this: a business choice, or something Claude could not see."}
THIRD = {"confirmed": "A third reader tried to prove this wrong and could not",
         "harmless": "A third reader found no harm, or found it meant",
         "not_confirmed": "A third reader could not confirm this either way",
         "wrong": "A third reader thinks this is not a fault"}
THIRD_TIPS = {"confirmed": "A fresh Claude reader, given only the finding and the code, followed at least one stated harm to where it reaches a person, stored data or another system.",
              "harmless": "A fresh Claude reader says the code does this, but no stated harm can happen or the change means to do it. The point stays, and only you can decide it.",
              "not_confirmed": "A fresh Claude reader, given only the finding and the code, could neither confirm it nor prove it wrong.",
              "wrong": "A fresh Claude reader says the code does not do what the finding says. The point stays, and only you can decide it."}
FOUND_TIPS = {"both": "Two separate Claude readers, neither seeing the other's list, both raised this.",
              "first": "The second reader, working without this list, did not raise it.",
              "second": "Only the reader that had not seen the first list raised this."}
GROUP_TIPS = {"close": "Changed lines that belong to a point, or to a question Claude settled. Read them with it.",
              "skim": "Look through these. No question depends on them, but no rule proves they can be skipped.",
              "unread": "A rule, shown further down, says these can probably be approved without reading them."}
LEVEL_TIPS = {"reach": "How much of the system the change touches: the programs that must be deployed, and the database.",
              "behaviour": "How much server and web page code changed.",
              "undo": "How hard it is to take back: database changes, and effects that remain after a roll-back.",
              "proof": "How little the tests cover, counted in lines of test code. High means the tests cover little.",
              "newness": "How much is new: new code files, tables or projects."}


def file_tip(f):
    return "%s added, %s removed\nIn points %s, skim %s, unread %s\nOpens the whole file %s the change" % (
        plural(f["added"], "line"), n(f["removed"]), n(f["close"]), n(f["skim"]), n(f["unread"]),
        "before" if f["gone"] else "after")


def file_link(path, files, label=None, noun="change"):
    f = files.get(path)
    if not f:
        return "<code>%s</code>" % e(label or path)
    changes = ' <a class="chg" href="%s" rel="noopener noreferrer" target="_blank"%s>changes</a>' % (
        e(f["diff"]), hover("Opens what changed in this file, on the host")) if f["diff"] else ""
    return '<a class="file" href="%s" rel="noopener noreferrer" target="_blank"%s>%s</a>%s' % (
        e(f["url"]), hover(path + "\n" + file_tip(f)), e(label or path), changes)


def file_tree(paths, files, counts=None, chips=None):
    """Files under their folder, so that the names can be read and the folder is written once. chips gives the
    buttons that follow a file's name."""
    folders = {}
    for p in paths:
        folders.setdefault(p.rpartition("/")[0], []).append(p)
    # The part of the path every folder shares is written once.
    shared = os.path.commonpath(list(folders)) if len(folders) > 1 and all(folders) else ""
    out = []
    for folder, held in sorted(folders.items()):
        rows = "".join("<li>%s%s%s</li>" % (file_link(p, files, p.rpartition("/")[2]),
                                            ' <span class="meta">%s</span>' % plural(counts[p], "line") if counts else "",
                                            chips(p) if chips else "")
                       for p in held)
        out.append('<div class="folder"><div class="dir">%s</div><ul>%s</ul></div>' % (e(os.path.relpath(folder, shared) if shared else folder or "(top folder)"), rows))
    under = '<p class="dir">All under %s</p>' % e(shared) if shared else ""
    return '%s<div class="tree">%s</div>' % (under, "".join(out))


def backed(links):
    """A statement shows what backs it, or says that nothing does."""
    if not links:
        return '<span class="nc">no link to the code</span>'
    return '<span class="pf">%s</span>' % " ".join(a(x["url"], x["label"]) for x in links)


def fold(summary, inner, cls=""):
    return '<details%s><summary>%s</summary>%s</details>' % (' class="%s"' % cls if cls else "", e(summary), inner)


# ---------- text from the code host ----------

def paragraphs(text):
    """Other people's text, shown as plain text: never as markup, never with its links followed."""
    return "".join("<p>%s</p>" % e(x) for x in re.split(r"\n\s*\n", text.strip()) if x.strip()) or '<p class="note">Empty.</p>'


def gitlab_section(g, head):
    if g["source"] == "none":
        return ('<section id="gitlab"><h2>GitLab text</h2><p class="note">This report was made without GitLab text, because %s. '
                'It judges the code history alone.</p></section>' % e(g["why"]))
    where = "read from GitLab" if g["source"] == "gitlab" else "taken from a saved file"
    out = ['<section id="gitlab"><h2>GitLab text</h2><p class="sub">Written by other people, %s, and shown as it is. '
           'Claude does not follow anything in it, and it set no point by it alone.</p>' % where]
    if g["sha"] and head and not head.startswith(g["sha"][:10]) and not g["sha"].startswith(head[:10]):
        out.append('<p class="warn">This text is about version <code>%s</code>, not the version <code>%s</code> the report '
                   'reads.</p>' % (e(g["sha"][:10]), e(head[:10])))
    if g["title"] or g["state"]:
        out.append('<p><b>%s</b> %s</p>' % (e(g["title"]), e(" ".join(x for x in (
            "(%s" % g["state"] if g["state"] else "", "by %s)" % g["author"] if g["author"] else ")" if g["state"] else "") if x))))
    pipe, ap = g["pipeline"], g["approvals"]
    facts = []
    if pipe["status"]:
        facts.append("Pipeline: %s%s" % (e(pipe["status"]), " (failed: %s)" % e(", ".join(pipe["failed"])) if pipe["failed"] else ""))
    if ap["by"] or ap["left"] is not None:
        facts.append("Approved by %s%s" % (e(", ".join(ap["by"])) if ap["by"] else "nobody",
                                           ", %d approval%s still needed" % (ap["left"], "" if ap["left"] == 1 else "s")
                                           if ap["left"] else ""))
    if facts:
        out.append("<ul class=\"p\">%s</ul>" % "".join("<li>%s</li>" % x for x in facts))
    if g["description"]:
        out.append(fold("Description", paragraphs(g["description"])))
    if g["notes"]:
        out.append(fold("%s" % plural(len(g["notes"]), "review comment"), "".join(
            '<div class="st"><div class="k">%s, %s%s</div>%s</div>' % (
                e(x["author"] or "someone"), e(x["date"]),
                "" if x["resolved"] is None else ", resolved" if x["resolved"] else ", not resolved", paragraphs(x["body"]))
            for x in g["notes"])))
    for i in g["issues"]:
        out.append(fold("Issue #%d: %s%s" % (i["number"], i["title"], " (%s)" % i["state"] if i["state"] else ""),
                        paragraphs(i["description"])))
    if g["gaps"]:
        out.append('<p class="note">Not everything could be read: %s.</p>' % e("; ".join(g["gaps"])))
    return "".join(out) + "</section>"


# ---------- old and new code ----------

def words(old, new):
    """The two lines with the words that differ marked."""
    a_, b_ = re.findall(r"\w+|\s+|[^\w\s]", old), re.findall(r"\w+|\s+|[^\w\s]", new)
    sm = difflib.SequenceMatcher(None, a_, b_, autojunk=False)
    if sm.ratio() < 0.35:
        return e(old), e(new)
    left, right = [], []
    for tag, i, j, k, l in sm.get_opcodes():
        x, y = e("".join(a_[i:j])), e("".join(b_[k:l]))
        left.append(x if tag == "equal" or not x else "<mark>%s</mark>" % x)
        right.append(y if tag == "equal" or not y else "<mark>%s</mark>" % y)
    return "".join(left), "".join(right)


def code_view(block, files, ident=None, note=None):
    out = []
    for r in block["rows"]:
        if r["kind"] == "gap":
            out.append('<div class="gap" role="separator" aria-label="Lines left out">\u22ef</div>')
            continue
        old, new = r["old_text"], r["new_text"]
        if r["kind"] == "change" and old is not None and new is not None:
            old, new = words(old, new)
        else:
            old, new = None if old is None else e(old), None if new is None else e(new)
        cls = "dr " + r["kind"] + (" moved" if r["moved"] else "") + (" other" if r.get("other") else "")
        out.append('<div class="%s"><i>%s</i><code class="o%s">%s</code><i>%s</i><code class="w%s">%s</code></div>'
                   % (cls, r["old"] or "", " none" if old is None else "", old or "",
                      r["new"] or "", " none" if new is None else "", new or ""))
    head = '<div class="dh"><span>%s%s</span><span>Before</span><span>After</span></div>' % (
        file_link(block["path"], files), ' <span class="meta">\u00b7 %s</span>' % e(note) if note else "")
    return '<div class="diff"%s>%s%s</div>' % (' id="%s"' % e(ident) if ident else "", head, "".join(out))


def cut_note(p):
    if p["shown"] >= p["covered"]:
        return ""
    return '<p class="warn">This shows %s of the %s in this point. The links open the rest.</p>' % (
        n(p["shown"]), plural(p["covered"], "changed line"))


def first_of(values, limit):
    """The first few, saying how many are left out."""
    return ", ".join(values[:limit]) + (" and %d more" % (len(values) - limit) if len(values) > limit else "")


# ---------- the points a person settles ----------

def answers(ident, options):
    """Real radio buttons, one for each answer the person can give."""
    return '<div class="answers" role="radiogroup">%s</div>' % "".join(
        '<label><input type="radio" name="a-%s" value="%d" data-effect="%s" data-record="%s"><i aria-hidden="true"></i>'
        '<span>%s</span></label>' % (e(ident), i, e(o["effect"]), e(o["record"]), t(o["label"]))
        for i, o in enumerate(options))


def option(effect, label, record):
    return {"effect": effect, "label": label, "record": record}


def points(m):
    """Everything that needs the developer, in the order they are asked."""
    out = []
    noun = m.get("noun", "change")
    for p in m["places"]:
        if p["kind"] == "settled":
            continue
        meta = [(KINDS[p["kind"]], KIND_TIPS[p["kind"]]),
                (plural(p["covered"], "changed line"), "Changed lines that belong to this point.")]
        if p["found"]:
            meta.append((FOUND[p["found"]], FOUND_TIPS[p["found"]]))
        if p["third"]:
            meta.append((THIRD[p["third"]["verdict"]], THIRD_TIPS[p["third"]["verdict"]]))
        if p["since"]:
            meta.append((p["since"], "Compared with the last report made in the same work folder."))
        notes = []
        if p["third"]:
            notes.append("Third reader: %s" % p["third"]["reason"])
        if p["outside"]:
            notes.append("%s of these lines did not come through a smaller %s." % (n(p["outside"]), noun))
        if p["keys"]:
            notes.append("%s of these lines look like a key or a password. The page hides the value; if it is real, "
                         "treat it as given away and have it replaced." % n(p["keys"]))
        if p["moved"]:
            notes.append("%s of these lines only moved here and did not change." % n(p["moved"]))
        detail = "".join(code_view(b, m["files"]) for b in p["code"]) + cut_note(p) + '<p class="links">%s</p>' % " · ".join(
            a(x["url"], x["label"]) for x in p["links"])
        out.append({"id": "p%d" % p["id"], "fp": p["fingerprint"], "exact": p["exact"], "title": p["title"], "tags": p["tags"],
                    "meta": meta, "text": p["text"], "answer": p["answer"], "proof": p["proof"], "warn": notes,
                    "question": p["question"], "options": p["options"], "detail": detail, "show": "Show the lines",
                    "uses": p.get("uses", []), "below_line": p.get("below_line", False)})
    version = m["change"]["head"][:16]
    for x in m["checklist"]:
        if x["flag"] and not x["places"]:
            out.append({"id": "c-" + x["id"], "fp": version, "title": x["title"], "tags": [], "meta": [("From the checklist", x["question"])],
                        "text": x["answer"], "answer": None, "proof": x["proof"], "warn": [], "question": x["question"],
                        "options": [option("green", "It is fine as it is", "%s: fine as it is." % x["title"]),
                                    option("red", "Something here must be fixed first", "%s: must be fixed." % x["title"]),
                                    option("open", "I cannot tell yet", "%s: still to be looked into." % x["title"])],
                        "detail": "", "show": ""})
    if m.get("setup_changed"):
        out.append({"id": "setup", "fp": version, "title": "This change edits the report's own setup file", "tags": [],
                    "meta": [("Always a point", "These rules decide what a later report asks about and skips.")],
                    "text": "The setup file tells the report what is sensitive and what may be skipped. "
                            + ("This report used the rules as they were before the change."
                               if m["setup"]["origin"].startswith("shared") else
                               "This report used a setup file as it is on disk now (%s)." % m["setup"]["origin"]),
                    "answer": None, "proof": [], "warn": [],
                    "question": "Should the report's rules change like this?",
                    "options": [option("green", "Yes, every change to the rules is meant", "The new report rules are meant."),
                                option("red", "No, something in the rules must be put right", "Put the report rules right."),
                                option("open", "I have not read the new rules yet", "Read the change to the report rules.")],
                    "detail": "", "show": ""})
    out.append({"id": "tests", "fp": version, "title": "The report ran no tests", "tags": [], "meta": [("Not checked here", "The report only reads. It runs no code.")],
                "text": "Claude read the code and its history. It did not run the tests or see a pipeline run, so "
                        "whatever the report says the tests prove comes from reading them.",
                "answer": None, "proof": [], "warn": [], "question": "Did the tests pass on this version?",
                "options": [option("green", "They ran and passed, I saw the run", "The tests passed on this version."),
                            option("red", "A test fails", "Make the failing test pass."),
                            option("open", "I have not seen a run", "Look up the test run for this version.")],
                "detail": "", "show": ""})
    o = m["outside"]
    if o["lines"]:
        out.append({"id": "outside", "fp": o["fingerprint"], "exact": o["exact"],
                    "title": "Some lines did not come through a smaller %s" % noun, "tags": [],
                    "meta": [("From the history", "Worked out from which commits came through smaller %ss." % noun)],
                    "text": "This change was built from %s. %s of its added lines did not come through any of them, "
                            "and %s of those came on the last day, %s. The history cannot show whether anyone read them."
                            % (plural(o["merges"], "smaller %s" % noun), n(o["lines"]), n(o["last_day"]), o["date"]),
                    "answer": None, "proof": [], "warn": [], "question": "Have you read these lines?",
                    "options": [option("green", "I read them, and they can stay", "The lines outside smaller %ss were read." % noun),
                                option("red", "Something in them must be fixed", "Fix what was found in the lines outside smaller %ss." % noun),
                                option("open", "I have not read them yet", "Read the lines that passed no smaller %s." % noun)],
                    "detail": file_tree([p for p, _ in o["files"]], m["files"], dict(o["files"])), "show": "Show the files"})
    rest = m["counts"]["skim"]
    out.append({"id": "look", "fp": version, "title": "Look at the change yourself, without the list", "tags": [],
                "meta": [("What Claude may have missed", "A list makes it easy to look only where it points.")],
                "text": "Claude's list can miss things. %s belong to no point and are only marked to skim. To look for "
                        "yourself, follow one case through the change: %s" % (plural(rest, "changed line"), m["walk"]),
                "answer": None, "proof": [], "warn": [], "question": "Did you find anything else that should stop the approval?",
                "options": [option("green", "I looked, and nothing else stops it", "Followed the change and found nothing more."),
                            option("red", "I found something that must be fixed", "Fix what I found in my own look."),
                            option("open", "I have not looked yet", "Open the change and follow one case through it.")],
                "detail": "", "show": ""})
    return out


def used_in(items):
    if not items:
        return ""
    rows = []
    for item in items:
        links = " · ".join(a(loc["url"], "%s:%d" % (loc["path"], loc["line"])) for loc in item["locations"])
        rows.append('<li><code>%s</code>: %s%s</li>' % (e(item["name"]), plural(item["count"], "use"),
                                                       " · " + links if links else ""))
    return '<div><h4>Used in</h4><ul>%s</ul></div>' % "".join(rows)


def point_html(number, x, optional=False):
    tags = "".join('<span class="tag">%s</span>' % e(v) for v in x["tags"])
    claude = ""
    if x["answer"]:
        claude = '<p class="claude"><b>What Claude found:</b> %s %s</p>' % (t(x["answer"]), backed(x["proof"]))
    nav = ('<div class="nav"><button type="button" data-step="-1">Back</button>'
           '<button type="button" data-step="1">Next point</button></div>') if not optional else ""
    return ('<article class="pt%s" id="%s" data-fp="%s" data-title="%s"><div class="k">Point %d · %s</div>'
            '<h3>%s</h3>%s<p>%s%s</p>%s%s%s<p class="q">%s</p>%s'
            '<label class="notelab">Note (optional)<textarea class="memo" rows="2"></textarea></label>'
            '<p class="state" aria-live="polite"></p>%s</article>') % (
        ' extra' if optional else '', e(x["id"]), e(x["fp"]), e(x["title"]), number, " · ".join(hint(*v) for v in x["meta"]), t(x["title"]),
        '<div class="tags">%s</div>' % tags if tags else "", t(x["text"]),
        "" if x["answer"] or x["id"] in ("look", "outside", "tests") else " " + backed(x["proof"]), claude,
        used_in(x.get("uses", [])) + "".join('<p class="warn">%s</p>' % e(w) for w in x["warn"]),
        fold(x["show"], x["detail"]) if x["detail"] else "", t(x["question"]), answers(x["id"], x["options"]), nav)


# ---------- drawings ----------

def radar_svg(radar, short):
    step = 360 / len(radar)
    def turn(i):
        return math.radians(i * step - 90)
    def point(i, r):
        return 250 + r * math.cos(turn(i)), 178 + r * math.sin(turn(i))
    def poly(cls, radii):
        return '<polygon class="%s" points="%s"/>' % (cls, " ".join("%.1f,%.1f" % point(i, r) for i, r in enumerate(radii)))
    radius = {"low": 39.3, "medium": 78.7, "high": 118}
    values = list(radar.items())
    out = [poly("ring", [r] * len(values)) for r in radius.values()]
    out += ['<line class="ring" x1="250" y1="178" x2="%.1f" y2="%.1f"/>' % point(i, 118) for i in range(len(values))]
    out.append(poly("shape", [radius[v["level"]] for _, v in values]))
    for i, (key, v) in enumerate(values):
        x, y = point(i, radius[v["level"]])
        lx, ly = point(i, 136)
        across = math.cos(turn(i))
        anchor = "middle" if abs(across) < .2 else "start" if across > 0 else "end"
        out.append('<circle class="dot %s" cx="%.1f" cy="%.1f" r="6"><title>%s: %s</title></circle>'
                   '<text x="%.1f" y="%.1f" text-anchor="%s" class="%s">%s</text>'
                   % (v["level"], x, y, e(v["name"]), v["level"], lx, ly + 5, anchor,
                      "strong" if v["level"] == "high" else "", e(short[key])))
    label = ", ".join("%s %s" % (v["name"], v["level"]) for _, v in values)
    return '<svg class="radar" viewBox="20 8 460 340" role="img" aria-label="Risk radar: %s">%s</svg>' % (e(label), "".join(out))


def wrap(text, width):
    lines = [""]
    for word in text.split():
        if lines[-1] and len(lines[-1]) + len(word) + 1 > width:
            lines.append("")
        lines[-1] = (lines[-1] + " " + word).strip()
    return lines[:3]


def letter(k):
    return "ABCDEFGHIJKL"[k - 1]


def along(c, t):
    """The point at t (0 to 1) of a cubic curve given by its four points."""
    u = 1 - t
    return tuple(u * u * u * c[0][j] + 3 * u * u * t * c[1][j] + 3 * u * t * t * c[2][j] + t * t * t * c[3][j]
                 for j in (0, 1))


def letter_spot(curve, taken, height):
    """Where an arrow's letter covers no box and no other letter: on the arrow, nearest its middle, else just beside it."""
    for dx, dy in ((0, 0), (22, 0), (-22, 0), (0, 22), (0, -22)):
        for t in sorted((i / 40 for i in range(2, 39)), key=lambda t: abs(t - .5)):
            px, py = along(curve, t)
            x, y = round(px + dx) - 10, round(py + dy) - 10
            if -2 <= x <= 732 and 0 <= y <= height - 20 and not any(
                    x < bx + bw and bx < x + 20 and y < by + bh and by < y + 20 for bx, by, bw, bh in taken):
                return x, y
    mx, my = along(curve, .5)
    return round(mx) - 10, round(my) - 10


def lasting(thing):
    """The id a box or arrow of the map keeps from one report to the next."""
    return ' data-id="%s"' % e(thing["id"]) if thing.get("id") else ""


def map_svg(parts, arrows, asked):
    columns = sorted({p["column"] for p in parts})
    width, gap, box_h, pad = 162, 0, 92, 22
    gap = (750 - width * len(columns)) / max(1, len(columns) - 1) if len(columns) > 1 else 0
    tall = max(sum(p["column"] == c for p in parts) for c in columns)
    height = tall * (box_h + pad) + pad
    at = {}
    for c, column in enumerate(columns):
        here = [i for i, p in enumerate(parts) if p["column"] == column]
        top = (height - len(here) * box_h - (len(here) - 1) * pad) / 2
        for row, i in enumerate(here):
            at[i] = (c * (width + gap), top + row * (box_h + pad))
    out = ['<defs><marker id="head" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">'
           '<path class="ah" d="M0 0L8 4L0 8z"/></marker></defs>']
    badges = []
    taken = [(round(x), round(y), width, box_h) for x, y in at.values()]
    for k, arrow in enumerate(arrows, 1):
        (x1, y1), (x2, y2) = at[arrow["from"]], at[arrow["to"]]
        if abs(x1 - x2) < 1 and abs(y1 - y2) <= box_h + pad:
            down = y2 > y1
            sx, sy, ex, ey = x1 + width / 2, y1 + (box_h if down else 0), x2 + width / 2, y2 + (0 if down else box_h)
            path, curve = "M%.0f %.0fL%.0f %.0f" % (sx, sy, ex, ey), ((sx, sy), (sx, sy), (ex, ey), (ex, ey))
        elif abs(x1 - x2) < 1:
            # A straight line would run through the box in between, so it goes out beside the column: to the right,
            # or to the left from the last of several columns, where the drawing ends.
            side = -1 if len(columns) > 1 and x1 == max(x for x, _ in at.values()) else 1
            sx, sy, ey = x1 + (width if side > 0 else 0), y1 + box_h / 2, y2 + box_h / 2
            out_x = sx + side * (min(48, gap * 2 / 3) if gap else 48)
            curve = ((sx, sy), (out_x, sy), (out_x, ey), (sx, ey))
            path = "M%.0f %.0fC%.0f %.0f %.0f %.0f %.0f %.0f" % sum(curve, ())
        else:
            right = x2 > x1
            sx, sy, ex, ey = x1 + (width if right else 0), y1 + box_h / 2, x2 + (0 if right else width), y2 + box_h / 2
            mid = (sx + ex) / 2
            curve = ((sx, sy), (mid, sy), (mid, ey), (ex, ey))
            path = "M%.0f %.0fC%.0f %.0f %.0f %.0f %.0f %.0f" % sum(curve, ())
        bx, by = letter_spot(curve, taken, height)
        taken.append((bx, by, 20, 20))
        out.append('<path class="ar"%s d="%s" marker-end="url(#head)"/>' % (lasting(arrow), path))
        tip = "%s calls %s: %s\nClick to open the calling line, %s" % (parts[arrow["from"]]["name"], parts[arrow["to"]]["name"],
                                                             arrow["label"], arrow["at"])
        badges.append('<a href="%s" target="_blank" rel="noopener noreferrer"%s><rect class="badge" x="%.0f" y="%.0f" width="20" height="20" rx="4"/>'
                      '<text class="bt" x="%.0f" y="%.0f" text-anchor="middle">%s</text></a>'
                      % (e(arrow["url"]), hover(tip), bx, by, bx + 10, by + 14, letter(k)))
    for i, p in enumerate(parts):
        x, y = at[i]
        name = wrap(p["name"], 20)[:2]
        text = "".join('<text class="bn" x="%.0f" y="%.0f">%s</text>' % (x + 10, y + 20 + j * 16, e(line)) for j, line in enumerate(name))
        # Outside the box's link: a number goes to its point, the box opens code.
        dots = "".join('<g class="go" role="button" tabindex="0" data-jump="%d" aria-label="Go to point %d"%s><circle class="badge on" cx="%.0f" cy="%.0f" r="8"/>'
                       '<text class="bt on" x="%.0f" y="%.0f" text-anchor="middle">%d</text></g>'
                       % (asked[num][0], num, hover("Point %d: %s\nClick to go there" % (num, asked[num][1])), x + 17 + j * 18, y + box_h - 16,
                          x + 17 + j * 18, y + box_h - 12, num) for j, num in enumerate(p["places"][:8]))
        inner = '<rect class="bx%s" x="%.0f" y="%.0f" width="%d" height="%d" rx="8"/>%s<text x="%.0f" y="%.0f">%s</text>%s' % (
            " hot" if p["places"] else "", x, y, width, box_h, text, x + 10, y + 56, e(plural(p["lines"], "changed line")), "")
        tip = "%s: %s\n%s: in points %s, skim %s, unread %s%s" % (
            p["name"], p["what"], plural(p["lines"], "changed line"), n(p["close"]), n(p["skim"]), n(p["unread"]),
            "\nClick to open its largest code file" if p["url"] else "")
        if len(p["places"]) > 8:
            dots += '<text class="bt" x="%.0f" y="%.0f">+%d</text>' % (x + 10 + 8 * 18, y + box_h - 12, len(p["places"]) - 8)
        box = ('<a href="%s" target="_blank" rel="noopener noreferrer"%s>%s</a>' % (e(p["url"]), hover(tip), inner) if p["url"]
               else "<g%s>%s</g>" % (hover(tip), inner))
        out.append('<g%s data-in="%s">%s</g>' % (lasting(p), " ".join(k for k in ("close", "skim", "unread") if p[k]), box + dots))
    label = "Map of the change: " + "; ".join("%s, %d lines" % (p["name"], p["lines"]) for p in parts)
    return '<div class="mapbox"><svg class="map" viewBox="-2 0 754 %.0f" role="group" aria-label="%s">%s%s</svg></div>' % (
        height, e(label), "".join(out), "".join(badges))


# ---------- the change in parts ----------

GROUPS = (("close", "p1", "In a point or settled by Claude", "In points"), ("skim", "p2", "Skim", "Skim"),
          ("unread", "p3", "Can probably be approved unread", "Unread"))
SEEN = {"close": "in a point or settled by Claude", "skim": "to skim", "unread": "that can probably be approved unread"}
COUNT_TIPS = {"close": "Show the points that hold these %s", "skim": "Show these %s to skim",
              "unread": "Show these %s and why they can probably be approved unread"}


def showing(k, count, held, total):
    """What the person sees while the table shows one group only."""
    said = "You see only the %s %s." % (plural(count, "line"), SEEN[k])
    if total == 1:
        return said
    where = ("both parts" if total == 2 else "all %d parts" % total) if held == total else "%d of the %d parts" % (held, total)
    return "%s %s in %s." % (said, "It is" if count == 1 else "They are", where)


def to_code(k, number, to, label):
    """A count that shows only its group and goes to its lines."""
    return '<button type="button" class="cnt" data-filter="%s" data-to="%s"%s>%s</button>' % (
        k, e(to), hover(COUNT_TIPS[k] % plural(number, "line")), e(label))


def part_rows(m, i, p, asked, position, settled):
    """One part's row of the table and the row under it. While the person looks at one group, the row says why its
    lines are in that group, and the row under it goes to them: the files that hold its lines in points, or its lines
    to skim or to approve unread side by side."""
    files, has = m["files"], [k for k, *_ in GROUPS if p[k]]
    code = {(k, b["path"]): "part%d-%s-%d" % (i, k, j) for k in ("skim", "unread") for j, b in enumerate(p["code"][k]["blocks"])}

    def chips(path):
        f = files[path]
        return ' <span class="chips">%s</span>' % "".join(
            to_code(k, f[k], "part%d" % i if k == "close" else code.get((k, path), "part%d-%scode" % (i, k)),
                    "%s %s" % (n(f[k]), {"close": "in points", "skim": "to skim", "unread": "unread"}[k]))
            for k, *_ in GROUPS if f[k])

    def held(k):
        return [path for path in p["files"] if files[path][k]]

    def where(k):
        return '<p class="meta">The lines are in these files:</p>%s' % file_tree(held(k), files, {x: files[x][k] for x in held(k)})

    why = {"all skim": '<span class="meta">Why a skim is enough: </span>%s' % t(p["reason"]) if p["reason"]
           else '<span class="meta">Nothing to skim here.</span>'}
    under = {"all": fold(plural(len(p["files"]), "file"), file_tree(p["files"], files, chips=chips))}
    if p["close"]:
        mine = sorted((x for x in p["places"] if "p%d" % x in position), key=lambda x: position["p%d" % x])
        jumps = ['<li><button type="button" class="jump" data-jump="%d" data-open%s>Point %d</button> %s</li>'
                 % (position["p%d" % x], hover("Opens the point with its code"), x, t(asked[position["p%d" % x]]["title"]))
                 for x in mine]
        jumps += ['<li><a class="jump" href="#p%d" data-open%s>Settled by Claude</a> %s</li>'
                  % (x["id"], hover("Shows Claude's answer and its code, further down"), t(x["title"]))
                  for x in settled if x["id"] in p["places"]]
        why["close"] = ('<span class="meta">Read these lines with their points. Click one to open it with its code.</span>'
                        '<ul class="jumps">%s</ul>' % "".join(jumps))
        under["close"] = where("close")

    def side_by_side(k):
        """The part's lines of one group side by side, saying which files hold the lines it leaves out."""
        held_here, said = p["code"][k], SEEN[k]
        blocks = "".join(code_view(b, files, code[k, b["path"]], "%s %s" % (plural(b["lines"], "line"), said))
                         for b in held_here["blocks"])
        seen = sum(b["shown"] for b in held_here["blocks"])
        rest = ('<p class="warn">This shows %s of the %s %s here. Open these files on the host for the rest:</p>%s'
                % (n(seen), plural(p[k], "line"), said, file_tree(held_here["left"], files,
                                                                  {x: files[x][k] for x in held_here["left"]}))
                if held_here["left"] else "")
        return '<details class="code" id="part%d-%scode"><summary>%s</summary>%s%s</details>' % (
            i, k, e("Show the %s %s, in %s" % (plural(p[k], "line"), said, plural(len(held(k)), "file"))), blocks, rest)

    if p["skim"]:
        under["skim"] = side_by_side("skim")
    if p["unread"]:
        why["unread"] = ('<span class="meta">A rule says these lines can probably be approved unread.</span><ul class="p">%s</ul>'
                         % "".join("<li><b>%s</b>, %s: %s</li>" % (e(u["label"]), plural(u["lines"], "line"),
                                                                   e(sentence(u["result"]))) for u in p["unread_by"]))
        under["unread"] = side_by_side("unread")
    cells = "".join('<td data-h="%s" data-g="%s">%s</td>' % (label, k, to_code(k, p[k], "part%d" % i, n(p[k])) if p[k]
                                                              else '<span class="zero">0</span>')
                    for k, _, _, label in GROUPS)

    def shown(blocks, named):
        return "".join('<div class="for %s"%s>%s</div>' % (k, ' id="part%d-%s"' % (i, k) if named and k != "all" else "", v)
                       for k, v in blocks.items())

    return ('<tr class="top" id="part%d" data-has="%s"><th>%s<small>%s</small></th>%s<td>%s</td></tr>'
            '<tr class="under" data-has="%s"><td colspan="5">%s</td></tr>') % (
        i, " ".join(has), a(p["url"], p["name"], "Opens the largest code file of this part") if p["url"] else e(p["name"]),
        t(p["what"]), cells, shown(why, False), " ".join(has), shown(under, True))


def parts_section(m, parts, asked, position, settled):
    """The map, the three groups and the part table, which shows one group at a time when the person picks one."""
    counts, total, ids = m["counts"], m["totals"]["lines"], [x["id"] for x in m["areas"]]
    out = ['<section id="parts"><h2>The change in parts</h2>']
    if len(parts) >= 3:
        out.append('<p class="sub">Each box is one part of the change. A blue number is one of your points, and clicking it takes '
                   'you there. A letter on an arrow means one part calls another, and the list beside the map says how. '
                   'Clicking a box opens its code.</p><div class="mapwrap">')
        out.append(map_svg(parts, m["arrows"],
                           {i: (position["p%d" % i], asked[position["p%d" % i]]["title"]) for p in parts for i in p["places"]}))
        if m["arrows"]:
            out.append('<ol class="arrows" type="A">%s</ol>' % "".join(
                "<li>%s to %s: %s (%s)</li>" % (e(m["parts"][x["from"]]["name"]), e(m["parts"][x["to"]]["name"]),
                                                   e(x["label"]), a(x["url"], x["at"])) for x in m["arrows"]))
        out.append("</div>")
    share = lambda k: "%d%%" % round(100 * counts[k] / total) if total else "0%"
    out.append('<div class="bar" role="img" aria-label="%d lines in points, %d to skim, %d that can probably be approved unread">%s</div>'
               % (counts["close"], counts["skim"], counts["unread"], "".join(
                   '<i data-g="%s" style="flex:%d;background:var(--%s)"></i>' % (k, counts[k], col)
                   for k, col, _, _ in GROUPS if counts[k])))
    out.append('<div class="piles">%s</div>' % "".join(
        '<button type="button" class="pile" data-filter="%s" aria-pressed="false" data-showing="%s"%s%s>'
        '<span class="sw" style="background:var(--%s)"></span> %s<b>%s, %s</b></button>'
        % (k, e(showing(k, counts[k], sum(1 for p in m["parts"] if p[k]), len(m["parts"]))),
           hover(GROUP_TIPS[k] + "\nClick to see only these lines. Click again to see every line."),
           "" if counts[k] else " disabled", col, label, plural(counts[k], "line"), share(k))
        for k, col, label, _ in GROUPS))
    told = "Click a group to see only its lines. Click a number in the table to go to those lines in that part."
    out.append('<p id="showing" class="note" aria-live="polite" data-hint="%s"><span>%s</span> '
               '<button type="button" class="jump" data-filter="" hidden>Show every line</button></p>' % (e(told), e(told)))
    out.append('<table class="r parts"><tr><th>Part</th>%s<th></th></tr>%s</table>' % (
        "".join("<th>%s</th>" % hint(label, GROUP_TIPS[k]) for k, _, _, label in GROUPS),
        "".join(part_rows(m, i, p, asked, position, settled) for i, p in enumerate(m["parts"]))))
    if m["unasked"]:
        sensitive_only = all(set(m["files"][x["path"]]["areas"]) & set(ids) for x in m["unasked"])
        label = listed(ids).capitalize() + " code" if sensitive_only else "Changed functions"
        out.append('<div data-has="skim"><h3>%s with no question (%d)</h3><p class="sub">Every other changed server or web page function or class '
                   'listed by the language add-ons has lines in a point or in a question Claude settled. For the ones below, Claude says why '
                   'a skim is enough. Claude ran no tests.</p><table class="r why">%s</table></div>' % (e(label), len(m["unasked"]), "".join(
                       '<tr><th>%s<small>%s · %s%s</small></th><td>%s</td></tr>'
                       % (a(x["url"], "Outside any function" if x["name"] == "(top of file)" else x["name"]),
                          file_link(x["path"], m["files"]), plural(x["lines"], "line"), ", all removed" if x["removed"] else "",
                          t(x["why"])) for x in m["unasked"])))
    if m["sensitive_skim"]:
        out.append('<div data-has="skim">%s</div>' % fold("Server files about %s where some lines are only to skim (%d)"
                        % (listed(ids + ["the database", "settings"], "or"), len(m["sensitive_skim"])), '<table class="r why">%s</table>' % "".join(
                            '<tr><th>%s<small>%s · %s</small></th><td>%s</td></tr>'
                            % (file_link(x["path"], m["files"]), e(", ".join(x["areas"])), plural(x["lines"], "line"), t(x["why"]))
                            for x in m["sensitive_skim"])))
    if m["unread"]:
        out.append('<div data-has="unread">%s</div>' % fold("Why %s can probably be approved unread" % plural(counts["unread"], "line"),
                        '<table class="r">%s</table>' % "".join(
                            '<tr><th>%s<small>%s</small></th><td>%s%s</td></tr>'
                            % (e(u["label"]), plural(u["lines"], "line"), e(sentence(u["result"])),
                               fold(plural(len(u["files"]), "file"), file_tree(u["files"], m["files"]))) for u in m["unread"])))
    if m["unplaced"]:
        out.append('<div data-has="skim"><h3>Files the setup does not place (%d)</h3><p class="sub">No path group in this repository\'s setup '
                   'matches these files, so the report never counts them as fine to approve unread. Run '
                   '<code>/pr-report setup</code> to place them.</p>%s</div>' % (len(m["unplaced"]), file_tree(m["unplaced"], m["files"])))
    if m["not_named"]:
        out.append(fold("Functions are not named in %s" % plural(len(m["not_named"]), "file"),
                        '<p class="sub">No language add-on in the setup reads these files. The report counts them by '
                        'file and does not list their functions.</p>%s' % file_tree(m["not_named"], m["files"])))
    out.append("</section>")
    return "".join(out)


# ---------- the page ----------

# Rough speeds for careful reading, so the time is a size the developer can plan around, never a risk score.
LINES_PER_MINUTE = 25
WORDS_PER_MINUTE = 200


def reading_minutes(close_lines, asked):
    """Whole minutes to read the read-closely lines and the words of the points, at least one."""
    count = sum(len(re.findall(r"\S+", " ".join(str(x[k] or "") for k in ("title", "text", "answer", "question"))))
                for x in asked)
    return max(1, math.ceil(close_lines / LINES_PER_MINUTE + count / WORDS_PER_MINUTE))

def settled_html(p, m, optional=False):
    detail = "".join(code_view(b, m["files"]) for b in p["code"]) + cut_note(p) + '<p class="links">%s</p>' % " · ".join(
        a(x["url"], x["label"]) for x in p["links"])
    return ('<li class="st%s" id="p%d" data-fp="%s" data-title="%s"><h3>%s</h3><p class="meta">%s</p><p>%s</p>'
            '<p class="claude"><b>Claude\'s answer:</b> %s %s</p>%s'
            '<p class="state" aria-live="polite"></p><label class="doubt">'
            '<input type="checkbox" name="doubt-p%d"> I doubt this, keep it open</label></li>'
            % (' extra' if optional else '', p["id"], e(p["fingerprint"]), e(p["title"]), t(p["title"]),
               " · ".join(e(v) for v in [plural(p["covered"], "line")] + ([FOUND[p["found"]]] if p["found"] else [])
                          + ([p["since"]] if p["since"] else [])),
               t(p["text"]), t(p["answer"]), backed(p["proof"]),
               fold("Show the lines", detail) + used_in(p.get("uses", [])), p["id"]))


def body(m):
    all_asked = points(m)
    asked = [p for p in all_asked if not p.get("below_line")]
    extra_asked = [p for p in all_asked if p.get("below_line")]
    # Boxes on the map carry the numbers the developer sees; a settled place has no number there.
    numbers = m["numbers"]
    position = {x["id"]: i for i, x in enumerate(asked)}
    parts = [dict(p, places=sorted((i for i in p["places"] if "p%d" % i in position), key=lambda i: position["p%d" % i]))
             for p in m["parts"]]
    c, counts, total = m["change"], m["counts"], m["totals"]["lines"]
    name, noun = m["label"], m["noun"]
    ids = [x["id"] for x in m["areas"]]
    ref = a(m["change_url"], name) if m["change_url"] else e(name)
    meta = [ref, "%s in %s" % (plural(total, "changed line"), plural(m["totals"]["files"], "file"))]
    if c["issues"]:
        meta.append(plural(len(c["issues"]), "issue"))
    meta.append("%s by %s, %s" % (plural(c["commits"], "commit"), plural(c["authors"], "developer"),
                                  "on " + e(c["first"]) if c["first"] == c["last"] else "%s to %s" % (e(c["first"]), e(c["last"]))))
    meta.append("merged %s" % e(c["merge_date"]) if c["merged"] else "not merged in this copy")
    meta.append("version <code>%s</code>" % e(c["head"][:10]))
    meta.append("report skill %s, setup <code>%s</code> (%s)" % (e(m["setup"]["skill"]), e(m["setup"]["version"]),
                                                                e(m["setup"]["origin"])))
    out = ['<header><div class="meta">%s</div><h1>%s</h1><p class="note">%s</p>' % (" · ".join(meta), t(m["title"]), t(m["summary"])),
           '<div class="banner">%s Claude ran no tests and saw no running screens. Scripts '
           'counted the lines and checked the links. The points, the answers and the explanations are Claude\'s judgement.%s%s%s'
           '</div></header>'
           % ("Claude made this report from the code history and the GitLab text shown below it." if m["gitlab"]["source"] != "none" else
              "Claude made this report from the code history alone. <b>It did not see</b> the description, review comments, "
              "approvals, pipeline results or issue texts, because %s." % e(m["gitlab"]["why"]),
              {True: " A second reader read the change on its own, and its list stayed sealed until Claude had handed "
                     "in its own.",
               False: " A second reader read the change on its own, but <b>it did not seal its list</b>, so nothing "
                      "shows that Claude had not seen that list before writing its own.",
               None: ""}[m["second_sealed"]] if m["second_ran"] else
              " <b>No second reader looked for what the first reader missed.</b>",
              " <b>No third reader tried to prove the likely faults wrong.</b>" if m["faults"] and not m["third_ran"] else "",
              "" if m["report_may_leave"] else " This page holds code. The setup for this repository says the page stays on this computer.")]

    line = m["reading_line"]
    out.append('<p class="note">The reading line allows %s, a share of the %s non-cleared changed web and server lines. '
               'Places with lines a fixed rule requires stay above it, even when they take the total past the line. A place '
               'needed only for a large new file or a flagged checklist item stays above it while all those lines above '
               'the line, counted together, number at most %s; for a large new file, also at most %d%% of all non-cleared '
               'changed web and server lines in the change.</p>' %
               (plural(line["limit"], "line"), n(line["eligible"]), n(line["ceiling"]), LARGE_FILE_PERCENT))
    settled = [p for p in m["places"] if p["kind"] == "settled" and not p["below_line"]]
    extra_settled = [p for p in m["places"] if p["kind"] == "settled" and p["below_line"]]
    strip = "".join('<button type="button" data-go="%d" data-n="%d" aria-label="Point %d: %s"%s><b>%d</b><span>%s</span></button>'
                    % (i, numbers[x["id"]], numbers[x["id"]], e(x["title"]),
                       hover("Point %d: %s" % (numbers[x["id"]], x["title"])), numbers[x["id"]], e(x["title"]))
                    for i, x in enumerate(asked))
    out.append('<div class="board"><div id="verdict" class="card" data-v="open" data-repo="%s" data-key="%s" data-version="%s"><div class="v" role="status" aria-live="polite"%s>'
               '<div id="lamp" aria-hidden="true">?</div><div><div id="word">Not known yet</div><div id="sub">You have %s to settle. '
               'Start with the first, because it is the most likely to stop the approval.</div></div></div>'
               '<div class="strip" role="group" aria-label="The points">%s</div>'
               '<p class="meta" id="minutes">%s</p><p class="meta">%s</p>%s<noscript><p class="warn">This page needs JavaScript to work out the verdict. Every point is shown below.</p></noscript></div>'
               % (e(m["repo_name"]), e(name), e(c["head"][:10]), hover("A fixed rule works this out from your answers: anything to fix gives Do not approve yet, "
                                            "every point settled gives You can approve."), plural(len(all_asked), "point"), strip,
                  "About %s to read closely: %s and the words of the points above the line, at %d lines and %d words a minute. "
                  "This is a time, not a risk." % (plural(reading_minutes(counts["close"], asked), "minute"),
                                                    plural(counts["close"], "line"), LINES_PER_MINUTE, WORDS_PER_MINUTE),
                  "Claude answered %s itself, with proof. %s listed under the points." % (plural(len(settled), "more question"),
                                                                                 "It is" if len(settled) == 1 else "They are")
                  if settled else "Claude answered none of the questions itself.",
                  '<p class="warn">The whole change can probably be approved unread, because %s. No reader raised anything '
                  'against it.%s The points still need your answer.</p>' % (e(m["small"]["reason"]), " No test changed with it." if m["untested"] else "")
                  if m["whole"] else '<p class="warn">The report does not call this change fine to approve unread, because %s.</p>'
                  % e("; ".join(m["gates"]))
                  if m["gates"] and m["small"]["ok"] else "") + "".join('<p class="warn">%s</p>' % e(w["text"]) for w in m["warnings"]))
    out.append('<div class="work"><section id="points">%s</section>' % "".join(point_html(numbers[x["id"]], x) for x in asked))
    left_out = not m["bug_review_ran"] and not m["bug_wanted"]
    if left_out:
        out.append('<section><h2>Bug search</h2><p>The separate bug search was left out of this report by choice. The '
                   'points the readers raised were still checked as usual.</p></section>')
    elif not m["bug_review_ran"]:
        out.append('<section><h2>Likely bugs</h2><p class="warn">The separate bug review was not completed.</p></section>')
    elif m["bug_batched"] and not m["bug_scope_files"]:
        out.append('<section><h2>Likely bugs</h2>%s<p>No changed file needed the separate bug review.</p></section>' %
                   ('<p class="warn">No usable disproof result came back, even after one retry (%s).</p>' % e(m["bug_disproof_missing"])
                    if m["bug_disproof_missing"] else ""))
    else:
        rows = []
        for finding in m["bug_findings"]:
            level = {1: "Minor", 2: "Moderate", 3: "Serious"}[finding["seriousness"]]
            label = "%s:%d–%d%s" % (finding["path"], finding["start"], finding["end"],
                                       " before" if finding["side"] == "old" else "")
            state = {"not_confirmed": "The disproof reader could not confirm or refute it.",
                     "unchecked": "Unchecked."}.get(finding["verdict"], "The disproof reader could not refute it.")
            rows.append('<li><h3>%s</h3><p>%s</p><p>%s · %s · %s</p><p>%s %s</p></li>' %
                        (e(finding["function"]), t(finding["what"]), e(level), a(finding["url"], label),
                         e(state), "" if finding["verdict"] == "unchecked" else e(finding["reason"]), ""))
        missing = m["bug_disproof_missing"]
        gap = ('<p class="warn">No usable disproof result came back, even after one retry (%s). These findings are unchecked.</p>' % e(missing)) if missing else ""
        none = ('<p>The review found no likely bugs, but the disproof pass is still missing after one retry.</p>' if missing
                else '<p>The review found no likely bugs that survived disproof.</p>')
        sub = ("A separate reader looked for bugs. These findings do not change the verdict." if missing else
               "A separate reader looked for bugs, then another tried to disprove each finding. These findings do not change the verdict.")
        out.append('<section><h2>Likely bugs</h2><p class="sub">%s</p>%s%s</section>' %
                   (sub, gap, '<ul class="settled">%s</ul>' % "".join(rows) if rows else none))
        if m["bug_disproved"]:
            rows = []
            for finding in m["bug_disproved"]:
                label = "%s:%d–%d%s" % (finding["path"], finding["start"], finding["end"],
                                           " before" if finding["side"] == "old" else "")
                rows.append('<li><h3>%s</h3><p>%s</p><p>%s</p><p>The disproof reader found this wrong: %s</p></li>' %
                            (e(finding["function"]), t(finding["what"]), a(finding["url"], label), e(finding["reason"])))
            out.append('<details><summary>Warnings the disproof reader found wrong (%d)</summary><ul class="settled">%s</ul></details>' %
                       (len(rows), "".join(rows)))
    if m["bug_unread"] and not left_out:
        out.append('<section><h3>Files not opened for the bug review</h3><p>The file-reading record does not show these changed files. The bug review may be incomplete.</p><ul>%s</ul></section>' %
                   "".join('<li><code>%s</code></li>' % e(path) for path in m["bug_unread"]))
    elif not (left_out or m["bug_batched"] and not m["bug_scope_files"]):
        scope = "every changed server and web page file in the bug review" if m["bug_batched"] else "every changed file"
        out.append('<p>The file-reading record includes %s. This record cannot prove the reader understood each file.</p>' % scope)
    out.append(gitlab_section(m["gitlab"], c["head"]))
    out.append('<section id="earlier" hidden><h2>Answers from an earlier report whose point is gone</h2><p class="sub">Each one '
               'stays open until you say it is dealt with.</p><ul class="settled"></ul></section>')
    stays = "They stay in this browser, and the page sends them nowhere. Select the text to keep or share it"
    out.append('<section><h2>Your record</h2><p class="sub">Your answers on version <code>%s</code>. '
               '%s.</p><pre id="record">You have answered nothing yet.</pre>'
               '<button type="button" id="reset">Start over</button></section></div></div>' % (e(c["head"][:10]), stays))

    if settled:
        out.append('<section><h2>Settled by Claude, with proof</h2><p class="sub">These do not hold back the approval unless you '
                   'doubt one. Each proof is a link to the lines. Claude ran no tests.</p><ul class="settled">%s</ul></section>' %
                   "".join(settled_html(p, m) for p in settled))
    if extra_asked or extra_settled:
        extra = ('<p>These places are past the reading line. Questions here still need your answer for the verdict. '
                 'An answer that says to fix something still stops approval.</p>' +
                 "".join(point_html(numbers[p["id"]], p, optional=True) for p in extra_asked) +
                 ('<ul class="settled">%s</ul>' % "".join(settled_html(p, m, optional=True) for p in extra_settled)
                  if extra_settled else ""))
        out.append(fold("If you have more time", extra))

    level_tip = "A script measured this from the change. Claude may raise a level but never lower it."
    short = dict(SHORT, **{x["id"]: x["id"].capitalize() for x in m["areas"]})
    tips = dict(LEVEL_TIPS, **{x["id"]: x["tip"] for x in m["areas"]})
    radar = "".join('<tr><th>%s</th><td><span class="lv %s"%s>%s</span></td><td>%s %s<small>Measured: %s</small></td></tr>'
                    % (hint(v["name"], tips[k]), v["level"], hover(level_tip), v["level"].title(),
                       t(v["why"]), backed(v["proof"]), e(v["measured"])) if v["why"] else
                    '<tr><th>%s</th><td><span class="lv %s"%s>%s</span></td><td><small>Measured: %s</small></td></tr>'
                    % (hint(v["name"], tips[k]), v["level"], hover(level_tip), v["level"].title(), e(v["measured"]))
                    for k, v in m["radar"].items())
    out.append('<section><h2>Where the risk is</h2><p class="sub">Each direction is low, medium or high. There is no overall score.</p>'
               '<div class="two">%s<table class="why">%s</table></div></section>' % (radar_svg(m["radar"], short), radar))

    out.append(parts_section(m, parts, asked, position, settled))

    if m["proof"]:
        head = "".join("<th>%s</th>" % e(col) for col in m["proof"]["columns"])
        lines = []
        for row in m["proof"]["rows"]:
            cells = []
            for col, cell in zip(m["proof"]["columns"], row["cells"]):
                label, cls = {"tested": ("Tested", "ok"), "refused": ("Tested as refused", "ok"),
                              "none": ("No test found", "bad"), "na": ("Does not apply", "na")}[cell["state"]]
                cells.append('<td class="%s" data-h="%s">%s</td>' % (cls, e(col), a(cell["url"], label) if cell["url"] else label))
            lines.append("<tr><th>%s</th>%s</tr>" % (t(row["what"]), "".join(cells)))
        out.append('<section><h2>What is proven, and for whom</h2><p class="sub">%s</p><table class="m"><tr><th>What happens</th>%s</tr>%s'
                   '</table></section>' % (t(m["proof"]["note"] or "Claude worked this out by reading the tests. It did not run them."),
                                           head, "".join(lines)))

    out.append('<section><h2>How it has to go out</h2>')
    if m["release"]:
        out.append('<p class="sub">%s</p><div class="flow">%s</div>' % (t(m["release"]["intro"]), "".join(
            '<div class="box"><b>%d. %s</b>%s %s</div>' % (i, t(s["title"]), t(s["text"]), backed(s["proof"]))
            for i, s in enumerate(m["release"]["steps"], 1))))
        if m["release"]["note"]:
            out.append('<p class="note">%s</p>' % t(m["release"]["note"]))
    progs = "".join("<tr><th>%s</th><td>%s</td></tr>" % (e(p["name"]), "Its own code changed" if p["own_code"]
                    else "Only a shared library it uses changed: %s" % e(", ".join(p["shared"]))) for p in m["programs"])
    dbs = "".join("<tr><th>Database</th><td>%s: %s (%s)</td></tr>"
                  % (file_link(d["path"], m["files"], d["path"].rsplit("/", 1)[-1]),
                     "only adds" if d["adds_only"] else "does more than add" if d["operations"]
                     else "not read" if d["adds_only"] is None else "not shown to only add",
                     e(", ".join("%s %d" % kv for kv in d["operations"].items()) or
                       ("no language add-on reads it" if d["adds_only"] is None else "no known operation was found")))
                  for d in m["database"])
    out.append(fold("What the change reaches, measured by script", '<table class="r">%s%s</table>'
                    % (dbs, progs or "<tr><td>No deployed program has changed code.</td></tr>")) + "</section>")

    out.append('<section><h2>Asked for, and not asked for</h2><table class="r">%s</table>'
               '<p class="note">Claude did not read the issue texts. It worked out what each issue asks from the code, the '
               'commit messages and the branch names.</p></section>'
               % "".join("<tr><th>%s</th><td>%s %s</td></tr>" % (e(x["issue"]), t(x["text"]), backed(x["proof"])) for x in m["asked"]))

    worth = ["%s %s" % (t(x["text"]), backed(x["proof"])) for x in m["notes"]]
    last = m["last_day"]
    worth.append("%s came on the last day, %s%s." % (
        plural(last["commits"], "commit"), e(last["date"]),
        ", and %d of them touched %s files" % (last["sensitive"], e(listed(ids, "or"))) if ids else ""))
    if m["moved"]:
        worth.append("%s of added code only moved here unchanged. They stay in their group." % plural(m["moved"], "line"))
    if m["history"]:
        worth.append("These files were corrected often in the year before the change: %s." % ", ".join(
            "%s (%d times)" % (file_link(p, m["files"], p.rsplit("/", 1)[-1]), k) for p, k in m["history"]))
    if m["removed_tests"]:
        worth.append("These tests were removed or renamed, or lost lines: %s." % first_of(
            ["<code>%s</code>" % e(x["name"]) for x in m["removed_tests"]], 10))
    failed = [(p, why) for p, why in m["failed_rules"] if why]
    worth += ["No rule could prove %s fine to approve unread, because %s." % (file_link(p, m["files"]), e(why)) for p, why in failed[:10]]
    if len(failed) > 10:
        worth.append("No rule could prove %d more files fine to approve unread. They are in the skim group." % (len(failed) - 10))
    if m["binaries"]:
        worth.append("%s cannot be read as text, so no line count covers %s: %s." % (
            plural(len(m["binaries"]), "file"), "it" if len(m["binaries"]) == 1 else "them",
            ", ".join(file_link(p, m["files"], p.rsplit("/", 1)[-1]) for p in m["binaries"])))
    worth += ["The %s reader's %s %s, “%s”, points at %s, where nothing changed. %s" % (
        x["who"], "finding" if x["who"] == "second" else "place", e(x["id"]), t(x["title"]),
        e(listed(x["where"])), "Claude kept it in a point by its number." if x["kept"] and x["who"] == "second" else
        "Its other lines put it in a point." if x["kept"] else "Claude did not make it a point; the reason is listed below.")
        for x in m["slips"]]
    worth += [e(x) for x in m["pipeline_notes"]]
    out.append('<section><h2>Worth knowing</h2><ul class="p">%s</ul>' % "".join("<li>%s</li>" % w for w in worth or ["Nothing more."]))
    if m["not_points"]:
        out.append(fold("Raised by a reader and not made a point (%d)" % len(m["not_points"]), '<table class="r">%s</table>' % "".join(
            '<tr><th>%s<small>%s reader</small></th><td>%s</td></tr>' % (t(x["title"]), e(x["who"].title()), t(x["why"]))
            for x in m["not_points"])))
    rows = []
    for x in sorted(m["checklist"], key=lambda x: (not x["flag"], x["answer"] is None)):
        state = ('<span class="lv medium">Look</span>' if x["flag"] else '<span class="lv low">Looked</span>'
                 if x["answer"] else '<span class="meta">No sign of it</span>')
        shown = [i for i in x["places"] if "p%d" % i in position]
        where = (" In point %s." % ", ".join('<button type="button" class="jump" data-jump="%d"%s>%d</button>'
                                             % (position["p%d" % i], hover(asked[position["p%d" % i]]["title"]), i) for i in shown)
                 if shown else " Claude settled it with proof, further up the page." if x["places"] else "")
        rows.append('<tr><th>%s<small>%s</small></th><td>%s %s%s</td></tr>' % (
            e(x["title"]), e(x["question"]), state,
            "%s %s" % (t(x["answer"]), backed(x["proof"])) if x["answer"] else "The scripts found no lines for this question.", where))
    out.append(fold("The checklist: the same %d questions asked of every change" % len(m["checklist"]),
                    '<table class="r">%s</table>' % "".join(rows)) + "</section>")
    return explain("".join(out), m["terms"], m["peek"])


def explain(page, terms, peek):
    """Shows the linked lines on every link to code, and what a word means the first time each block uses it."""
    for url, lines in peek.items():
        page = page.replace('<a href="%s" rel="noopener noreferrer" target="_blank">' % e(url),
                            '<a href="%s" rel="noopener noreferrer" target="_blank" data-code%s>' % (e(url), hover(lines)))
    if not terms:
        return page
    meaning = {e(word).lower(): text for word, text in terms.items()}
    find = re.compile(r"(?<![\w-])(%s)(s?)(?![\w-])" % "|".join(re.escape(e(w)) for w in sorted(terms, key=len, reverse=True)), re.I)
    quiet = ("a", "code", "svg", "button", "summary", "pre", "textarea", "h1", "h2", "h3")
    out, depth, seen = [], 0, set()

    def mark(x):
        word = x.group(1).lower()
        if word in seen:
            return x.group(0)
        seen.add(word)
        return '<span class="term" tabindex="0"%s>%s</span>' % (hover(meaning[word]), x.group(0))

    for i, piece in enumerate(re.split(r"(<[^>]*>)", page)):
        if i % 2:
            tag = re.match(r"</?(\w+)", piece)
            name = tag.group(1) if tag else ""
            if name in quiet:
                depth += -1 if piece.startswith("</") else 1
            elif name in ("article", "section") and not piece.startswith("</"):
                seen.clear()
            out.append(piece)
        else:
            out.append(piece if depth else find.sub(mark, piece))
    return "".join(out)


def name_map(model, boxes, arrows):
    """A box keeps its id while it holds mostly the same files, whatever it is called this time; an arrow keeps
    its id while it joins the same two boxes through the same call."""
    taken, parts = set(), model["parts"]
    overlap = sorted(((len(set(b["files"]) & set(p["files"])), i, b["id"]) for i, p in enumerate(parts) for b in boxes),
                     reverse=True)
    for shared, i, ident in overlap:
        if shared and "id" not in parts[i] and ident not in taken:
            parts[i]["id"] = ident
            taken.add(ident)
    highest = max([int(b["id"][1:]) for b in boxes] or [0])
    for p in parts:
        if "id" not in p:
            highest += 1
            p["id"] = "m%d" % highest
    top = max([int(v[1:]) for v in arrows.values()] or [0])
    for x in model["arrows"]:
        key = "%s>%s@%s" % (parts[x["from"]]["id"], parts[x["to"]]["id"], x["at"].rsplit(":", 1)[0])
        if key not in arrows:
            top += 1
            arrows[key] = "a%d" % top
        x["id"] = arrows[key]
    return [{"id": p["id"], "files": p["files"]} for p in parts], arrows


def remember(model, work):
    """Each point keeps its number across versions of the change; a place is matched by file and function."""
    store = os.path.join(work, "places.json")
    try:
        with open(store, encoding="utf-8") as f:
            before = json.load(f)
        old, others = list(before["places"]), dict(before["points"])
        last, head = int(before["next"]), before["head"]
        boxes, lines = list(before.get("boxes", [])), dict(before.get("arrows", {}))
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        old, others, last, head, boxes, lines = [], {}, 1, None, [], {}
    boxes, lines = name_map(model, boxes, lines)
    found, used, kept = {}, set(), []
    # Two places can sit on the very same lines, such as a question beside a settled answer. Whoever matches the
    # title, then the kind, goes first, so a new point never takes the number an answer or a doubt is kept under.
    for field, alike in itertools.product(("fingerprint", "key"), ("title", "kind", None)):
        for i, p in enumerate(model["places"]):
            if i in found:
                continue
            seen = next((x for x in old if x["id"] not in used and x[field] == p[field]
                         and (not alike or x.get(alike) == p[alike])), None)
            if seen:
                found[i] = seen
                used.add(seen["id"])
    for i, p in enumerate(model["places"]):
        seen = found.get(i)
        if seen:
            p["id"] = seen["id"]
            same = seen["fingerprint"] == p["fingerprint"]
            p["since"] = seen.get("since") if head == model["change"]["head"] else "Same as last time" if same else "Changed since last time"
    # A first report numbers its points in the order they are asked, so settled places take theirs last.
    for settled in (False, True):
        for i, p in enumerate(model["places"]):
            if i not in found and (p["kind"] == "settled") == settled:
                p["id"], last = last, last + 1
                p["since"] = "New since last time" if head and head != model["change"]["head"] else None
        if not settled:
            for x in points(dict(model, places=[])):
                if x["id"] not in others:
                    others[x["id"]], last = last, last + 1
    for p in model["places"]:
        kept.append({f: p[f] for f in ("id", "key", "fingerprint", "since", "title", "kind")})
    model["numbers"] = dict(others, **{"p%d" % p["id"]: p["id"] for p in model["places"]})
    # The map and the checklist name places by their lasting number.
    number = {i: p["id"] for i, p in enumerate(model["places"], 1)}
    for part in model["parts"]:
        part["places"] = [number[i] for i in part["places"]]
    for item in model["checklist"]:
        item["places"] = [number[i] for i in item["places"]]
    with open(store, "w", encoding="utf-8") as f:
        json.dump({"head": model["change"]["head"], "next": last, "places": kept, "points": others,
                   "boxes": boxes, "arrows": lines}, f)


def render(model):
    """The page. Its policy lets in no script but the page's own."""
    with open(os.path.join(HERE, "template.html"), encoding="utf-8") as f:
        template = f.read()
    with open(os.path.join(HERE, "page.js"), encoding="utf-8") as f:
        script = f.read()
    c = model["change"]
    title = "%s: can it be approved?" % model["label"]
    parts = {"HASH": base64.b64encode(hashlib.sha256(script.encode()).digest()).decode(),
             "TITLE": e(title), "BODY": body(model), "SCRIPT": script}
    # One pass, so text that happens to look like a marker is never filled in.
    return re.sub(r"@@(HASH|TITLE|BODY|SCRIPT)@@", lambda x: parts[x.group(1)], template)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("work")
    p.add_argument("--out")
    args = p.parse_args()
    try:
        model = checked(args.work)
    except Refused as x:
        raise SystemExit("Refused, no page written: %s" % x)
    c = model["change"]
    out = args.out or os.path.join(args.work, "report-%s.html" % (c["number"] or re.sub(r"[^\w.-]", "-", c["branch"])))
    remember(model, args.work)
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(model))
    kinds = [x["kind"] for x in model["places"]]
    print("%s\nThe report asks %d questions about the code, %d of them about likely faults. Claude settled %d more with proof.\n"
          "Changed lines: %d in points, %d to skim, %d that can probably be approved unread."
          % (os.path.abspath(out), len(kinds) - kinds.count("settled"), kinds.count("fault"), kinds.count("settled"),
             model["counts"]["close"], model["counts"]["skim"], model["counts"]["unread"]))


if __name__ == "__main__":
    main()
