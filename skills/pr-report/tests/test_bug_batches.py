"""The approved 1.7.0 plan requires batch-specific opening records."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from test_report import SERVICE, NEW, SHOP, change, judgement, measured, till_change
import bug_review
import check
import facts
import page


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
        planned = bug_review.batches(self.work)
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
        planned = bug_review.batches(self.work)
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
        repo = change(self, before, {path: text + "\n" for path, text in before.items()})
        measured_facts = measured(repo)
        measured_facts["repo"] = repo.path
        bug_review.save(self.work, "facts.json", measured_facts)
        planned = bug_review.batches(self.work)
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
        bug_review.batches(self.work)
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
        planned = bug_review.batches(self.work)
        self.assertEqual(len(planned), 1)
        self.assertEqual([f["path"] for f in planned[0]["files"]], [SERVICE])
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        with self.assertRaisesRegex(ValueError, "unopened or unfinished files"):
            bug_review.done(self.work, 1)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE, batch=1)
            bug_review.done(self.work, 1)
        self.assertEqual(bug_review.unfinished_files(self.work), [])

    def test_page_only_lists_unopened_files_in_the_bug_review_scope(self):
        measured_facts = bug_review.load(self.work, "facts.json")
        measured_facts.update(target="change", config=SHOP)
        bug_review.save(self.work, "facts.json", measured_facts)
        bug_review.save(self.work, "first.json", {"places": []})
        bug_review.save(self.work, "judgement.json", judgement())
        bug_review.batches(self.work)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        self.assertEqual(check.checked(self.work)["bug_unread"], [SERVICE])
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE, batch=1)
        model = check.checked(self.work)
        self.assertEqual(model["bug_unread"], [])
        page.remember(model, self.work)
        self.assertIn("every changed server and web page file in the bug review", page.render(model))

    def test_missing_findings_reruns_every_file_and_does_not_claim_success(self):
        bug_review.batches(self.work)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE, batch=1)
        with self.assertRaisesRegex(ValueError, "Batch 1 has no findings file; run retry"):
            bug_review.done(self.work, 1)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.retry(self.work, 1)
        self.assertEqual(bug_review.load(self.work, "bug-batch-1-retry-files.json"), [SERVICE])
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE, batch=1)
            bug_review.finish(self.work)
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
        batches = bug_review.batches(self.work)
        self.assertEqual(len(batches), 2)
        finding = {"id": "F01", "path": path, "start": 1, "end": 1, "function": "collect",
                   "what_goes_wrong": "The report can leave a changed line uncounted.", "seriousness": 2}
        bug_review.save(self.work, "bug-batch-1.json", {"findings": [finding]})
        with contextlib.redirect_stdout(io.StringIO()):
            for part in range(1, (len("\n".join(source).splitlines()) + 299) // 300 + 1):
                bug_review.read_file(self.work, path, batch=1, part=part)
                bug_review.read_file(self.work, path, batch=2, part=part)
            bug_review.retry(self.work, 2)
            for part in range(1, (len("\n".join(source).splitlines()) + 299) // 300 + 1):
                bug_review.read_file(self.work, path, batch=2, part=part)
            bug_review.finish(self.work)
        self.assertEqual([x["id"] for x in bug_review.load(self.work, "bug-review.json")["findings"]], ["B1-1-F01"])
        self.assertEqual(bug_review.unfinished_files(self.work), [path])

    def test_invalid_finding_reports_its_first_fault_and_can_be_corrected(self):
        bug_review.batches(self.work)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE, batch=1)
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
        bug_review.batches(self.work)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": [{"id": "F01", "path": SERVICE}]})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE, batch=1)
            bug_review.retry(self.work, 1)
            bug_review.read_file(self.work, SERVICE, batch=1)
        bug_review.save(self.work, "bug-batch-1-retry.json", {"findings": []})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.done(self.work, 1)
            bug_review.finish(self.work)
        self.assertEqual(bug_review.unfinished_files(self.work), [])

    def test_new_change_sets_batch_records_aside(self):
        bug_review.batches(self.work)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.retry(self.work, 1)
            bug_review.read_file(self.work, SERVICE, batch=1)
        self.repo.commit("Adjust order charge", {SERVICE: NEW.replace("ChargeFor(loaves)", "ChargeFor(loaves + 1)")})
        updated = measured(self.repo)
        updated["repo"] = self.repo.path
        facts.set_aside(self.work, updated)
        for name in ("bug-batches.json", "bug-batch-1-retry-files.json", "bug-batch-1-reads.json"):
            self.assertFalse(os.path.exists(os.path.join(self.work, name)))
        bug_review.save(self.work, "facts.json", updated)
        self.assertEqual(len(bug_review.batches(self.work)), 1)

    def test_retry_is_once_and_unopened_file_remains_visible(self):
        bug_review.batches(self.work)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.retry(self.work, 1)
        with self.assertRaisesRegex(ValueError, "already been sent"):
            bug_review.retry(self.work, 1)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        bug_review.save(self.work, "bug-batch-1-retry.json", {"findings": []})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.finish(self.work)
        self.assertEqual(bug_review.unfinished_files(self.work), [SERVICE])
        with self.assertRaisesRegex(ValueError, "unopened or unfinished files"):
            bug_review.done(self.work, 1)
