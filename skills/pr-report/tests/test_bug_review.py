"""Independent bug review, source ranges and changed-function accounting."""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile, unittest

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
        # Intent: the page lists findings that survive disproof and names unopened files.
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
        # Intent: the report clears mechanical lines without clearing executable code.
        path = "Bakery.Core/Oven.cs"
        before = "public class Oven\n{\n    public int Slots { get; set; }\n    public void Heat()\n    {\n        Start();\n    }\n}\n"
        after = "public class Oven\n{\n    // The oven reports its available space.\n    [Display(\n        Name = \"Capacity\")]\n    public int Capacity\n    {\n        get;\n        set;\n    }\n    public void Heat()\n    {\n        StartFan();\n    }\n}\n"
        repo = change(self, {path: before}, {path: after})
        measured_file = measured(repo)["files"][0]
        cleared = (facts.expand(measured_file["spacing_new"]) | facts.expand(measured_file["mechanical_new"]) |
                   facts.expand(measured_file["declaration_new"]))
        self.assertTrue({3, 4, 5, 6, 7, 8, 9, 10}.issubset(cleared))
        self.assertNotIn(13, cleared)

    def test_web_class_method_outside_a_sensitive_area_is_accounted_for(self):
        # Intent: changed web functions outside sensitive areas need their own accounting.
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
        # Intent: an unplaced function needs its own reason to skim.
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
        # Intent: a place names the whole source range of its function.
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

    def test_removed_authorization_is_counted_and_can_be_in_a_place(self):
        # Intent: a removed access condition remains a required point even when its line is cleared.
        path = "Bakery.Auth/OrdersController.cs"
        before = "public class OrdersController\n{\n    [Authorize]\n    public void Submit()\n    {\n        SaveOrder();\n    }\n}\n"
        after = before.replace("    [Authorize]\n", "")
        repo = change(self, {path: before}, {path: after})
        found = measured(repo)
        self.assertEqual([(x["path"], x["line"]) for x in found["removed_conditions"]], [(path, 3)])
        self.assertFalse(found["small"]["ok"])
        self.assertEqual(found["radar"]["access"]["level"], "high")
        place = dict(judgement()["places"][0], ranges=[{"path": path, "side": "old", "start": 3, "end": 3}],
                     proof=[{"path": path, "line": 3}])
        given = plain(places=[place])
        model = check.build(found, given, repo.path, shop())
        self.assertEqual(model["counts"]["close"], 1)

    def test_added_plain_property_can_be_a_place_and_is_not_a_small_safe_change(self):
        # Intent: a bindable property in access code can be placed and is not automatically safe.
        path = "Bakery.Auth/OrderRequest.cs"
        before = "public class OrderRequest\n{\n    public string Name { get; set; }\n}\n"
        after = before.replace("\n}\n", "\n    public bool IsAdmin { get; set; }\n}\n")
        repo = change(self, {path: before}, {path: after})
        found = measured(repo)
        self.assertFalse(found["small"]["ok"])
        place = dict(judgement()["places"][0], ranges=[{"path": path, "start": 4, "end": 4}],
                     proof=[{"path": path, "line": 4}])
        model = check.build(found, plain(places=[place]), repo.path, shop())
        self.assertEqual(model["counts"]["close"], 1)

    def test_destructured_react_parameters_do_not_end_the_function_range(self):
        # Intent: a place links the component body, not the braces in its parameters.
        path = "web/Button.tsx"
        before = "export function Button({ label }: Props) {\n  return <button>{label}</button>;\n}\n"
        after = before.replace("<button>", "<button disabled>")
        repo = change(self, {path: before}, {path: after})
        piece = next(p for p in measured(repo)["pieces"] if p["name"] == "Button")
        self.assertEqual(piece["function_range"], [1, 3])

    def test_disproof_input_pins_both_change_commits(self):
        # Intent: the disproof reader can inspect the change without seeing a later checkout.
        bug_review.save(self.work, "bug-review.json", {"findings": []})
        with contextlib.redirect_stdout(io.StringIO()):
            bug_review.prepare(self.work)
        prepared = bug_review.load(self.work, "bug-disproof-input.json")
        self.assertEqual(prepared["base"], self.facts["change"]["base"])
        self.assertEqual(prepared["head"], self.facts["change"]["head"])

    def test_parallel_file_reads_keep_both_records(self):
        # Intent: concurrent changed-file reads do not overwrite each other's records.
        script = os.path.join(os.path.dirname(__file__), "..", "scripts", "bug_review.py")
        with bug_review.read_lock(self.work):
            blocked = subprocess.Popen([sys.executable, "-B", script, "read", self.work, SERVICE],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.addCleanup(lambda: blocked.poll() is None and blocked.terminate())
            with self.assertRaises(subprocess.TimeoutExpired):
                blocked.wait(timeout=1)
            self.assertFalse(os.path.exists(os.path.join(self.work, "bug-reads.json")))
        output, error = blocked.communicate(timeout=10)
        self.assertEqual(blocked.returncode, 0, error)
        self.assertIn("ChargeFor(loaves)", output)
        jobs = [subprocess.Popen([sys.executable, "-B", script, "read", self.work, path],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                for path in (SERVICE, NOTE) * 8]
        for job in jobs:
            out, err = job.communicate()
            self.assertEqual(job.returncode, 0, err)
            self.assertTrue(out)
        reads = bug_review.load(self.work, "bug-reads.json")
        self.assertEqual(set(reads), {SERVICE, NOTE})
        self.assertEqual(reads[SERVICE], self.facts["change"]["head"])
        self.assertEqual(reads[NOTE], self.facts["change"]["head"])
