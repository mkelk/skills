"""The bug search is a choice made at the start of a report.

Stated intent (captain, 1.9.0): "could we have the skill in a with and without bughunt toggle at start?", and the
approved plan: not given, ask once with both rough prices; store it with the report; let a finished report add the
search on the same readings; a page without it says it was left out by choice, and "not completed" stays for a wanted
search that did not finish.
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

    def page(self):
        for name, value in (("first.json", {"places": []}), ("judgement.json", judgement())):
            with open(os.path.join(self.work, name), "w", encoding="utf-8") as f:
                json.dump(value, f)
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

    def test_a_report_made_without_the_search_says_it_was_left_out(self):
        self.facts("--bug-search", "no")
        refused = self.run_script("bug_review.py", "batches", self.work, check=False)
        self.assertIn("without the bug search", refused.stderr)
        html = self.page()
        self.assertIn("left out of this report by choice", html)
        for absent in ("was not completed", "Files not opened for the bug review", "file-reading record includes"):
            self.assertNotIn(absent, html)

    def test_a_wanted_search_that_did_not_finish_is_still_not_completed(self):
        self.facts("--bug-search", "yes")
        html = self.page()
        self.assertIn("The separate bug review was not completed.", html)
        self.assertNotIn("left out of this report by choice", html)

    def test_a_finished_report_adds_the_search_on_the_same_readings(self):
        self.facts("--bug-search", "no")
        self.page()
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


if __name__ == "__main__":
    unittest.main()
