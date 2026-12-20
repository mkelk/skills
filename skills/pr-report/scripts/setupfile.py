#!/usr/bin/env python3
"""The one data-only setup file of a repository: where it is found, what it may hold, and nothing else.

usage: setupfile.py check <file>     say whether a setup file can be used
       setupfile.py where [repo]     say where a private and a shared setup file go
"""
import hashlib, json, os, re, subprocess, sys
from common import git, rev

FORMAT = 1
SHARED = ".pr-report/config.json"
PRIVATE = os.path.join("pr-report", "config.json")
GROUPS = ("instructions", "generated", "translations", "assets", "docs", "tests", "styles", "build", "migration",
          "frontend", "backend", "other")
HOSTS = ("gitlab", "github", "git")
ADD_ONS = ("csharp", "typescript", "dotnet")
GENERAL = ("reach", "behaviour", "undo", "proof", "newness")
LIMITS = {"small_logic_lines": 30, "behaviour_high_lines": 200, "history_days": 365, "history_max_files": 25}
FIX_WORDS = r"^fix|\bfix(es|ed)?\b|\bbug\b|broken|wrong"
# name: (type, needed)
FIELDS = {"format": (int, True), "name": (str, True), "host": (str, True), "web_url": (str, False),
          "add_ons": (list, True), "path_groups": (list, True), "sensitive": (list, True), "database": (str, False),
          "settings": (str, False), "user_types": (list, False), "programs": (dict, False), "checklist": (list, True),
          "pipeline_notes": (list, False), "fix_words": (str, False), "limits": (dict, False),
          "translation_source": (str, False), "report_may_leave": (bool, False),
          "lavish": (bool, False), "confirmed": (bool, True),
          "samples": (list, False)}
AREA_FIELDS = {"id": (str, True), "name": (str, True), "paths": (str, True), "content": (str, False),
               "measure": (str, False), "high_from": (int, False), "lasting": (bool, False), "tip": (str, False)}
ITEM_FIELDS = {"id": (str, True), "title": (str, True), "question": (str, True), "paths": (str, False),
               "content": (str, False), "removed": (str, False), "added": (str, False), "groups": (list, False),
               "content_anywhere": (bool, False), "path_is_enough": (bool, False), "tests": (bool, False)}
NOTE_FIELDS = {"when_group": (str, True), "path": (str, True), "text": (str, True)}


class Unusable(Exception):
    """A setup file that must not be used, with what is wrong with it."""


class Missing(Exception):
    """No setup file: no report is made, the setup talk starts instead."""


class Newer(Exception):
    """There is a setup file, but the change began before it."""


def fields(value, spec, where):
    if not isinstance(value, dict):
        raise Unusable("%s must be an object" % where)
    extra = sorted(set(value) - set(spec))
    if extra:
        raise Unusable("%s has a field this skill does not know: %s" % (where, ", ".join(extra)))
    for key, (kind, needed) in spec.items():
        if key not in value:
            if needed:
                raise Unusable("%s lacks %s" % (where, key))
        elif type(value[key]) is not kind:
            raise Unusable("%s: %s must be a %s" % (where, key, kind.__name__))


def pattern(text, where):
    try:
        re.compile(text)
    except re.error as e:
        raise Unusable("%s is a broken pattern: %s" % (where, e))


def texts(values, where):
    if not all(isinstance(v, str) for v in values):
        raise Unusable("%s must be a list of texts" % where)


def validate(data):
    """The setup with every default filled in."""
    fields(data, FIELDS, "the setup file")
    if data["format"] != FORMAT:
        raise Unusable("format %r is not the format %d this version of the skill reads" % (data["format"], FORMAT))
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,60}", data["name"]):
        raise Unusable("name must be a short repository name: letters, digits, dot, dash")
    if data["host"] not in HOSTS:
        raise Unusable("host must be one of %s" % ", ".join(HOSTS))
    if data["host"] != "git" and not re.match(r"https?://[^\s\"'<>]+$", data.get("web_url", "")):
        raise Unusable("web_url must be the web address of the repository")
    texts(data["add_ons"], "add_ons")
    if set(data["add_ons"]) - set(ADD_ONS):
        raise Unusable("add_ons must be among %s" % ", ".join(ADD_ONS))
    for row in data["path_groups"]:
        if not (isinstance(row, list) and len(row) == 2 and row[0] in GROUPS and isinstance(row[1], str)):
            raise Unusable("path_groups holds pairs of a group (%s) and a pattern" % ", ".join(GROUPS))
        pattern(row[1], "path group %s" % row[0])
    if len(data["sensitive"]) > 3:
        raise Unusable("sensitive takes at most three areas")
    ids = []
    for area in data["sensitive"]:
        fields(area, AREA_FIELDS, "a sensitive area")
        if not re.fullmatch(r"[a-z][a-z-]{1,15}", area["id"]) or area["id"] in GENERAL + ("database", "settings") + tuple(ids):
            raise Unusable("a sensitive area needs its own short id in small letters, not %r" % area["id"])
        ids.append(area["id"])
        if area.get("measure", "lines") not in ("lines", "checks"):
            raise Unusable("sensitive area %s: measure is lines or checks" % area["id"])
        for key in ("paths", "content"):
            pattern(area.get(key, ""), "sensitive area %s %s" % (area["id"], key))
    for key in ("database", "settings", "fix_words"):
        pattern(data.get(key, ""), key)
    texts(data.get("user_types", []), "user_types")
    texts(data.get("samples", []), "samples")
    texts(list(data.get("programs", {}).values()), "programs")
    seen = set()
    for item in data["checklist"]:
        fields(item, ITEM_FIELDS, "a checklist item")
        if item["id"] in seen:
            raise Unusable("two checklist items are called %s" % item["id"])
        seen.add(item["id"])
        for key in ("paths", "content", "removed", "added"):
            if key in item:
                pattern(item[key], "checklist %s %s" % (item["id"], key))
        if set(item.get("groups", [])) - set(GROUPS):
            raise Unusable("checklist %s names a path group that does not exist" % item["id"])
    for note in data.get("pipeline_notes", []):
        fields(note, NOTE_FIELDS, "a pipeline note")
        pattern(note["path"], "pipeline note path")
    limits = data.get("limits", {})
    fields(limits, {k: (int, False) for k in LIMITS}, "limits")
    rules = dict({"web_url": "", "database": "", "settings": "", "user_types": [], "programs": {}, "pipeline_notes": [],
                  "fix_words": FIX_WORDS, "translation_source": "en", "report_may_leave": False, "lavish": False,
                  "samples": []}, **data)
    rules["web_url"] = rules["web_url"].rstrip("/")
    rules["limits"] = dict(LIMITS, **limits)
    rules["sensitive"] = [dict({"content": "", "measure": "lines", "high_from": 20, "lasting": False,
                                "tip": "Changed code about %s." % a["name"]}, **a) for a in data["sensitive"]]
    rules["removed"] = next((i["removed"] for i in data["checklist"] if "removed" in i), None)
    return rules


def parse(text, origin):
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Unusable("%s is not JSON: %s" % (origin, e))
    rules = validate(data)
    rules["_version"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:8]
    rules["_origin"] = origin
    return rules


def read(path, origin):
    try:
        with open(path, encoding="utf-8") as f:
            return parse(f.read(), origin)
    except OSError as e:
        raise Unusable("%s cannot be read: %s" % (origin, e.strerror))


def common_dir(repo):
    return os.path.realpath(os.path.join(repo, git(repo, "rev-parse", "--git-common-dir").strip()))


def at(repo, commit, path):
    """A setup file as a commit holds it, or None."""
    r = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (commit, path)], capture_output=True)
    return None if r.returncode else r.stdout.decode("utf-8-sig", "replace")


def inside(path, folder):
    return os.path.commonpath([path, folder]) == folder


def own(repo, explicit=None):
    """A setup the person chose, which no change under review can touch: ("file", path) or ("tracked", path in
    the repository) for a private pointer into the working copy, or None."""
    if explicit:
        return "file", explicit
    private = os.path.join(common_dir(repo), PRIVATE)
    if not os.path.exists(private):
        return None
    try:
        with open(private, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise Unusable("the private setup file cannot be read: %s" % e)
    if not (isinstance(data, dict) and set(data) == {"use"}):
        return "file", private
    if not isinstance(data["use"], str):
        raise Unusable("use must be a path")
    target = os.path.realpath(os.path.join(os.path.dirname(private), os.path.expanduser(data["use"])))
    top = os.path.realpath(git(repo, "rev-parse", "--show-toplevel").strip())
    # A file of the working copy may be the version under review, so it is read from before the change instead.
    if inside(target, top) and not inside(target, common_dir(repo)):
        return "tracked", os.path.relpath(target, top)
    return "file", target


def first_look(repo, explicit=None):
    """The setup that says how to find the change. A shared file is read again from before the change."""
    mine = own(repo, explicit)
    if mine and mine[0] == "file":
        return read(mine[1], "given with --config" if explicit else "private")
    path = mine[1] if mine else SHARED
    for ref in ("origin/HEAD", "origin/main", "origin/master", "main", "master", "HEAD"):
        text = at(repo, ref, path) if rev(repo, ref) else None
        if text is not None:
            return parse(text, "shared")
    raise Missing()


def for_change(repo, base, explicit=None):
    """The setup a change is measured with. _file is its path in the repository, so that a change which edits
    it is seen."""
    mine = own(repo, explicit)
    if mine and mine[0] == "file":
        rules = read(mine[1], "given with --config" if explicit else "private")
        top = os.path.realpath(git(repo, "rev-parse", "--show-toplevel").strip())
        path = os.path.realpath(mine[1])
        if inside(path, top) and not inside(path, common_dir(repo)):
            rules["_file"] = os.path.relpath(path, top)
        return rules
    path = mine[1] if mine else SHARED
    text = at(repo, base, path)
    if text is None:
        # first_look found it on a later commit, so the setup exists and this change began before it.
        raise Newer(path)
    rules = parse(text, "shared, as it was before the change")
    rules["_file"] = path
    return rules


def main(argv):
    if len(argv) == 3 and argv[1] == "check":
        try:
            rules = read(argv[2], argv[2])
        except Unusable as e:
            raise SystemExit("Not usable: %s" % e)
        print("Usable. %s, %d path groups, %d sensitive areas, %d checklist items, %s." % (
            rules["name"], len(rules["path_groups"]), len(rules["sensitive"]), len(rules["checklist"]),
            "confirmed by a person" if rules["confirmed"] else "not yet confirmed by a person"))
    elif len(argv) in (2, 3) and argv[1] == "where":
        repo = argv[2] if len(argv) == 3 else "."
        print("private (yours alone): %s" % os.path.join(common_dir(repo), PRIVATE))
        print("shared (the team's, committed): %s" % SHARED)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
