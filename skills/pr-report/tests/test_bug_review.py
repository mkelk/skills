"""Approved round-three plan: independent bug review and complete function accounting."""
import contextlib, io, json, os, shutil, tempfile, unittest

from test_report import SERVICE, NOTE, change, judgement, measured, plain, shop, till_change
import bug_review, check, facts, page


class BugReview(unittest.TestCase):
    def setUp(self):
        self.repo = till_change(self)
        self.facts = measured(self.repo)
        self.facts["repo"] = self.repo.path
        self.work = tempfile.mkdtemp(prefix="report-bug-review-")
        self.addCleanup(shutil.rmtree, self.work)
        with open(os.path.join(self.work, "facts.json"), "w") as f:
            json.dump(self.facts, f)

    def test_file_record_and_independent_disproof_control_the_report(self):
        # Intent: the approved plan lists likely bugs and names changed files not read.
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            bug_review.read_file(self.work, SERVICE)
        self.assertIn("ChargeFor(loaves)", output.getvalue())
        reads = bug_review.load(self.work, "bug-reads.json")
        finding = {"id": "F01", "path": SERVICE, "start": 5, "end": 5, "function": "Reserve",
                   "what_goes_wrong": "A full oven still accepts the order.", "seriousness": 2}
        review = {"findings": [finding]}
        disproof = {"checks": [{"id": "F01", "stamp": bug_review.stamp(finding), "verdict": "confirmed",
                                 "reason": "The reservation no longer checks the oven's room."}]}
        model = check.build(self.facts, judgement(), self.repo.path, shop(), bug=review,
                            disproof=disproof, bug_reads=reads)
        self.assertEqual(model["bug_unread"], [NOTE])
        self.assertEqual(model["bug_findings"][0]["what"], "A full oven still accepts the order.")
        page.remember(model, self.work)
        rendered = page.render(model)
        self.assertIn("A full oven still accepts the order.", rendered)
        self.assertIn("Files not opened for the bug review", rendered)
        self.assertIn(NOTE, rendered)
        disproof["checks"][0]["verdict"] = "wrong"
        disproved = check.build(self.facts, judgement(), self.repo.path, shop(), bug=review,
                                disproof=disproof, bug_reads=reads)
        self.assertEqual(disproved["bug_findings"], [])
        finding["what_goes_wrong"] = "A different order is lost."
        with self.assertRaisesRegex(check.Refused, "changed after disproof"):
            check.build(self.facts, judgement(), self.repo.path, shop(), bug=review,
                        disproof=disproof, bug_reads=reads)

    def test_mechanical_lines_clear_but_executable_code_does_not(self):
        # Intent: the approved plan clears comments, punctuation, C# attributes and plain properties.
        path = "Bakery.Core/Oven.cs"
        before = "public class Oven\n{\n    public int Slots { get; set; }\n    public void Heat()\n    {\n        Start();\n    }\n}\n"
        after = "public class Oven\n{\n    // The oven reports its available space.\n    [Display(\n        Name = \"Capacity\")]\n    public int Capacity\n    {\n        get;\n        set;\n    }\n    public void Heat()\n    {\n        StartFan();\n    }\n}\n"
        repo = change(self, {path: before}, {path: after})
        measured_file = measured(repo)["files"][0]
        cleared = facts.expand(measured_file["spacing_new"])
        self.assertTrue({3, 4, 5, 6, 7, 8, 9, 10}.issubset(cleared))
        self.assertNotIn(13, cleared)

    def test_web_class_method_outside_a_sensitive_area_is_accounted_for(self):
        # Intent: the approved plan covers changed web functions in every area.
        path = "web/oven.ts"
        before = "class Oven {\n  heat() {\n    return 'cold';\n  }\n  ready = () => {\n    return false;\n  }\n}\n"
        after = before.replace("'cold'", "'warm'").replace("return false", "return true")
        repo = change(self, {path: before}, {path: after})
        found = measured(repo)
        piece = next(p for p in found["pieces"] if p["name"] == "heat")
        self.assertEqual(piece["function_range"], [2, 4])
        self.assertEqual(next(p for p in found["pieces"] if p["name"] == "ready")["function_range"], [5, 7])
        with self.assertRaisesRegex(check.Refused, "web/oven.ts:heat"):
            check.build(found, plain(), repo.path, shop())

    def test_non_sensitive_function_needs_its_own_skim_reason(self):
        # Intent: the approved plan accounts for changed functions in every area.
        path = "Bakery.Core/Oven.cs"
        before = "public class Oven\n{\n    public void Heat()\n    {\n        Start();\n    }\n}\n"
        after = before.replace("Start();", "StartFan();")
        repo = change(self, {path: before}, {path: after})
        found = measured(repo)
        piece = next(p for p in found["pieces"] if p["name"] == "Heat")
        self.assertEqual(piece["function_range"], [3, 6])
        with self.assertRaisesRegex(check.Refused, "Oven.cs:Heat"):
            check.build(found, plain(), repo.path, shop())
        given = plain(skim_reasons={"Desk": "The remaining lines can be skimmed.",
                                     path + ":Heat": "The oven starts its fan before baking."})
        model = check.build(found, given, repo.path, shop())
        self.assertEqual(model["unasked"][0]["name"], "Heat")

    def test_place_names_the_whole_function_range(self):
        # Intent: the approved plan makes places name function ranges.
        path = "Bakery.Core/Oven.cs"
        before = "public class Oven\n{\n    public void Heat()\n    {\n        Start();\n    }\n}\n"
        after = before.replace("Start();", "StartFan();")
        repo = change(self, {path: before}, {path: after})
        place = dict(judgement()["places"][0], ranges=[{"path": path, "start": 3, "end": 6}],
                     proof=[{"path": path, "line": 5}])
        given = plain(places=[place], skim_reasons={"Desk": "The remaining lines can be skimmed."})
        model = check.build(measured(repo), given, repo.path, shop())
        page.remember(model, self.work)
        self.assertIn("Heat (Oven.cs, lines 3 to 6)", page.render(model))
