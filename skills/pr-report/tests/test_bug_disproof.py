"""The approved 1.7.0 plan keeps disproof-rejected warnings visible."""
import os
import shutil
import tempfile
import unittest

from test_reading_line import reading_case
from test_report import measured, shop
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
