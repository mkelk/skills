"""The bug search is a choice made at the start of a report.

Stated intent (1.9.0): each report on a version of a change is made with or without the search, as the person chooses.
Not given, they are asked once with both rough prices; the choice is stored with the report; a finished report can add
the search on the same readings; a page without it says it was left out by choice, and "not completed" stays for a
wanted search that did not finish.
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

from test_report import SHOP, judgement, till_change

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")


class BugChoice(unittest.TestCase):
    def setUp(self):
        self.repo = till_change(self)
        self.work = tempfile.mkdtemp(prefix="report-choice-")
        self.addCleanup(shutil.rmtree, self.work)

    def run_script(self, script, *args, check=True):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], capture_output=True, text=True,
                              check=check)

    def facts(self, *args):
        return self.run_script("facts.py", "change", "--repo", self.repo.path, "--config", SHOP, "--out", self.work,
                               *args).stdout

    def write(self, name, value):
        with open(os.path.join(self.work, name), "w", encoding="utf-8") as f:
            json.dump(value, f)

    def readings(self):
        """Both readers' lists and the judgement, as a finished report holds them."""
        self.write("first.json", {"places": []})
        self.write("second.json", {"findings": []})
        self.run_script("readers.py", "seal", self.work)
        self.run_script("readers.py", "open", self.work)
        self.write("judgement.json", judgement())

    def kept(self):
        out = {}
        for name in ("first.json", "second.json", "judgement.json"):
            with open(os.path.join(self.work, name), "rb") as f:
                out[name] = f.read()
        return out

    def page(self):
        out = os.path.join(self.work, "page.html")
        self.run_script("page.py", self.work, "--out", out)
        with open(out, encoding="utf-8") as f:
            return f.read()

    def test_without_a_choice_the_person_is_given_both_prices_to_ask_about(self):
        said = self.facts()
        self.assertIn("not chosen yet", said)
        self.assertRegex(said, r"about USD \d+\.\d without the bug search, about USD \d+\.\d with it \(1 batch ")
        without, searched = (float(x.split()[0]) for x in said.split("about USD ")[1:3])
        self.assertGreater(searched, without)
        self.assertIn("A run that cannot ask must be told --bug-search yes or no", said)

    def test_the_choice_is_kept_with_the_report_and_not_asked_again(self):
        self.assertIn("left out by choice", self.facts("--bug-search", "no"))
        again = self.facts()
        self.assertIn("left out by choice", again)
        self.assertNotIn("not chosen yet", again)

    def test_a_change_that_moved_is_asked_about_again(self):
        self.facts("--bug-search", "yes")
        self.repo.commit("more", {"Ovens.md": "Two ovens.\n"})
        self.assertIn("not chosen yet", self.facts())
        refused = self.run_script("bug_review.py", "batches", self.work, check=False)
        self.assertIn("no yes to the bug search", refused.stderr)

    def test_a_report_made_without_the_search_says_it_was_left_out(self):
        self.facts("--bug-search", "no")
        refused = self.run_script("bug_review.py", "batches", self.work, check=False)
        self.assertIn("no yes to the bug search", refused.stderr)
        self.readings()
        html = self.page()
        self.assertIn("<h2>Bug search</h2><p>The separate bug search was left out of this report by choice.", html)
        for absent in ("was not completed", "Files not opened for the bug review", "file-reading record includes"):
            self.assertNotIn(absent, html)

    def test_without_a_choice_no_reader_is_started_and_no_batch_is_planned(self):
        said = self.facts()
        self.assertIn("Start no reader until the bug search is chosen", said)
        refused = self.run_script("bug_review.py", "batches", self.work, check=False)
        self.assertIn("no yes to the bug search", refused.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.work, "bug-batches.json")))

    def test_a_no_leaves_an_earlier_search_in_the_folder_off_the_page(self):
        self.facts("--bug-search", "yes")
        self.write("bug-review.json", {"findings": [{"id": "B1-1-F01", "path": "Bakery.Orders/CheckoutDesk.cs",
                   "start": 5, "end": 5, "function": "Place", "what_goes_wrong": "A full oven takes the order.",
                   "seriousness": 2}]})
        with open(os.path.join(self.work, "bug-reads.json"), "w", encoding="utf-8") as f:
            f.write("cut off")
        self.run_script("bug_review.py", "choose", self.work, "no")
        self.readings()
        html = self.page()
        self.assertIn("left out of this report by choice", html)
        self.assertNotIn("A full oven takes the order.", html)

    def test_a_wanted_search_that_did_not_finish_is_still_not_completed(self):
        self.facts("--bug-search", "yes")
        self.readings()
        html = self.page()
        self.assertIn("The separate bug review was not completed.", html)
        self.assertNotIn("left out of this report by choice", html)

    def test_a_search_added_back_keeps_its_batches_and_spent_retries(self):
        self.facts("--bug-search", "yes")
        self.run_script("bug_review.py", "batches", self.work)
        with open(os.path.join(self.work, "bug-batches.json"), "rb") as f:
            planned = f.read()
        self.run_script("bug_review.py", "model", self.work, "1", "the strong model")
        self.run_script("bug_review.py", "retry", self.work, "1")
        self.run_script("bug_review.py", "model", self.work, "1", "the strong model", "retry")
        self.run_script("bug_review.py", "finish", self.work)
        self.run_script("bug_review.py", "disproof-retry", self.work)
        self.run_script("bug_review.py", "choose", self.work, "no")
        self.run_script("bug_review.py", "choose", self.work, "yes")
        self.assertIn("Planned 1 batches.", self.run_script("bug_review.py", "batches", self.work).stdout)
        with open(os.path.join(self.work, "bug-batches.json"), "rb") as f:
            self.assertEqual(f.read(), planned)
        for spent in (("retry", self.work, "1"), ("disproof-retry", self.work)):
            self.assertIn("one ", self.run_script("bug_review.py", *spent, check=False).stderr)
        self.readings()
        html = self.page()
        self.assertIn("even after one retry", html)
        self.assertIn("Files not opened for the bug review", html)

    def test_a_finished_report_adds_the_search_on_the_same_readings(self):
        self.facts("--bug-search", "no")
        self.readings()
        self.page()
        kept = self.kept()
        self.run_script("check.py", "plan", self.work)
        self.run_script("bug_review.py", "choose", self.work, "yes")
        self.run_script("bug_review.py", "batches", self.work)
        with open(os.path.join(self.work, "bug-batches.json"), encoding="utf-8") as f:
            (batch,) = json.load(f)["batches"]
        for entry in batch["files"]:
            for command in ("read", "read-before") if entry["old"] else ("read",):
                part = 1
                while "; 0 parts remain." not in self.run_script(
                        "bug_review.py", command, self.work, entry["path"], "1", str(part)).stdout:
                    part += 1
        with open(os.path.join(self.work, "bug-batch-1.json"), "w", encoding="utf-8") as f:
            json.dump({"findings": []}, f)
        self.run_script("bug_review.py", "model", self.work, "1", "the strong model")
        self.run_script("bug_review.py", "finish", self.work)
        with open(os.path.join(self.work, "bug-disproof.json"), "w", encoding="utf-8") as f:
            json.dump({"checks": []}, f)
        html = self.page()
        self.assertIn("The review found no likely bugs that survived disproof.", html)
        self.assertNotIn("left out of this report by choice", html)
        self.assertEqual(self.kept(), kept)


if __name__ == "__main__":
    unittest.main()
