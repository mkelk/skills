"""Add-on for .NET: proof that generated database files agree with their migration, what a migration does,
and which programs contain a changed project."""
import collections, os, re
from common import git, blob


def brace_block(text, start):
    depth = 0
    i = text.index("{", start)
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if not depth:
                return text[i:j + 1]
    return text[i:]


def model_body(lines, method):
    text = "\n".join(lines)
    at = text.find("void %s(ModelBuilder" % method)
    if at < 0:
        return None
    body = brace_block(text, at)
    return [l.strip() for l in body.split("\n") if l.strip() and "ProductVersion" not in l]


def entities(lines):
    text = "\n".join(lines or [])
    out = collections.defaultdict(list)
    for m in re.finditer(r'modelBuilder\.Entity\("([^"]+)",', text):
        out[m.group(1)].append(re.sub(r"\s+", " ", brace_block(text, m.end())))
    return out


def check_database(repo, base, head, files):
    """{path: (proven, what was found)} for every generated database file."""
    out = {}
    by_dir = collections.defaultdict(list)
    for f in files:
        if f["bucket"] == "generated" and "/Migrations/" in f["path"]:
            by_dir[f["path"].rsplit("/", 1)[0]].append(f)
    for folder, generated in by_dir.items():
        def fail(why):
            return {f["path"]: (False, why) for f in generated}
        names = git(repo, "ls-tree", "--name-only", head, folder + "/").split("\n")
        designers = sorted(n for n in names if n.endswith(".Designer.cs") and re.match(r"\d{8}", n.rsplit("/", 1)[-1]))
        snapshot = next((n for n in names if n.endswith("ModelSnapshot.cs")), None)
        added = [f["path"] for f in files if f["status"] == "A" and f["path"].startswith(folder + "/")
                 and f["path"].endswith(".cs") and f["bucket"] != "generated"]
        if not snapshot or not designers or not added:
            out.update(fail("no new migration goes with these files"))
            continue
        if any(f["status"] != "A" for f in generated if f["path"] != snapshot):
            out.update(fail("an older generated database file was edited or removed"))
            continue
        # The newest migration this change adds. A later-dated one already on the main branch was generated
        # before these edits and does not describe them.
        mine = sorted(f["path"] for f in generated if f["status"] == "A" and f["path"] in designers)
        if not mine:
            out.update(fail("no new migration model goes with these files"))
            continue
        last = mine[-1]
        a = model_body(blob(repo, head, last) or [], "BuildTargetModel")
        b = model_body(blob(repo, head, snapshot) or [], "BuildModel")
        if a is None or a != b:
            out.update(fail("the newest migration's model and the snapshot do not describe the same database"))
            continue
        before, after = entities(blob(repo, base, snapshot)), entities(blob(repo, head, snapshot))
        changed = sorted(n for n in set(before) | set(after) if sorted(before.get(n, [])) != sorted(after.get(n, [])))
        ups = ""
        for p in added:
            text = "\n".join(blob(repo, head, p) or [])
            ups += text.split("void Down(")[0]
        tables, missing = [], []
        for name in changed:
            blocks = " ".join(after.get(name, []) + before.get(name, []))
            m = re.search(r'ToTable\("([^"]+)"', blocks)
            table = m.group(1) if m else name.rsplit(".", 1)[-1]
            tables.append(table)
            if not re.search(r'(name|table):\s*"%s"' % re.escape(table), ups):
                missing.append(table)
        if missing or not changed:
            out.update(fail("the model changed for %s but no new migration mentions it" % ", ".join(missing)
                            if missing else "the model did not change"))
            continue
        other = [f["path"] for f in generated if f["path"] not in (snapshot, last)]
        why = ("the newest migration's model and the snapshot are identical, and every changed table (%s) "
               "is named by a new migration" % ", ".join(tables))
        for f in generated:
            out[f["path"]] = (False, "an earlier migration's model cannot be proven") if f["path"] in other else (True, why)
    return out


def programs(repo, head, rules, files):
    listed = git(repo, "ls-tree", "-r", "--name-only", head).split("\n")
    projects = [p for p in listed if p.endswith(".csproj")]
    refs = {}
    for p in projects:
        here = p.rsplit("/", 1)[0] if "/" in p else ""
        refs[p] = {os.path.normpath(os.path.join(here, r.replace("\\", "/"))).replace("\\", "/")
                   for r in re.findall(r'ProjectReference\s+Include="([^"]+)"', "\n".join(blob(repo, head, p) or []))}
    def owner(path):
        hits = [p for p in projects if "/" in p and path.startswith(p.rsplit("/", 1)[0] + "/")]
        return max(hits, key=len) if hits else None
    touched = {owner(f["path"]) for f in files if f["bucket"] not in ("tests", "docs", "instructions")} - {None}
    out = []
    for folder, name in rules["programs"].items():
        start = [p for p in projects if p.rsplit("/", 1)[0] == folder]
        seen, todo = set(start), list(start)
        while todo:
            for r in refs.get(todo.pop(), ()):
                if r not in seen:
                    seen.add(r)
                    todo.append(r)
        own = any(f["path"].startswith(folder + "/") and f["bucket"] not in ("tests", "docs", "instructions") for f in files)
        via = sorted(p.rsplit("/", 1)[-1][:-7] for p in touched & seen if p not in start)
        if own or via:
            out.append({"name": name, "own_code": own, "shared": via})
    return out


def database_steps(repo, head, files):
    out = []
    for f in files:
        if f["bucket"] != "migration" or f["status"] == "D":
            continue
        up = "\n".join(blob(repo, head, f["path"]) or []).split("void Down(")[0]
        ops = collections.Counter(re.findall(r"migrationBuilder\.(\w+)", up))
        adds = {"CreateTable", "CreateIndex", "AddColumn", "InsertData", "AddForeignKey", "AddPrimaryKey"}
        out.append({"path": f["path"], "operations": dict(ops), "adds_only": bool(ops) and set(ops) <= adds})
    return out
