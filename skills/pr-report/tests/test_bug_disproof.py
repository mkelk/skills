"""The approved 1.7.0 plan keeps disproof-rejected warnings visible."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest

from test_reading_line import reading_case
from test_report import SHOP, SERVICE, judgement, measured, shop, till_change
import bug_review
import check
import page


class DisprovedWarning(unittest.TestCase):
    def test_wrong_finding_and_reason_are_folded_in_the_report(self):
        repo, given = reading_case(self)
        finding = {"id": "F01", "path": "server/gitlab.py", "start": 37, "end": 48, "function": "fetch",
                   "what_goes_wrong": "The request prints the private token.", "seriousness": 2}
        review = {"findings": [finding]}
        disproof = {"checks": [{"id": "F01", "stamp": bug_review.stamp(finding), "verdict": "wrong",
                                 "reason": "The request sends the token in a header and does not print it."}]}
        model = check.build(measured(repo), given, repo.path, shop(), bug=review, disproof=disproof)
        self.assertEqual(model["bug_findings"], [])
        self.assertEqual(model["bug_disproved"][0]["reason"], "The request sends the token in a header and does not print it.")
        work = tempfile.mkdtemp(prefix="report-disproof-")
        self.addCleanup(shutil.rmtree, work)
        page.remember(model, work)
        rendered = page.render(model)
        self.assertIn("Warnings the disproof reader found wrong (1)", rendered)
        self.assertIn("The request sends the token in a header and does not print it.", rendered)


class DisproofGate(unittest.TestCase):
    """Goal 5 of the 1.8.0 plan: bug_review.py refuses a missing or invalid bug-disproof.json, the coordinator sends one
    retry, and the page says when it is still missing."""

    FINDING = {"id": "B1-1-F01", "path": SERVICE, "start": 5, "end": 5, "function": "Reserve",
               "what_goes_wrong": "A full oven still accepts the order.", "seriousness": 2}

    def setUp(self):
        self.repo = till_change(self)
        self.facts = measured(self.repo)
        self.facts["repo"] = self.repo.path
        self.work = tempfile.mkdtemp(prefix="report-disproof-gate-")
        self.addCleanup(shutil.rmtree, self.work)
        self.facts.update(target="change", config=SHOP)
        bug_review.save(self.work, "facts.json", self.facts)
        bug_review.save(self.work, "bug-review.json", {"findings": [self.FINDING]})
        bug_review.save(self.work, "first.json", {"places": []})
        bug_review.save(self.work, "judgement.json", judgement())

    def check_file(self, **update):
        item = {"id": "B1-1-F01", "stamp": bug_review.stamp(self.FINDING), "verdict": "confirmed",
                "reason": "The reservation no longer checks the oven's room."}
        item.update(update)
        bug_review.save(self.work, "bug-disproof.json", {"checks": [item]})

    def test_missing_and_invalid_files_are_refused_with_their_reason(self):
        self.assertEqual(bug_review.disproof_problem(self.work), "bug-disproof.json is missing")
        cases = [({"stamp": "0" * 64}, "check B1-1-F01 does not carry its finding's stamp: the finding changed after disproof"),
                 ({"verdict": "maybe"}, "check B1-1-F01 needs a verdict of confirmed, not_confirmed or wrong"),
                 ({"reason": "x" * 401}, "check B1-1-F01 needs a reason of 1 to 400 characters"),
                 ({"id": "B1-1-F02"}, "check B1-1-F02 names a finding that is not in the review")]
        for update, expected in cases:
            with self.subTest(update=update):
                self.check_file(**update)
                self.assertEqual(bug_review.disproof_problem(self.work), expected)
        for wrong in ({"checks": "none"}, ["checks"]):
            bug_review.save(self.work, "bug-disproof.json", wrong)
            self.assertEqual(bug_review.disproof_problem(self.work), "bug-disproof.json needs a checks list")
        bug_review.save(self.work, "bug-disproof.json", {"checks": []})
        self.assertEqual(bug_review.disproof_problem(self.work), "finding B1-1-F01 has no check")
        self.check_file()
        self.assertIsNone(bug_review.disproof_problem(self.work))
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.disproof_check(self.work)

    def test_a_review_with_no_findings_still_needs_its_disproof_file(self):
        bug_review.save(self.work, "bug-review.json", {"findings": []})
        self.assertEqual(bug_review.disproof_problem(self.work), "bug-disproof.json is missing")
        bug_review.save(self.work, "bug-disproof.json", {"checks": []})
        self.assertIsNone(bug_review.disproof_problem(self.work))

    def test_one_retry_only_and_never_for_a_valid_file(self):
        self.check_file(verdict="maybe")
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.disproof_retry(self.work)
        self.assertFalse(os.path.exists(os.path.join(self.work, "bug-disproof.json")))
        self.assertTrue(os.path.exists(os.path.join(self.work, "bug-disproof-first.json")))
        with self.assertRaisesRegex(ValueError, "already had its one retry"):
            bug_review.disproof_retry(self.work)
        with self.assertRaisesRegex(ValueError, "The one retry is already used"):
            bug_review.disproof_check(self.work)

    def test_a_valid_file_is_not_retried(self):
        self.check_file()
        with self.assertRaisesRegex(ValueError, "nothing to retry"):
            bug_review.disproof_retry(self.work)

    def test_report_is_refused_before_the_retry_and_says_so_on_the_page_after_it(self):
        with self.assertRaisesRegex(check.Refused, "disproof-check, then disproof-retry once"):
            check.checked(self.work)
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.disproof_retry(self.work)
        model = check.checked(self.work)
        self.assertEqual(model["bug_disproof_missing"], "bug-disproof.json is missing")
        self.assertEqual(model["bug_findings"][0]["verdict"], "unchecked")
        page.remember(model, self.work)
        rendered = page.render(model)
        self.assertIn("No usable disproof result came back, even after one retry", rendered)
        self.assertNotIn("then another tried to disprove", rendered)
        self.assertIn("Unchecked.", rendered)
        self.assertNotIn("no second reader tried", rendered)
        self.check_file()
        self.assertIsNone(check.checked(self.work)["bug_disproof_missing"])

    def test_malformed_json_after_the_retry_still_makes_the_page(self):
        with open(os.path.join(self.work, "bug-disproof.json"), "w") as f:
            f.write("{not json")
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.disproof_retry(self.work)
        with open(os.path.join(self.work, "bug-disproof.json"), "w") as f:
            f.write("{still not json")
        model = check.checked(self.work)
        self.assertTrue(model["bug_disproof_missing"].startswith("bug-disproof.json cannot be read"))
        self.assertEqual([x["verdict"] for x in model["bug_findings"]], ["unchecked"])

    def test_a_check_id_with_trailing_space_is_accepted_by_the_command_and_the_report_alike(self):
        self.check_file(id="B1-1-F01 ")
        self.assertIsNone(bug_review.disproof_problem(self.work))
        model = check.checked(self.work)
        self.assertEqual([x["verdict"] for x in model["bug_findings"]], ["confirmed"])

    def test_two_findings_with_one_id_are_refused_even_with_a_check_for_the_id(self):
        twin = dict(self.FINDING, what_goes_wrong="The order is stored twice.")
        bug_review.save(self.work, "bug-review.json", {"findings": [self.FINDING, twin]})
        self.check_file()
        self.assertEqual(bug_review.disproof_problem(self.work), "finding B1-1-F01 appears more than once in the review")

    def test_a_review_with_no_batched_files_says_no_file_needed_the_separate_review(self):
        model = check.build(measured(self.repo), judgement(), self.repo.path, shop(), bug={"findings": []},
                            disproof={"checks": []}, bug_scope=set())
        page.remember(model, self.work)
        rendered = page.render(model)
        self.assertIn("No changed file needed the separate bug review.", rendered)
        self.assertNotIn("The file-reading record includes", rendered)
        self.assertNotIn("A separate reader looked for bugs", rendered)
        self.assertNotIn("was not completed", rendered)
        self.assertEqual(rendered.count("No changed file needed the separate bug review."), 1)

    def test_duplicate_finding_ids_are_refused_by_the_report_after_the_retry_too(self):
        twin = dict(self.FINDING, what_goes_wrong="The order is stored twice.")
        bug_review.save(self.work, "bug-review.json", {"findings": [self.FINDING, twin]})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.disproof_retry(self.work)
        with self.assertRaisesRegex(check.Refused, "appears more than once"):
            check.checked(self.work)

    def test_a_failed_disproof_retry_is_still_reported_when_no_file_needed_the_separate_review(self):
        bug_review.save(self.work, "bug-review.json", {"findings": []})
        bug_review.save(self.work, "bug-batches.json", {"batches": []})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.disproof_retry(self.work)
        model = check.checked(self.work)
        page.remember(model, self.work)
        rendered = page.render(model)
        self.assertIn("No usable disproof result came back, even after one retry (bug-disproof.json is missing).", rendered)
        self.assertIn("No changed file needed the separate bug review.", rendered)
        self.assertNotIn("unchecked", rendered.split("<h2>Likely bugs</h2>")[1].split("</section>")[0])
