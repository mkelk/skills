#!/usr/bin/env python3
"""Render the active pr-report setup as a read-only local HTML page."""
import argparse
import html
import json
import os
import tempfile
from pathlib import Path

import setupfile


SECTIONS = (
    ("repository", "Repository and programs", "The host and language add-ons decide how the report finds changes and names functions.",
     ("name", "host", "web_url", "add_ons", "user_types", "programs", "translation_source")),
    ("files", "How files are grouped", "The first matching file pattern decides the group. Files with no match are listed for review.",
     ("path_groups", "database", "settings")),
    ("sensitive", "Sensitive areas", "The report looks more closely at changes in these areas.", ("sensitive",)),
    ("questions", "Questions and reader notes", "Matching changes raise the checklist questions. Both readers receive the reader notes.",
     ("checklist", "notes", "pipeline_notes")),
    ("limits", "Review limits and history", "These limits control small-change review and how much history the report considers.",
     ("limits", "fix_words")),
    ("sharing", "Sharing and confirmation", "Confirmation follows a person's review of sample changes. An unconfirmed setup never marks a whole change fine unread.",
     ("report_may_leave", "confirmed", "samples")),
)
LABELS = {"name": "Repository name", "host": "Code host", "web_url": "Repository address", "add_ons": "Language add-ons",
          "user_types": "User types", "programs": "Programs", "translation_source": "Translation source language",
          "path_groups": "Ordered file groups", "database": "Database paths", "settings": "Settings paths",
          "sensitive": "Sensitive areas", "checklist": "Checklist", "notes": "Reader notes", "pipeline_notes": "Pipeline notes",
          "limits": "Review and history limits", "fix_words": "Correction title pattern", "report_may_leave": "Reports may leave the computer",
          "confirmed": "Confirmed on sample changes", "samples": "Sample changes"}
OPTIONAL = {"web_url", "database", "settings", "user_types", "programs", "notes", "pipeline_notes", "samples"}


def source_label(source):
    if not source or source["text"] is None:
        return None
    kind = source["kind"]
    if kind == "override":
        return "Explicit override: " + source["path"]
    if kind == "team":
        return "Team setup: %s at %s (%s)" % (source["path"], source["ref"], source["commit"])
    label = "Private fallback: " + source["pointer"]
    if kind == "tracked-private":
        return label + " points to %s at %s (%s)" % (source["path"], source["ref"], source["commit"])
    if os.path.realpath(source["pointer"]) != os.path.realpath(source["path"]):
        label += " points to " + source["path"]
    return label


def discover(repo, explicit=None):
    repo = setupfile.top(repo)
    source = setupfile.first_source(repo, explicit)
    label = source_label(source)
    text = source["text"] if source else None
    pending = []
    if not explicit:
        tracked = source["path"] if source and source["kind"] == "tracked-private" else None
        for relative in dict.fromkeys((setupfile.SHARED, tracked)):
            if relative is None:
                continue
            path = os.path.join(repo, relative)
            if not os.path.lexists(path):
                continue
            real = os.path.realpath(path)
            if not setupfile.inside(real, repo) or setupfile.inside(real, setupfile.common_dir(repo)):
                pending.append((relative, None))
                continue
            with open(path, encoding="utf-8-sig", newline="") as f:
                working = f.read()
            active = source and source["kind"] in ("team", "tracked-private") and relative == source["path"]
            same = text is not None and working.replace("\r\n", "\n") == text.replace("\r\n", "\n")
            if not active or not same:
                pending.append((relative, working))
    if text is None:
        return repo, None, None, None, pending, None
    try:
        effective = setupfile.parse(text, source["origin"])
        return repo, label, json.loads(text), effective, pending, None
    except (setupfile.Unusable, ValueError) as e:
        return repo, label, None, None, pending, str(e)


def esc(value):
    return html.escape(str(value), quote=True)


def value_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def summary(key, value):
    if key == "path_groups":
        return "%d ordered rules; the first match wins." % len(value)
    if key == "sensitive":
        return "%d sensitive areas: %s." % (len(value), ", ".join(a["name"] for a in value)) if value else "No sensitive areas are set."
    if key == "checklist":
        return "%d questions may be raised when their rules match." % len(value)
    if key in ("add_ons", "user_types"):
        return ", ".join(value) if value else "None set."
    if key == "programs":
        return ", ".join(value.values()) if value else "None set."
    if key in ("notes", "pipeline_notes", "samples"):
        return "%d %s." % (len(value), "entry" if len(value) == 1 else "entries") if value else "None set."
    if key == "confirmed":
        return "Confirmed on sample changes." if value else "Not confirmed: a whole change is never called fine unread."
    if key == "report_may_leave":
        return "Reports may be shared." if value else "Reports must stay on the computer."
    if key in ("database", "settings", "fix_words"):
        if not value:
            return "Not set."
        return {"database": "Matching files count as database changes.",
                "settings": "Matching files count as settings changes.",
                "fix_words": "Matching commit titles count as corrections."}[key]
    if value == "":
        return "Not set."
    return str(value)


def row(key, raw, effective):
    value = effective[key]
    if key == "limits":
        pieces = []
        names = {"small_logic_lines": "Lines in a small change", "behaviour_high_lines": "Lines for high behaviour risk",
                 "history_days": "Days of history", "history_max_files": "Files examined in history"}
        for name, val in value.items():
            origin = "Set in file" if name in raw.get("limits", {}) else "Skill default"
            explanation = (" No whole change can be approved unread." if not val else
                           " Confirmation and the other review rules still apply.") if name == "small_logic_lines" else ""
            pieces.append('<div id="limits-%s"><strong>%s: %s</strong> <span class="tag">%s</span><p>%s</p></div>' %
                          (esc(name), esc(names[name]), esc(val), origin, esc(explanation)))
        return '<article id="row-limits"><h3>Review and history limits</h3>%s</article>' % "".join(pieces)
    origin = "Set in file" if key in raw else "Not set" if key in OPTIONAL else "Skill default"
    detail = ""
    if key == "sensitive":
        entries = []
        for index, area in enumerate(value):
            original = raw[key][index]
            defaults = [name for name in ("content", "measure", "high_from", "lasting", "tip") if name not in original]
            entries.append("%s: defaults supplied for %s" % (area["name"], ", ".join(defaults) if defaults else "none"))
        detail = '<p>%s</p>' % esc("; ".join(entries)) if entries else ""
    return ('<article id="row-%s"><h3>%s <span class="tag">%s</span></h3><p>%s</p>%s'
            '<details><summary>Show exact values</summary><pre>%s</pre></details></article>' %
            (esc(key.replace("_", "-")), esc(LABELS[key]), origin, esc(summary(key, value)), detail, esc(value_text(value))))


def render(repo, source=None, raw=None, effective=None, pending=None, problem=None):
    title = effective["name"] if effective else os.path.basename(repo)
    body = ['<header><p class="eyebrow">Pull request report · setup</p><h1>%s</h1>' % esc(title),
            '<p>Read-only local view. This page cannot change your setup or start a conversation.</p>',
            '<p><strong>Selected checkout:</strong> %s</p>' % esc(repo)]
    if source:
        body.append('<p><strong>Active source:</strong> %s</p>' % esc(source))
    if problem:
        body.append('<div class="notice"><strong>Setup cannot be used.</strong> %s</div>' % esc(problem))
    elif effective is None:
        if pending:
            body.append('<div class="notice"><strong>No active setup.</strong> A setup is in the working copy but is not active. '
                        'Use --config to inspect it, or commit it through your usual review process.</div>')
        else:
            body.append('<div class="notice"><strong>No active setup.</strong> Run /pr-report setup to start the setup talk.</div>')
    body.append('<p>A specific change uses its setup from before the change, unless you give an explicit override.</p></header>')
    for path, working in pending or []:
        if working is None:
            body.append('<aside class="notice"><strong>Working-copy setup: %s</strong> '
                        'The target is outside the checkout or inside its git directory, so it was not read.</aside>' % esc(path))
            continue
        try:
            setupfile.parse(working, "working copy")
            state = ("The working copy differs from the active setup; it is not shown as the active rules."
                     if source else "The working-copy setup is not active yet.")
        except setupfile.Unusable as e:
            state = "The working copy is not usable: %s" % e
        body.append('<aside class="notice"><strong>Working-copy setup: %s</strong> %s '
                    '<details><summary>Show working-copy contents</summary><pre>%s</pre></details></aside>' %
                    (esc(path), esc(state), esc(working)))
    if effective:
        body.append('<nav aria-label="Setup sections">%s</nav>' % " ".join(
            '<a href="#%s">%s</a>' % (ident, esc(name)) for ident, name, _, _ in SECTIONS))
        for ident, name, explanation, keys in SECTIONS:
            body.append('<section id="%s"><h2>%s</h2><p>%s</p><div class="rows">%s</div></section>' %
                        (ident, esc(name), esc(explanation), "".join(row(key, raw, effective) for key in keys)))
    return '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pull request report setup</title><style>
:root { color-scheme: light dark; font-family: system-ui, sans-serif; background: #fbfaf7; color: #1f1f22; }
@media (prefers-color-scheme: dark) { :root { background: #141416; color: #ececef; } article,.notice { background: #242429 !important; border-color: #494950 !important; } a { color: #a7c7ff; } }
* { box-sizing: border-box; } body { max-width: 1050px; margin: auto; padding: 2rem 1.25rem 5rem; line-height: 1.55; overflow-wrap: anywhere; }
h1 { font-size: 2.5rem; margin: .25rem 0; } h2 { margin-top: 2.5rem; } h3 { margin: 0 0 .4rem; font-size: 1rem; }
.eyebrow { text-transform: uppercase; letter-spacing: .08em; font-weight: 700; font-size: .8rem; }
nav { display: flex; flex-wrap: wrap; gap: .75rem 1.25rem; margin-top: 2rem; } .rows { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%%,290px),1fr)); gap: .8rem; }
article,.notice { background: #f2f1ec; border: 1px solid #dcd9d1; border-radius: .65rem; padding: 1rem; min-width: 0; }
.notice { margin: 1rem 0; } .tag { font-size: .72rem; font-weight: 500; border: 1px solid; border-radius: 1rem; padding: .15rem .5rem; white-space: nowrap; }
pre { overflow-wrap: anywhere; white-space: pre-wrap; font-size: .8rem; } summary { cursor: pointer; } a { color: #1d5fb4; }
</style></head><body>%s</body></html>''' % "\n".join(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--config")
    parser.add_argument("--plain", action="store_true", help="Render a read-only page without Lavish")
    args = parser.parse_args()
    try:
        repo, source, raw, effective, pending, problem = discover(args.repo, args.config)
        page = render(repo, source, raw, effective, pending, problem)
    except (setupfile.Unusable, OSError, ValueError) as e:
        page = render(os.path.abspath(args.repo), problem=str(e))
    folder = tempfile.mkdtemp(prefix="pr-report-setup-")
    path = Path(folder) / "setup.html"
    path.write_text(page, encoding="utf-8")
    print("Read-only setup page: %s" % path)
    print("Lavish dialogue is unavailable in this read-only view.")


if __name__ == "__main__":
    main()
