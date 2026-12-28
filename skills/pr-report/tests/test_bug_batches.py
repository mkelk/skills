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
        limited_work = tempfile.mkdtemp(prefix="report-capped-batches-")
        self.addCleanup(shutil.rmtree, limited_work)
        bug_review.save(limited_work, "facts.json", facts)
        limited = bug_review.batches(limited_work, 4)
        self.assertGreater(len(limited), 4)
        self.assertEqual(sum(b["selected"] for b in limited), 4)
        self.assertEqual(set(bug_review.unfinished_files(limited_work)), set(sources))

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

    def test_batch_refuses_global_read_until_its_own_reader_opens_file(self):
        planned = bug_review.batches(self.work)
        self.assertEqual(len(planned), 1)
        self.assertEqual([f["path"] for f in planned[0]["files"]], [SERVICE])
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE)
        with self.assertRaisesRegex(ValueError, "unopened files"):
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
        self.assertEqual(check.checked(self.work)["bug_unread"], [SERVICE])
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.read_file(self.work, SERVICE, batch=1)
        self.assertEqual(check.checked(self.work)["bug_unread"], [])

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
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.retry(self.work, 1)
        with self.assertRaisesRegex(ValueError, "already been sent"):
            bug_review.retry(self.work, 1)
        bug_review.save(self.work, "bug-batch-1.json", {"findings": []})
        bug_review.save(self.work, "bug-batch-1-retry.json", {"findings": []})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.finish(self.work)
        self.assertEqual(bug_review.unfinished_files(self.work), [SERVICE])
        with self.assertRaisesRegex(ValueError, "unopened files"):
            bug_review.done(self.work, 1)
