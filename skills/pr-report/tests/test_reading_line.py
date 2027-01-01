"""The approved 1.7.0 plan ranks places and folds those past the reading line."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_report import SERVICE, OLD, NEW, SHOP, InBrowser, change, judgement, measured, shop
import check
import page


def script(name):
    with open(os.path.join(os.path.dirname(__file__), "..", "scripts", name), encoding="utf-8") as f:
        return f.read()


def reading_case(test, source_name="gitlab.py", beside=()):
    """A change with one new file and the place that covers it; `beside` adds new files no place covers."""
    path = "server/" + source_name
    source = script(source_name)
    repo = change(test, {SERVICE: OLD}, dict({"server/" + name: script(name) for name in beside},
                                             **{SERVICE: NEW, path: source}))
    first = copy.deepcopy(judgement()["places"][0])
    first.update(title="The helper changes", ranges=[{"path": path, "start": 1, "end": len(source.splitlines())}],
                 proof=[{"path": path, "line": 1}])
    second = copy.deepcopy(judgement()["places"][0])
    second.update(title="The checkout loses a condition", kind="decide")
    given = judgement()
    given["places"] = [first, second]
    given["skim_reasons"]["Desk"] = "The helper's remaining lines can be skimmed."
    return repo, given


def code(lines, word="slot"):
    return "".join("%s_%d = %d\n" % (word, i, i) for i in range(lines))


def ceiling_case(test, sizes, new, flagged):
    """Which places stay above the line: one for each file of `sizes`, in that order, then the checkout's removed
    condition, which a fixed rule requires. Each size is the file's changed code lines."""
    beside = {"server/beside%d.py" % i: code(199) for i in range(12)}
    before = {} if new else {path: "start = 0\n" for path in sizes}
    repo = change(test, dict(before, **{SERVICE: OLD}),
                  dict({path: before.get(path, "") + code(n) for path, n in sizes.items()}, **beside,
                       **{SERVICE: NEW}))
    given = judgement()
    base = given["places"][0]
    base.update(kind="decide", checklist=["tests-off"] if flagged else [])
    given["checklist"]["tests-off"]["flag"] = flagged
    first = 1 if new else 2
    given["places"] = [dict(copy.deepcopy(base), title=path, proof=[{"path": path, "line": first}],
                            ranges=[{"path": path, "start": first, "end": first + n - 1}])
                       for path, n in sizes.items()]
    given["places"].append(dict(copy.deepcopy(judgement()["places"][0]), title="The checkout loses a condition",
                                kind="decide"))
    given["skim_reasons"]["Desk"] = "The other new lines only set numbers."
    line = check.build(measured(repo), given, repo.path, shop())["reading_line"]
    return [p["above"] for p in line["places"]]


class ReadingLine(unittest.TestCase):
    def test_large_place_folds_and_required_place_stays_above(self):
        repo, given = reading_case(self)
        model = check.build(measured(repo), given, repo.path, shop())
        by_title = {p["title"]: p for p in model["places"]}
        self.assertTrue(by_title["The helper changes"]["below_line"])
        self.assertFalse(by_title["The checkout loses a condition"]["below_line"])
        self.assertEqual(model["reading_line"]["minimum"], 40)
        self.assertGreater(model["reading_line"]["eligible"], 40)
        work = tempfile.mkdtemp(prefix="report-reading-line-")
        self.addCleanup(shutil.rmtree, work)
        page.remember(model, work)
        rendered = page.render(model)
        self.assertIn("If you have more time", rendered)
        self.assertIn('class="pt extra"', rendered)

    def test_a_large_web_and_server_change_gets_its_share_not_the_floor(self):
        """Stated intent (1.8.0 plan, goal 1): 24% of the lines it sums, with 40 only as the least."""
        repo, given = reading_case(self, "page.py")
        line = check.build(measured(repo), given, repo.path, shop())["reading_line"]
        self.assertGreater(line["eligible"], 800)
        self.assertEqual(line["limit"], line["eligible"] * 24 // 100)
        self.assertGreater(line["limit"], 200)

    def test_reading_line_counts_only_web_and_server_lines_not_documentation(self):
        """Stated intent (1.8.0 plan, goal 1): the line takes its share of the non-cleared changed web and server lines."""
        path = "docs/guide.html"
        guide = os.path.join(os.path.dirname(__file__), "..", "guide.html")
        with open(guide, encoding="utf-8") as f:
            source = f.read()
        self.assertGreater(len(source.splitlines()), 300)
        repo = change(self, {SERVICE: OLD}, {SERVICE: NEW, path: source})
        measured_facts = measured(repo)
        model = check.build(measured_facts, judgement(), repo.path, shop())
        code = next(f for f in measured_facts["files"] if f["path"] == SERVICE)
        from facts import expand
        code_lines = sum(len(expand(code[key]) - expand(code["spacing_" + side]) -
                             expand(code["mechanical_" + side]) - expand(code["declaration_" + side]))
                         for side, key in (("new", "added"), ("old", "removed")))
        self.assertEqual(model["reading_line"]["eligible"], code_lines)
        self.assertEqual(model["reading_line"]["limit"], max(40, code_lines * 24 // 100))

    def test_disproof_does_not_move_a_fault_below_the_line(self):
        path = "server/gitlab.py"
        source_path = os.path.join(os.path.dirname(__file__), "..", "scripts", "gitlab.py")
        with open(source_path, encoding="utf-8") as f:
            source = f.read()
        repo = change(self, {}, {path: source})
        decision = copy.deepcopy(judgement()["places"][0])
        decision.update(title="The helper chooses a route", kind="decide",
                        ranges=[{"path": path, "start": 1, "end": 30}], proof=[{"path": path, "line": 1}])
        fault = copy.deepcopy(judgement()["places"][0])
        fault.update(title="The helper misses a response", ranges=[{"path": path, "start": 31, "end": 70}],
                     proof=[{"path": path, "line": 31}])
        given = judgement()
        given["places"] = [decision, fault]
        given["skim_reasons"] = {"Desk": "The remaining helper code needs a skim."}
        facts = measured(repo)
        before = check.build(facts, given, repo.path, shop())
        third = {"checks": [{"place": 2, "stamp": check.third_stamp(fault), "verdict": "wrong",
                             "reason": "The caller already checks the response."}]}
        after = check.build(facts, given, repo.path, shop(), third=third)
        states = lambda model: {p["title"]: p["below_line"] for p in model["places"]}
        self.assertEqual(states(before), {"The helper chooses a route": True, "The helper misses a response": False})
        self.assertEqual(states(after), states(before))
        self.assertEqual(after["counts"], before["counts"])

    def test_a_large_new_file_keeps_its_required_place_above_up_to_60_percent_of_the_code(self):
        """Stated intent (1.9.0 plan, goal 6): such a place stays while the must-read lines are at most 60% of the
        report's code. dotnet.py (205 lines) is about half of the code beside gitlab.py and keys.py, and nearly all of
        it alone."""
        for beside, folded in ((("gitlab.py", "keys.py"), False), ((), True)):
            with self.subTest(beside=beside):
                repo, given = reading_case(self, "dotnet.py", beside)
                model = check.build(measured(repo), given, repo.path, shop())
                place = next(p for p in model["places"] if p["title"] == "The helper changes")
                self.assertEqual(place["below_line"], folded)

    def test_flagged_places_stop_when_the_lines_above_pass_3000_and_fixed_rule_places_stay(self):
        """Stated intent (1.9.0 plan, goal 6): a flagged place stays while the must-read lines are at most 3,000; a
        place with lines a fixed rule requires always stays. No file here is new."""
        sizes = {"server/a.py": 1500, "server/b.py": 1500, "server/c.py": 1}
        self.assertEqual(ceiling_case(self, sizes, new=False, flagged=True), [True, True, False, True])

    def test_large_new_file_places_stop_when_the_lines_above_pass_3000(self):
        """Stated intent (1.9.0 plan, goal 6): the same ceiling for a place only a large new file requires. The files
        beside them keep the code large enough that 60% of it is more than 3,000 lines."""
        sizes = {"server/a.py": 1500, "server/b.py": 1500, "server/c.py": 200}
        self.assertEqual(ceiling_case(self, sizes, new=True, flagged=False), [True, True, False, True])

    def test_flagged_checklist_place_is_not_folded(self):
        repo, given = reading_case(self)
        given["places"][0]["checklist"] = ["tests-off"]
        given["checklist"]["tests-off"]["flag"] = True
        model = check.build(measured(repo), given, repo.path, shop())
        place = next(p for p in model["places"] if p["title"] == "The helper changes")
        self.assertFalse(place["below_line"])

    def test_check_plans_required_lines_and_records_the_reading_line(self):
        repo, given = reading_case(self, "dotnet.py", ("gitlab.py", "keys.py"))
        work = tempfile.mkdtemp(prefix="report-check-plan-")
        self.addCleanup(shutil.rmtree, work)
        scripts = os.path.join(os.path.dirname(__file__), "..", "scripts")
        def run(script, *args):
            return subprocess.run([sys.executable, os.path.join(scripts, script), *args],
                                  capture_output=True, text=True, check=True).stdout
        run("facts.py", "change", "--repo", repo.path, "--config", SHOP, "--out", work)
        run("check.py", "plan", work)
        with open(os.path.join(work, "check-plan.json"), encoding="utf-8") as f:
            plan = json.load(f)
        self.assertTrue(any(x["path"] == SERVICE and x["side"] == "old" for x in plan["required"]))
        self.assertEqual(plan["large_new_files"], ["server/dotnet.py"])
        with open(os.path.join(work, "first.json"), "w", encoding="utf-8") as f:
            json.dump({"places": []}, f)
        with open(os.path.join(work, "judgement.json"), "w", encoding="utf-8") as f:
            json.dump(given, f)
        run("check.py", work)
        with open(os.path.join(work, "judgement.json"), encoding="utf-8") as f:
            saved = json.load(f)["reading_line"]
        self.assertEqual(saved["share"], 0.24)
        self.assertEqual(saved["minimum"], 40)
        self.assertEqual([x["required"] for x in saved["places"]], [True, True])


class ReadingLineBrowser(InBrowser):
    def test_folded_place_still_counts_in_the_verdict(self):
        self.repo, given = reading_case(self)
        steps = ("var extra=document.querySelector('.pt.extra');"
                 "seen.push(extra.closest('details').open);"
                 "[].forEach.call(document.querySelectorAll('#points .pt [data-effect=green]'),function(x){x.click()});"
                 "word();extra.querySelector('[data-effect=red]').click();word();"
                 "extra.querySelector('[data-effect=green]').click();word()")
        self.assertEqual(self.open(steps, given), ["false", "Not known yet", "Do not approve yet", "You can approve"])
