"""The approved 1.7.0 plan requires batch-specific opening records."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from test_report import SERVICE, OLD, NEW, SHOP, change, judgement, measured, till_change
import bug_review
import check
import facts
import page


def read_all(work, path, batch, before=False):
    """Read every part of one side of a file for a batch, as its reader must; returns the printed text."""
    shown, part = "", 1
    while True:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            bug_review.read_file(work, path, before=before, batch=batch, part=part)
        shown += out.getvalue()
        if "; 0 parts remain." in out.getvalue():
            return shown
        part += 1


def open_file(work, path, batch):
    """Read the head side and, when the batch assigns removed or changed lines, the base side of a file."""
    shown = read_all(work, path, batch)
    entry = next(f for b in bug_review.load(work, "bug-batches.json")["batches"] if b["id"] == batch
                 for f in b["files"] if f["path"] == path)
    if entry["old"]:
        shown += read_all(work, path, batch, before=True)
    return shown


def wanted_batches(work):
    """Batches are planned only after the person said yes to the bug search."""
    bug_review.save(work, bug_review.CHOICE, {"wanted": True})
    return bug_review.batches(work)


def finish_review(work, model="claude-opus-5-6"):
    for batch in bug_review.load(work, "bug-batches.json")["batches"]:
        bug_review.record_model(work, batch["id"], model)
        if os.path.exists(os.path.join(work, "bug-batch-%d-retry-files.json" % batch["id"])):
            bug_review.record_model(work, batch["id"], model, retry=True)
    bug_review.finish(work)


class BugBatches(unittest.TestCase):
    def setUp(self):
        repo = till_change(self)
        self.repo = repo
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        self.work = tempfile.mkdtemp(prefix="report-batches-")
        self.addCleanup(shutil.rmtree, self.work)
        with open(os.path.join(self.work, "facts.json"), "w", encoding="utf-8") as f:
            json.dump(measured_facts, f)

    def test_real_source_change_is_partitioned_without_losing_lines(self):
        root = os.path.join(os.path.dirname(__file__), "..", "scripts")
        names = ("bug_review.py", "check.py", "common.py", "dotnet.py", "facts.py", "gitlab.py",
                 "hosts.py", "keys.py", "languages.py", "page.py", "readers.py", "scan.py",
                 "setupfile.py", "setup_view.py", "third.py")
        sources = {}
        for name in names:
            with open(os.path.join(root, name), encoding="utf-8") as f:
                sources["server/" + name] = f.read()
        for name in ("test_bug_review.py", "test_database.py", "test_gitlab.py", "test_keys.py", "test_setup.py", "test_third.py"):
            with open(os.path.join(os.path.dirname(__file__), name), encoding="utf-8") as f:
                sources["server/" + name] = f.read()
        repo = change(self, {"README.md": "A report generator.\n"}, sources)
        facts = measured(repo)
        facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", facts)
        planned = wanted_batches(self.work)
        self.assertGreater(len(planned), 1)
        self.assertTrue(all(len(b["files"]) <= 20 and b["changed_lines"] <= 1500 for b in planned))
        self.assertEqual(sum(b["changed_lines"] for b in planned),
                         sum(f["added_n"] + f["removed_n"] for f in facts["files"] if f["bucket"] == "backend"))
        self.assertEqual({f["path"] for b in planned for f in b["files"]}, set(sources))

    def test_modified_hunks_stay_together_when_batches_split(self):
        source_path = os.path.join(os.path.dirname(__file__), "..", "scripts", "facts.py")
        with open(source_path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        before = "\n".join(lines) + "\n"
        changed = [line + "  # checked" if 20 <= i < 420 or 620 <= i < 1020 else line
                   for i, line in enumerate(lines)]
        path = "server/facts.py"
        repo = change(self, {path: before}, {path: "\n".join(changed) + "\n"})
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", measured_facts)
        planned = wanted_batches(self.work)
        self.assertGreater(len(planned), 1)
        changed_file = next(f for f in measured_facts["files"] if f["path"] == path)
        for old, old_count, new, new_count in changed_file["hunks"]:
            if not old_count or not new_count or old_count + new_count > 1500:
                continue
            holders = [entry for batch in planned for entry in batch["files"] if entry["path"] == path and
                       (old in facts.expand(entry["old"]) or new in facts.expand(entry["new"]))]
            self.assertEqual(len(holders), 1)
            self.assertTrue(set(range(old, old + old_count)) <= facts.expand(holders[0]["old"]))
            self.assertTrue(set(range(new, new + new_count)) <= facts.expand(holders[0]["new"]))

    def test_twenty_one_real_files_are_split_at_twenty(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        files = [("scripts", name) for name in (
            "bug_review.py", "check.py", "common.py", "dotnet.py", "facts.py", "gitlab.py", "hosts.py",
            "keys.py", "languages.py", "names.py", "page.py", "readers.py", "scan.py", "setupfile.py", "third.py")]
        files += [("tests", name) for name in (
            "test_bug_review.py", "test_database.py", "test_gitlab.py", "test_keys.py", "test_setup.py", "test_third.py")]
        before = {}
        for folder, name in files:
            with open(os.path.join(root, folder, name), encoding="utf-8") as f:
                before["server/" + name] = f.read()
        repo = change(self, before, {path: text + "value = 1\n" for path, text in before.items()})
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", measured_facts)
        planned = wanted_batches(self.work)
        self.assertEqual([len(b["files"]) for b in planned], [20, 1])
        self.assertEqual([b["changed_lines"] for b in planned], [20, 1])

    def test_long_file_is_recorded_only_after_its_ordered_parts(self):
        source_path = os.path.join(os.path.dirname(__file__), "..", "scripts", "facts.py")
        with open(source_path, encoding="utf-8") as source:
            text = source.read()
        lines = text.splitlines()
        self.assertGreater(len(lines), 600)
        path = "server/facts.py"
        repo = change(self, {}, {path: text})
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", measured_facts)
        wanted_batches(self.work)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(ValueError, "Read part 1 next"):
                bug_review.read_file(self.work, path, batch=1, part=2)
            bug_review.read_file(self.work, path, batch=1, part=1)
        self.assertIn("Part 1 of", output.getvalue())
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [path])
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.retry(self.work, 1)
            with self.assertRaisesRegex(ValueError, "Read part 1 next"):
                bug_review.read_file(self.work, path, batch=1, part=2)
            bug_review.read_file(self.work, path, batch=1, part=1)
            bug_review.read_file(self.work, path, batch=1, part=2)
            bug_review.read_file(self.work, path, batch=1, part=2)
            bug_review.read_file(self.work, path, batch=1, part=1)
            for part in range(3, (len(lines) + 299) // 300 + 1):
                bug_review.read_file(self.work, path, batch=1, part=part)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [])

    def test_batch_refuses_global_read_until_its_own_reader_opens_file(self):
        planned = wanted_batches(self.work)
        self.assertEqual(len(planned), 1)
        self.assertEqual([f["path"] for f in planned[0]["files"]], [SERVICE])
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        with self.assertRaisesRegex(ValueError, "unopened or unfinished files"):
            bug_review.done(self.work, 1)
        with contextlib.redirect_stdout(io.StringIO()):
            open_file(self.work, SERVICE, 1)
            bug_review.done(self.work, 1)
        self.assertEqual(bug_review.unfinished_files(self.work), [])

    def test_page_only_lists_unopened_files_in_the_bug_review_scope(self):
        measured_facts = bug_review.load(self.work, "facts.json")
        measured_facts.update(target="change", config=SHOP)
        bug_review.save(self.work, "facts.json", measured_facts)
        bug_review.save(self.work, "first.json", {"places": []})
        bug_review.save(self.work, "judgement.json", judgement())
        wanted_batches(self.work)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        self.assertEqual(check.checked(self.work)["bug_unread"], [SERVICE])
        with contextlib.redirect_stdout(io.StringIO()):
            open_file(self.work, SERVICE, 1)
        model = check.checked(self.work)
        self.assertEqual(model["bug_unread"], [])
        page.remember(model, self.work)
        self.assertIn("every changed server and web page file in the bug review", page.render(model))

    def test_missing_findings_reruns_every_file_and_does_not_claim_success(self):
        wanted_batches(self.work)
        with contextlib.redirect_stdout(io.StringIO()):
            open_file(self.work, SERVICE, 1)
        with self.assertRaisesRegex(ValueError, "Batch 1 has no findings file; run retry"):
            bug_review.done(self.work, 1)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.retry(self.work, 1)
        self.assertEqual(bug_review.load(self.work, "bug-batch-1-retry-files.json"), [SERVICE])
        with contextlib.redirect_stdout(io.StringIO()):
            open_file(self.work, SERVICE, 1)
            finish_review(self.work)
        self.assertEqual(bug_review.load(self.work, "bug-review.json"), {"findings": []})
        self.assertEqual(bug_review.unfinished_files(self.work), [SERVICE])

    def test_a_failed_batch_does_not_discard_another_batch_finding(self):
        root = os.path.join(os.path.dirname(__file__), "..", "scripts")
        source = []
        for name in ("facts.py", "check.py"):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                source.append(f.read())
        path = "server/report.py"
        repo = change(self, {}, {path: "\n".join(source)})
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", measured_facts)
        batches = wanted_batches(self.work)
        self.assertEqual(len(batches), 2)
        finding = {"id": "F01", "path": path, "start": 1, "end": 1, "function": "collect",
                   "what_goes_wrong": "The report can leave a changed line uncounted.", "seriousness": 2}
        bug_review.save(self.work, "bug-batch-1.json", {"findings": [finding]})
        with contextlib.redirect_stdout(io.StringIO()):
            read_all(self.work, path, 1)
            read_all(self.work, path, 2)
            bug_review.retry(self.work, 2)
            read_all(self.work, path, 2)
            finish_review(self.work)
        self.assertEqual([x["id"] for x in bug_review.load(self.work, "bug-review.json")["findings"]], ["B1-1-F01"])
        self.assertEqual(bug_review.unfinished_files(self.work), [path])

    def test_invalid_finding_reports_its_first_fault_and_can_be_corrected(self):
        wanted_batches(self.work)
        with contextlib.redirect_stdout(io.StringIO()):
            open_file(self.work, SERVICE, 1)
        finding = {"id": "F03", "path": SERVICE, "start": 5, "end": 5, "function": "Reserve",
                   "what_goes_wrong": "A full oven still accepts the order.", "seriousness": 2}
        cases = [({"seriousness": "2"}, "bug-batch-1.json: finding F03: seriousness must be 1, 2 or 3"),
                 ({"extra": True}, "bug-batch-1.json: finding F03 has keys this report does not take: extra"),
                 ({"end": 9999}, "bug-batch-1.json: finding F03 points at %s lines 5-9999, which do not exist" % SERVICE)]
        for update, expected in cases:
            with self.subTest(update=update):
                bug_review.save(self.work, "bug-batch-1.json", {"findings": [dict(finding, **update)]})
                with self.assertRaises(ValueError) as error:
                    bug_review.done(self.work, 1)
                self.assertEqual(str(error.exception), expected)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": [finding]})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.done(self.work, 1)
        self.assertFalse(os.path.exists(os.path.join(self.work, "bug-batch-1-retry-files.json")))

    def test_invalid_findings_get_one_complete_rerun(self):
        wanted_batches(self.work)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": [{"id": "F01", "path": SERVICE}]})
        with contextlib.redirect_stdout(io.StringIO()):
            open_file(self.work, SERVICE, 1)
            bug_review.retry(self.work, 1)
            open_file(self.work, SERVICE, 1)
        bug_review.save(self.work, "bug-batch-1-retry.json", {"findings": []})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.done(self.work, 1)
            finish_review(self.work)
        self.assertEqual(bug_review.unfinished_files(self.work), [])

    def test_new_change_sets_batch_records_aside(self):
        wanted_batches(self.work)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.retry(self.work, 1)
            open_file(self.work, SERVICE, 1)
            bug_review.record_model(self.work, 1, "claude-opus-5-6")
        bug_review.save(self.work, "bug-disproof-retry.json", {"reason": "bug-disproof.json is missing"})
        self.repo.commit("Adjust order charge", {SERVICE: NEW.replace("ChargeFor(loaves)", "ChargeFor(loaves + 1)")})
        updated = measured(self.repo)
        updated["repo"] = self.repo.path
        facts.set_aside(self.work, updated)
        for name in ("bug-batches.json", "bug-batch-1-retry-files.json", "bug-batch-1-reads.json",
                     "bug-batch-models.json", "bug-disproof-retry.json", "bug-read-parts.json"):
            self.assertFalse(os.path.exists(os.path.join(self.work, name)))
        bug_review.save(self.work, "facts.json", updated)
        self.assertEqual(len(wanted_batches(self.work)), 1)

    def test_retry_is_once_and_unopened_file_remains_visible(self):
        wanted_batches(self.work)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.retry(self.work, 1)
        with self.assertRaisesRegex(ValueError, "already been sent"):
            bug_review.retry(self.work, 1)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        bug_review.save(self.work, "bug-batch-1-retry.json", {"findings": []})
        with contextlib.redirect_stdout(io.StringIO()):
            finish_review(self.work)
        self.assertEqual(bug_review.unfinished_files(self.work), [SERVICE])
        with self.assertRaisesRegex(ValueError, "unopened or unfinished files"):
            bug_review.done(self.work, 1)


PANTRY = "Bakery.Orders/Pantry.cs"
SCALE = "Bakery.Orders/Scale.cs"
COUNTER = "Bakery.Orders/Counter.cs"


def pantry(slice_line, weigh_line="var w = Weigh(n);"):
    """Eight methods of 13 lines each (12 and a blank): method k spans lines 3 + 13 * (k - 1) to 14 + 13 * (k - 1)."""
    out = ["public class Pantry", "{"]
    for k in range(1, 9):
        out += ["    public int M%d(int n)" % k, "    {"]
        body = ["        var a%d = n + %d;" % (i, i) for i in range(1, 9)]
        if k == 4:
            body[1] = "        " + slice_line
            body[3] = "        " + weigh_line
        out += body + ["        return n;", "    }", ""]
    return "\n".join(out[:-1]) + "\n"


SCALE_BEFORE = "public class Scale\n{\n    public int Weigh(int grams)\n    {\n        return grams;\n    }\n}\n"
SCALE_AFTER = SCALE_BEFORE.replace("return grams;", "return grams + 1;")
COUNTER_TEXT = ("public class Counter\n{\n    public void PlaceOrder()\n    {\n        pantry.SliceLoaf(2);\n    }\n}\n")


class BugWindows(unittest.TestCase):
    """Goal 3 of the 1.8.0 plan: a batch reader gets changed functions with a margin and their direct callers and
    callees, not whole files."""

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="report-windows-")
        self.addCleanup(shutil.rmtree, self.work)

    def plan(self, before, after):
        repo = change(self, before, after)
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", measured_facts)
        return wanted_batches(self.work)

    def test_reader_gets_the_changed_function_with_a_margin_and_not_the_whole_file(self):
        planned = self.plan({PANTRY: pantry("var s = 1;")}, {PANTRY: pantry("var s = 2;")})
        entry = planned[0]["files"][0]
        # M4 spans lines 42-53; the margin is 10 lines on each side.
        self.assertEqual(entry["read"]["new"], [[32, 63]])
        shown = read_all(self.work, PANTRY, 1)
        numbers = [int(line.split(":")[0]) for line in shown.splitlines() if line[:1].isdigit()]
        self.assertEqual(numbers, list(range(32, 64)))
        # The changed line is a changed one, not a new one: the old function must be read too.
        self.assertEqual(entry["read"]["old"], [[32, 63]])
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [PANTRY])
        read_all(self.work, PANTRY, 1, before=True)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [])

    def test_file_is_not_opened_until_every_part_of_its_changed_function_was_read(self):
        def long_function(value):
            body = ["        var a%d = n + %d;" % (i, i) for i in range(1, 401)]
            body[200] = "        var s = %d;" % value
            return "\n".join(["public class Pantry", "{", "    public int Long(int n)", "    {"] + body +
                              ["        return n;", "    }", "}", ""])
        planned = self.plan({PANTRY: long_function(1)}, {PANTRY: long_function(2)})
        # The function spans lines 3-406; with its margin it takes two parts of 300 lines.
        self.assertEqual(planned[0]["files"][0]["read"]["new"], [[1, 416]])  # the end is clamped to the file when it is read
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, PANTRY, batch=1, part=1)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [PANTRY])
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, PANTRY, batch=1, part=2)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [PANTRY])
        read_all(self.work, PANTRY, 1, before=True)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [])

    def test_callers_and_callees_come_from_the_uses_list(self):
        before = {PANTRY: pantry("var s = 1;"), SCALE: SCALE_BEFORE, COUNTER: COUNTER_TEXT.replace("SliceLoaf", "Cut")}
        after = {PANTRY: pantry("var s = 2;").replace("var s", "var s").replace("M4(int n)", "SliceLoaf(int n)"),
                 SCALE: SCALE_AFTER, COUNTER: COUNTER_TEXT}
        before[PANTRY] = pantry("var s = 1;")
        planned = self.plan(before, after)
        files = {f["path"]: f for b in planned for f in b["files"]}
        pantry_context = {(c["path"], c["why"]): (c["start"], c["end"]) for c in files[PANTRY]["context"]}
        self.assertEqual(pantry_context[(SCALE, "callee Weigh in %s" % SCALE)], (3, 6))
        scale_context = {(c["path"], c["why"]): (c["start"], c["end"]) for c in files[SCALE]["context"]}
        self.assertEqual(scale_context[(PANTRY, "caller of Weigh")], (42, 53))
        batch = next(b["id"] for b in planned for f in b["files"] if f["path"] == SCALE)
        shown = read_all(self.work, SCALE, batch)
        self.assertIn("== %s lines 42-53 (caller of Weigh) ==" % PANTRY, shown)
        self.assertIn("var w = Weigh(n);", shown)
        window = shown.split("(caller of Weigh) ==\n", 1)[1].split("Part ", 1)[0]
        self.assertEqual([int(x.split(":")[0]) for x in window.splitlines()], list(range(42, 54)))

    def test_a_removal_is_read_around_where_it_stood(self):
        before = pantry("var s = 1;")
        after = before.replace("        var s = 1;\n", "")
        planned = self.plan({PANTRY: before}, {PANTRY: after})
        entry = planned[0]["files"][0]
        self.assertEqual(entry["new"], [])
        self.assertEqual(entry["read"]["new"], [[32, 62]])
        self.assertEqual(entry["read"]["old"], [[32, 63]])

    def test_file_whose_changed_lines_are_all_cleared_gets_no_batch(self):
        before = {PANTRY: pantry("var s = 1;"), SCALE: SCALE_BEFORE}
        after = {PANTRY: pantry("var s = 1;") + "\n", SCALE: SCALE_AFTER}
        planned = self.plan(before, after)
        self.assertEqual([f["path"] for b in planned for f in b["files"]], [SCALE])

    def test_every_batch_must_record_its_model_before_the_review_finishes(self):
        self.plan({PANTRY: pantry("var s = 1;")}, {PANTRY: pantry("var s = 2;")})
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        open_file(self.work, PANTRY, 1)
        with self.assertRaisesRegex(ValueError, "Batch 1 has no recorded model"):
            bug_review.finish(self.work)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.record_model(self.work, 1, "claude-opus-5-6")
            bug_review.finish(self.work)
        self.assertEqual(bug_review.load(self.work, "bug-batch-models.json"), {"1": {"first": "claude-opus-5-6"}})
        with self.assertRaisesRegex(ValueError, "Name the model"):
            bug_review.record_model(self.work, 1, " ")

    def test_riskiest_batch_is_the_one_with_the_most_lines_in_sensitive_areas(self):
        # 21 files make two batches; only the desk service sits in a sensitive area, so the first batch is riskier.
        before = {SERVICE: OLD}
        after = {SERVICE: NEW}
        for n in range(20):
            before["server/plain%d.py" % n] = "value = 0\n"
            after["server/plain%d.py" % n] = "value = 1\n"
        self.plan(before, after)
        listing = bug_review.load(self.work, "bug-batches.json")
        self.assertEqual(len(listing["batches"]), 2)
        self.assertEqual([b["risk_lines"] for b in listing["batches"]], [4, 0])
        self.assertEqual(listing["riskiest"], 1)


WEB = "web/order.ts"
OUTER_BEFORE = ("export function outer(n: number) {\n  function inner(x: number) {\n    return x + 1;\n  }\n"
                "  const a = inner(n);\n  const b = a * 2;\n  return b;\n}\n")


class BugWindowDefects(unittest.TestCase):
    """Defects found reviewing 1.8.0: each test names the broken case."""

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="report-window-defects-")
        self.addCleanup(shutil.rmtree, self.work)

    def plan(self, before, after):
        repo = change(self, before, after)
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", measured_facts)
        return measured_facts, wanted_batches(self.work)

    def test_a_change_after_an_inner_function_is_read_with_the_whole_outer_function(self):
        found, planned = self.plan({WEB: OUTER_BEFORE}, {WEB: OUTER_BEFORE.replace("a * 2", "a * 3")})
        self.assertEqual(next(f for f in found["files"] if f["path"] == WEB)["extents"]["new"], [[1, 8]])
        self.assertEqual(planned[0]["files"][0]["read"]["new"], [[1, 18]])
        # The edit belongs to outer, so outer is the changed name whose callers are listed; inner did not change.
        self.assertEqual({x["name"] for x in found["changed_names"] if x["path"] == WEB}, {"outer"})
        # The summary of the code file names the same function, so saved points match the changed-function list.
        self.assertEqual(list(next(f for f in found["files"] if f["path"] == WEB)["functions"]), ["outer"])

    def test_a_binary_file_is_not_treated_as_cleared_and_stays_in_the_unopened_list(self):
        found, planned = self.plan({WEB: "\x00\x01\x02\n"}, {WEB: "\x00\x01\x03\n"})
        self.assertTrue(next(f for f in found["files"] if f["path"] == WEB)["binary"])
        self.assertEqual([f["path"] for b in planned for f in b["files"]], [WEB])
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [WEB])

    def test_a_file_emptied_in_place_is_opened_by_reading_its_old_side(self):
        _, planned = self.plan({PANTRY: pantry("var s = 1;")}, {PANTRY: ""})
        self.assertEqual(planned[0]["files"][0]["new"], [])
        shown = read_all(self.work, PANTRY, 1)
        self.assertIn("This batch assigns no part of this file on this side.", shown)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [PANTRY])
        read_all(self.work, PANTRY, 1, before=True)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [])

    def test_a_long_callers_window_holds_the_cited_use_and_stays_bounded(self):
        body = ["        var a%d = n + %d;" % (i, i) for i in range(1, 401)]
        body[300] = "        pantry.SliceLoaf(2);"
        caller = "\n".join(["public class Counter", "{", "    public void PlaceOrder()", "    {"] + body + ["    }", "}", ""])
        renamed = pantry("var s = 1;").replace("M4(int n)", "SliceLoaf(int n)")
        _, planned = self.plan({PANTRY: renamed, COUNTER: caller},
                               {PANTRY: pantry("var s = 2;").replace("M4(int n)", "SliceLoaf(int n)"), COUNTER: caller})
        context = next(f for b in planned for f in b["files"] if f["path"] == PANTRY)["context"]
        window = next(c for c in context if c["path"] == COUNTER)
        self.assertEqual(window["end"] - window["start"] + 1, bug_review.CONTEXT_LINES)
        self.assertTrue(window["start"] <= 305 <= window["end"])  # the use is the 301st body line, line 305

    def test_a_same_named_changed_function_in_another_file_is_still_a_candidate(self):
        """Pantry's own changed Weigh calls Weigh(n - 1); the changed Weigh of Scale and of Other are candidates too."""
        other = "Bakery.Orders/Other.cs"
        other_before = SCALE_BEFORE.replace("Scale", "Other")
        mine = lambda line: pantry("var s = 2;", line).replace("M4(int n)", "Weigh(int n)")
        before = {PANTRY: pantry("var s = 1;", "var w = Weigh(n - 1);").replace("M4(int n)", "Weigh(int n)"),
                  SCALE: SCALE_BEFORE, other: other_before}
        after = {PANTRY: mine("var w = Weigh(n - 1);"), SCALE: SCALE_AFTER,
                 other: other_before.replace("return grams;", "return grams + 2;")}
        _, planned = self.plan(before, after)
        context = next(f for b in planned for f in b["files"] if f["path"] == PANTRY)["context"]
        self.assertEqual(sorted(c["why"] for c in context if c["why"].startswith("callee")),
                         ["callee Weigh in %s" % other, "callee Weigh in %s" % SCALE])

    def test_identical_windows_with_two_reasons_share_one_slot(self):
        """Two changed names used by one caller give one window that names both."""
        names = lambda text: text.replace("M4(int n)", "SliceLoaf(int n)").replace("M5(int n)", "SliceTwo(int n)")
        caller = ("public class Counter\n{\n    public void PlaceOrder()\n    {\n"
                  "        pantry.SliceLoaf(1); pantry.SliceTwo(2);\n    }\n}\n")
        one = names(pantry("var s = 1;"))
        two = one.replace("var s = 1;", "var s = 2;").replace("var a1 = n + 1;", "var a1 = n + 9;", 5)
        # Change a line inside M5 as well as M4.
        lines = two.splitlines()
        m5 = next(i for i, line in enumerate(lines) if "SliceTwo(int n)" in line)
        lines[m5 + 3] = "        var a2 = n + 99;"
        _, planned = self.plan({PANTRY: one, COUNTER: caller}, {PANTRY: "\n".join(lines) + "\n", COUNTER: caller})
        context = next(f for b in planned for f in b["files"] if f["path"] == PANTRY)["context"]
        callers = [c for c in context if c["path"] == COUNTER]
        self.assertEqual(len(callers), 1)
        self.assertEqual(callers[0]["why"], "caller of SliceLoaf, caller of SliceTwo")

    def test_a_part_loads_only_its_own_source(self):
        before = {PANTRY: pantry("var s = 1;"), SCALE: SCALE_BEFORE, COUNTER: COUNTER_TEXT.replace("SliceLoaf", "Cut")}
        after = {PANTRY: pantry("var s = 2;"), SCALE: SCALE_AFTER, COUNTER: COUNTER_TEXT}
        self.plan(before, after)
        calls = []
        real = bug_review.blob
        def spy(repo, sha, path):
            calls.append(path)
            return real(repo, sha, path)
        bug_review.blob = spy
        self.addCleanup(setattr, bug_review, "blob", real)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SCALE, batch=1, part=1)
        self.assertEqual(sorted(set(calls)), [SCALE])


class BugReadReceipts(unittest.TestCase):
    """A read that could not load its source must not count as a complete read."""

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="report-receipts-")
        self.addCleanup(shutil.rmtree, self.work)

    def plan(self, before, after):
        repo = change(self, before, after)
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", measured_facts)
        return measured_facts, wanted_batches(self.work)

    def unavailable(self, wanted):
        real = bug_review.blob
        bug_review.blob = lambda repo, sha, path: None if wanted(sha, path) else real(repo, sha, path)
        self.addCleanup(setattr, bug_review, "blob", real)

    def test_an_unreadable_context_source_does_not_advance_or_open_the_file(self):
        before = {PANTRY: pantry("var s = 1;"), SCALE: SCALE_BEFORE}
        after = {PANTRY: pantry("var s = 2;"), SCALE: SCALE_AFTER}
        self.plan(before, after)
        self.unavailable(lambda sha, path: path == PANTRY)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SCALE, before=True, batch=1, part=1)
            bug_review.read_file(self.work, SCALE, batch=1, part=1)
            with self.assertRaisesRegex(ValueError, "cannot be read at the recorded commit"):
                bug_review.read_file(self.work, SCALE, batch=1, part=2)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [PANTRY, SCALE])

    def test_an_unreadable_other_side_does_not_open_the_file(self):
        found, _ = self.plan({PANTRY: pantry("var s = 1;")}, {PANTRY: pantry("var s = 2;")})
        base = found["change"]["base"]
        read_all(self.work, PANTRY, 1, before=True)
        self.unavailable(lambda sha, path: sha == base)
        read_all(self.work, PANTRY, 1)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [PANTRY])

    def test_callers_of_a_removed_function_are_read(self):
        caller = COUNTER_TEXT
        # The whole method goes, so its lines exist on the old side only.
        lines = pantry("var s = 1;").replace("M4(int n)", "SliceLoaf(int n)").splitlines()
        start = next(i for i, line in enumerate(lines) if "SliceLoaf" in line)
        gone = "\n".join(lines[:start] + lines[start + 13:]) + "\n"
        _, planned = self.plan({PANTRY: "\n".join(lines) + "\n", COUNTER: caller}, {PANTRY: gone, COUNTER: caller})
        context = next(f for b in planned for f in b["files"] if f["path"] == PANTRY)["context"]
        self.assertIn((COUNTER, "caller of SliceLoaf"), [(c["path"], c["why"]) for c in context])

    def test_callers_of_a_deleted_function_are_read_at_the_head_with_the_deleted_file(self):
        renamed = pantry("var s = 1;").replace("M4(int n)", "SliceLoaf(int n)")
        _, planned = self.plan({PANTRY: renamed, COUNTER: COUNTER_TEXT}, {COUNTER: COUNTER_TEXT, PANTRY: None})
        entry = next(f for b in planned for f in b["files"] if f["path"] == PANTRY)
        self.assertEqual([(c["path"], c["why"]) for c in entry["context"]], [(COUNTER, "caller of SliceLoaf")])
        shown = read_all(self.work, PANTRY, 1)
        self.assertIn("== %s lines 3-6 (caller of SliceLoaf) ==" % COUNTER, shown)
        self.assertIn("5:         pantry.SliceLoaf(2);", shown)
        self.assertEqual(bug_review.missing_batch_files(self.work, 1), [])

    def test_a_same_file_changed_overload_outside_the_batch_windows_is_a_callee(self):
        two = pantry("var s = 2;", "var w = Weigh(n - 1);").replace("M4(int n)", "Weigh(int n)").replace("M8(int n)", "Weigh(int n, int m)")
        one = pantry("var s = 1;", "var w = Weigh(n - 1);").replace("M4(int n)", "Weigh(int n)").replace("M8(int n)", "Weigh(int n, int m)")
        two = two.replace("var a1 = n + 1;\n        var a2 = n + 2;\n        var a3 = n + 3;\n        var a4 = n + 4;\n        var a5 = n + 5;\n        var a6 = n + 6;\n        var a7 = n + 7;\n        var a8 = n + 8;\n        return n;\n    }\n",
                          "var a1 = n + 9;\n        var a2 = n + 2;\n        var a3 = n + 3;\n        var a4 = n + 4;\n        var a5 = n + 5;\n        var a6 = n + 6;\n        var a7 = n + 7;\n        var a8 = n + 8;\n        return n;\n    }\n")
        found, _ = self.plan({PANTRY: one}, {PANTRY: two})
        f = next(x for x in found["files"] if x["path"] == PANTRY)
        m4 = [n for a, b in f["added"] for n in range(a, b + 1) if n < 56]
        own = bug_review.changed_windows(f["extents"]["new"], m4)
        windows = bug_review.context_windows(found, f, m4, [], own)
        self.assertEqual([(c["path"], c["start"], c["end"], c["why"]) for c in windows],
                         [(PANTRY, 94, 105, "callee Weigh in %s" % PANTRY)])
