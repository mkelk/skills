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


ENTITY = re.compile(r'modelBuilder\.Entity\("([^"]+)",')
# What the snapshot is, read from the file: a migration may itself be called UpdateModelSnapshot.
SNAPSHOT = re.compile(r"\bclass\s+\w+\s*:\s*(?:[\w.]+\.)?ModelSnapshot\b")
CONTEXT = re.compile(r"\[DbContext\(typeof\(([\w.]+)\)\)\]")
WHOLE = ""


def model_parts(lines, method):
    """{entity name: its statements, WHOLE: everything else in the model}, or None for a file without a model. The
    line naming the tool's version is left out: tools of two versions write the same model."""
    text = "\n".join(lines or [])
    at = text.find("void %s(ModelBuilder" % method)
    if at < 0:
        return None
    body = brace_block(text, at)
    out, rest, pos = collections.defaultdict(list), [], 0
    for m in ENTITY.finditer(body):
        if m.start() < pos:
            continue
        block = brace_block(body, m.end())
        end = body.index(block, m.end()) + len(block)
        close = re.match(r"\s*\)\s*;", body[end:])
        out[m.group(1)].append(re.sub(r"\s+", " ", block))
        rest.append(body[pos:m.start()])
        pos = end + (close.end() if close else 0)
    rest.append(body[pos:])
    whole = [l.strip() for l in "".join(rest).split("\n") if l.strip() and "ProductVersion" not in l]
    parts = {k: sorted(v) for k, v in out.items()}
    parts[WHOLE] = whole
    return parts


def context_of(lines):
    m = CONTEXT.search("\n".join(lines or []))
    return m.group(1).rsplit(".", 1)[-1] if m else None


def check_database(repo, base, head, files):
    """{path: (proven, what was found)} for every generated database file.

    A migration's model is written together with the snapshot, so in the commit that made it the two are the same. By
    the change's last commit the snapshot may also hold other changes' migrations, merged in after that commit; only
    what this change alters in the snapshot has to match its newest migration's model."""
    out = {}
    by_dir = collections.defaultdict(list)
    for f in files:
        if f["bucket"] == "generated" and "/Migrations/" in f["path"]:
            by_dir[f["path"].rsplit("/", 1)[0]].append(f)
    for folder, generated in by_dir.items():
        def fail(why, paths=None):
            return {f["path"]: (False, why) for f in generated if paths is None or f["path"] in paths}
        names = git(repo, "ls-tree", "--name-only", head, folder + "/").split("\n")
        designers = sorted(n for n in names if n.endswith(".Designer.cs") and re.match(r"\d{8}", n.rsplit("/", 1)[-1]))
        snapshots = {}
        for n in names:
            if n.endswith("Snapshot.cs") and not n.endswith(".Designer.cs"):
                text = blob(repo, head, n) or []
                if SNAPSHOT.search("\n".join(text)):
                    snapshots[n] = context_of(text)
        added = [f["path"] for f in files if f["status"] == "A" and f["path"].startswith(folder + "/")
                 and f["path"].endswith(".cs") and f["bucket"] != "generated"]
        if not snapshots:
            out.update(fail("no model snapshot goes with these files"))
            continue
        if not designers or not added:
            out.update(fail("no new migration goes with these files"))
            continue
        if any(f["status"] != "A" for f in generated if f["path"] not in snapshots):
            out.update(fail("an older generated database file was edited or removed"))
            continue
        mine = sorted(f["path"] for f in generated if f["status"] == "A" and f["path"] in designers)
        if not mine:
            out.update(fail("no new migration model goes with these files"))
            continue
        changed = {f["path"] for f in generated}
        ups = ""
        for p in added:
            ups += "\n".join(blob(repo, head, p) or []).split("void Down(")[0]
        alone = len(snapshots) == 1
        for d in mine:
            if not alone and context_of(blob(repo, head, d)) not in snapshots.values():
                out[d] = (False, "no model snapshot of this migration's database was found")
        for snapshot, context in snapshots.items():
            own = [d for d in mine if alone or context_of(blob(repo, head, d)) == context]
            # The last commit of the change that wrote each model. A merge from the main branch never touches a new
            # migration, so git's history skips it and lands on the change's own commit.
            made = {d: git(repo, "log", "-1", "--format=%H", "%s..%s" % (base, head), "--", d).strip() or head
                    for d in own}
            proven = {}
            for d in own:
                a = model_body(blob(repo, made[d], d) or [], "BuildTargetModel")
                proven[d] = a is not None and a == model_body(blob(repo, made[d], snapshot) or [], "BuildModel")
                if proven[d]:
                    out[d] = (True, "when this migration was made, its model and the snapshot described the same database")
                elif any(e > d and made[e] == made[d] for e in own):
                    out[d] = (False, "an earlier migration's model cannot be proven, because a later migration was made "
                                     "in the same commit")
                else:
                    out[d] = (False, "when this migration was made, its model and the snapshot did not describe the same "
                                     "database")
            if snapshot not in changed:
                continue
            newest = own[-1] if own else None
            if not newest or not proven[newest]:
                out.update(fail("the newest migration's model cannot be proven, so the snapshot cannot be either",
                                [snapshot]))
                continue
            before = model_parts(blob(repo, base, snapshot), "BuildModel") or {}
            after = model_parts(blob(repo, head, snapshot), "BuildModel") or {}
            model = model_parts(blob(repo, head, newest), "BuildTargetModel") or {}
            altered = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            differ = ["the model's own settings" if k == WHOLE else k.rsplit(".", 1)[-1]
                      for k in altered if model.get(k) != after.get(k)]
            if differ:
                out.update(fail("the snapshot changes %s differently from the newest migration's model"
                                % ", ".join(differ), [snapshot]))
                continue
            tables, missing = [], []
            for name in altered:
                if name == WHOLE:
                    continue
                m = re.search(r'ToTable\("([^"]+)"', " ".join(after.get(name, []) + before.get(name, [])))
                table = m.group(1) if m else name.rsplit(".", 1)[-1]
                tables.append(table)
                # A new link to a table changes that table's entry in the snapshot too; the migration names it as
                # the principal table of the new foreign key.
                if not re.search(r'\b(name|table|principalTable):\s*"%s"' % re.escape(table), ups):
                    missing.append(table)
            if missing:
                out.update(fail("the snapshot changes %s, but no new migration names %s"
                                % (", ".join(missing), "it" if len(missing) == 1 else "them"), [snapshot]))
                continue
            out[snapshot] = (True, "the snapshot changes only what the newest migration's model holds, and a new "
                                   "migration names each changed table (%s)" % ", ".join(tables) if tables else
                             "the snapshot changes no table, and when the newest migration was made its model and the "
                             "snapshot described the same database")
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
