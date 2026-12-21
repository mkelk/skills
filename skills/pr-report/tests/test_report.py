"""Tests on small throw-away git repositories of a made-up shop.

Run: python3 -m unittest discover -s skills/pr-report/tests
"""
import base64, hashlib, json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
import check  # noqa: E402
import facts  # noqa: E402
import page  # noqa: E402
import setupfile  # noqa: E402

SHOP = os.path.join(HERE, "fixtures", "shop.json")


def shop():
    return setupfile.read(SHOP, "given with --config")


class Repo:
    def __init__(self, test):
        self.path = tempfile.mkdtemp(prefix="report-test-")
        test.addCleanup(shutil.rmtree, self.path)
        self.git("init", "-q", "-b", "master")

    def git(self, *args, **names):
        # No settings or names from whoever runs the tests.
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="Dev", GIT_AUTHOR_EMAIL="dev@example.com",
                   GIT_COMMITTER_NAME="Dev", GIT_COMMITTER_EMAIL="dev@example.com")
        env.update(names)
        subprocess.run(["git", "-C", self.path, *args], check=True, capture_output=True, env=env)

    def commit(self, message, files):
        for name, text in files.items():
            full = os.path.join(self.path, name)
            if text is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return f.read()


class LineCounts(unittest.TestCase):
    def test_a_change_before_a_long_unchanged_ending_adds_up(self):
        # Intent: facts.py reports any change with git's own line count.
        # Defect: with the histogram diff, asking for no context marks 7+10 lines in this pair where git counts 4+7.
        repo = Repo(self)
        repo.commit("base", {"Core/ParcelMapper.cs": fixture("parcel_before.cs")})
        repo.git("checkout", "-q", "-b", "change")
        repo.commit("change", {"Core/ParcelMapper.cs": fixture("parcel_after.cs")})

        result = facts.collect(repo.path, "change", shop())

        (mapper,) = result["files"]
        self.assertEqual(result["totals"], {"lines": 11, "files": 1})
        for side, key, count in (("after", "added", 4), ("before", "removed", 7)):
            numbers = [n for a, b in mapper[key] for n in range(a, b + 1)]
            self.assertEqual(len(numbers), count)
            # Every reported number is a real line of that side of the file.
            self.assertLessEqual(max(numbers), len(fixture("parcel_%s.cs" % side).splitlines()))


SERVICE = "Bakery.Orders/CheckoutDesk.cs"
NOTE = "docs/ovens.md"
RECIPE = "Bakery.Core/Recipe.cs"
OVEN = "class Oven {\n    void Heat() {\n        preheat();\n        steam();\n        vent();\n    }\n}\n"
HOSTILE = '<b onmouseover=grab()>'
OLD = """public class CheckoutDesk
{
    public void Reserve(int loaves)
    {
        if (loaves > ovenRoom)
            return;
        ChargeFor(loaves);
    }
}
"""
NEW = """public class CheckoutDesk
{
    public void Reserve(int loaves)
    {
        ChargeFor(loaves); // %s
    }
}
""" % HOSTILE


def till_change(test):
    repo = Repo(test)
    repo.commit("base", {SERVICE: OLD, NOTE: "Ovens.\n"})
    repo.git("checkout", "-q", "-b", "change")
    repo.commit("change", {SERVICE: NEW, NOTE: "Ovens.\nBake\u2067 at six.\n"})
    return repo


def answers():
    return [{"label": "Keep", "effect": "green", "record": "As wanted."},
            {"label": "Restore", "effect": "red", "record": "Put it back."},
            {"label": "Ask the baker", "effect": "open", "record": "Find out."}]


def judgement():
    return {
        "title": HOSTILE, "summary": "Ordering changed.", "walk": "Order one loaf.",
        "places": [{"title": "An order needs no free oven", "kind": "fault", "text": "Nothing looks for room.",
                    "answer": "The test of room is gone.", "proof": [{"path": SERVICE, "line": 5}],
                    "question": "Should a full oven take orders?", "options": answers(),
                    "ranges": [{"path": SERVICE, "start": 3, "end": 6}]}],
        "parts": [{"name": "Desk", "what": "Ordering", "column": 0, "match": ["."]}],
        "skim_reasons": {"Desk": "Words only.", SERVICE: "Seen in the point."},
        "asked": [], "radar": {k: {"why": "Looked at."} for k in check.directions(shop())},
        "checklist": {c["id"]: {"answer": "Nothing here.", "flag": False} for c in shop()["checklist"]},
    }


class Page(unittest.TestCase):
    def setUp(self):
        self.repo = till_change(self)
        self.facts = facts.collect(self.repo.path, "change", shop())

    def build(self, j, **readers):
        return check.build(self.facts, j, self.repo.path, shop(), **readers)

    def render(self, j):
        model = self.build(j)
        page.remember(model, self.repo.path)
        return page.render(model)

    def test_outside_text_reaches_the_page_only_as_text(self):
        # Intent: all outside text escaped and treated as data, hover explanations included.
        j = judgement()
        j["terms"] = {"Ordering": HOSTILE}
        html = self.render(j)
        self.assertNotIn("<b onmouseover", html)
        self.assertIn('data-tip="&lt;b onmouseover=grab()&gt;">Ordering</span>', html)
        # The hover text of the proof link holds the linked line itself.
        self.assertIn("ChargeFor(loaves); // &lt;b", html)

    def test_every_changed_file_can_be_opened(self):
        # Intent: every changed file can be opened from the page. A removed file exists only before the change.
        self.repo.git("rm", "-q", NOTE)
        self.repo.git("commit", "-q", "-m", "remove the oven notes")
        self.facts = facts.collect(self.repo.path, "change", shop())
        j = judgement()
        j["skim_reasons"] = {"Desk": "Words only.", SERVICE: "Seen in the point."}
        html = self.render(j)
        change = self.facts["change"]
        for sha, path in ((change["head"], SERVICE), (change["base"], NOTE)):
            self.assertIn('class="file" href="%s/-/blob/%s/%s"' % (shop()["web_url"], sha, path), html)

    def test_a_line_with_a_direction_changing_character_is_not_approved_unread(self):
        # Intent: direction-changing characters can hide what a line does, so their file is never approved unread.
        docs = next(f for f in self.facts["files"] if f["path"] == NOTE)
        self.assertFalse(docs["proven"])
        self.assertEqual(self.build(judgement())["counts"]["unread"], 0)

    def test_what_would_let_a_wrong_yes_through_is_refused(self):
        # Intent: the answers decide whether the change can be approved, so each point must be able to end in "no"
        # and "not known", a removed check about money is never settled for the person, a finding cannot vanish, and
        # links must be real.
        def settled(j):
            j["places"][0].update(kind="settled", ranges=[{"path": SERVICE, "side": "old", "start": 5, "end": 6}])

        def no_red(j):
            j["places"][0]["options"][1]["effect"] = "open"

        def bad_link(j):
            j["places"][0]["proof"] = [{"path": SERVICE, "line": 400}]

        for spoil, said in ((settled, "a person decides"), (no_red, "each of green, red and open"),
                            (bad_link, "do not exist")):
            j = judgement()
            spoil(j)
            with self.subTest(said), self.assertRaisesRegex(check.Refused, said):
                self.build(j)
        found = {"findings": [{"id": "1", "title": "The oven note is wrong", "path": NOTE, "start": 2, "end": 2}]}
        with self.assertRaisesRegex(check.Refused, "keep it or drop it"):
            self.build(judgement(), second=found)


def change(test, before, after, message="change"):
    repo = Repo(test)
    repo.commit("base", dict({"readme.md": "x\n"}, **before))
    repo.git("checkout", "-q", "-b", "change")
    repo.commit(message, after)
    return repo


def measured(repo, target="change"):
    return facts.collect(repo.path, target, shop())


SHELVES = """class Pantry {
    var fresh = loaves
        .Where(l => l.BakedToday);
    var sellable = loaves
        .Where(l => l.BakedToday);
}
"""
OVEN_TEST = """class OvenTests {
    [TestMethod]
    public void Heats() {
        oven.Heat();
        Assert.AreEqual(230, oven.Degrees);
    }
}
"""


class Map(unittest.TestCase):
    def test_an_arrow_letter_covers_no_box_and_no_other_letter(self):
        """Stated intent: the map is read to see who calls what, so no letter hides a box's words or another letter."""
        layouts = {
            "one column, a call passing the middle boxes": ((0, 0, 0, 0), [(3, 1)]),
            "second column, a call passing one box": ((0, 0, 1, 1, 1), [(2, 4)]),
            "a call that skips a column": ((0, 1, 2, 2), [(0, 3)]),
            "calls that cross": ((0, 0, 0, 1, 1, 1), [(0, 5), (2, 3)]),
            "neighbours calling each other": ((0, 0, 0), [(1, 2), (2, 1)]),
        }
        def over(a, b):
            return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
        for name, (columns, calls) in layouts.items():
            with self.subTest(name):
                parts = [{"name": "Shelf %d" % i, "what": "Bread", "column": c, "places": [], "lines": 1, "close": 0,
                          "skim": 1, "unread": 0, "url": ""} for i, c in enumerate(columns)]
                arrows = [{"from": a, "to": b, "label": "fills", "url": "u", "at": "Shelf.cs:9"} for a, b in calls]
                svg = page.map_svg(parts, arrows, {})
                boxes, letters = ([tuple(map(float, m)) for m in re.findall(
                    r'<rect class="%s[^"]*" x="(-?\d+)" y="(-?\d+)" width="(\d+)" height="(\d+)"' % kind, svg)]
                    for kind in ("bx", "badge"))
                self.assertEqual((len(boxes), len(letters)), (len(parts), len(arrows)))
                for i, mark in enumerate(letters):
                    self.assertFalse([b for b in boxes + letters[i + 1:] if over(mark, b)])
                if "passing" not in name:
                    continue
                # The arrow itself must go round the box it passes, not through it.
                (start, end), path = calls[0], re.search(r'<path class="ar" d="M([^"]*)"', svg).group(1)
                n = [float(v) for v in re.findall(r"-?\d+", path)]
                pts = list(zip(n[::2], n[1::2]))
                if len(pts) == 2:
                    pts = [pts[0], pts[0], pts[1], pts[1]]
                passed = [b for i, b in enumerate(boxes) if i not in (start, end) and columns[i] == columns[start]]
                for step in range(101):
                    t = step / 100
                    x, y = (sum(k * p[j] for k, p in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3),
                                                         pts)) for j in (0, 1))
                    self.assertFalse([b for b in passed if b[0] < x < b[0] + b[2] and b[1] < y < b[1] + b[3]])
                    self.assertTrue(-2 <= x <= 752)


class Unread(unittest.TestCase):
    def test_the_person_is_told_when_another_copy_of_the_branch_differs(self):
        # Intent: the report is about the version being approved, and a fetch does not move a local branch.
        repo = change(self, {RECIPE: "rye\n"}, {RECIPE: "spelt\n"})
        repo.git("update-ref", "refs/remotes/origin/change", "HEAD")
        repo.git("reset", "-q", "--hard", "HEAD")
        repo.commit("not pushed yet", {RECIPE: "oat\n"})
        work = tempfile.mkdtemp(prefix="report-work-")
        self.addCleanup(shutil.rmtree, work)

        def run(target):
            return subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "facts.py"), target, "--repo",
                                   repo.path, "--config", SHOP, "--out", work], check=True, capture_output=True, text=True).stdout

        self.assertIn("Run again with origin/change", run("change"))
        self.assertIn("Run again with change", run("origin/change"))
        self.assertEqual(measured(repo, "origin/change")["change"]["branch"], "change")

    def test_a_small_change_that_loosens_something_is_read(self):
        # Intent: a small change is approved unread only when it removes no condition or test and touches no
        # access to data.
        view = "@if (User.IsBaker)\n{\n<a>Edit</a>\n}\n"
        loosened = {
            "a filter that also stands elsewhere": (
                "Bakery.Api/Pantry.cs", SHELVES, SHELVES.replace("        .Where(l => l.BakedToday);\n", "        ;\n", 1)),
            "a condition on a page": ("Web/Views/Loaf.cshtml", view, "<a>Edit</a>\n"),
            "a test switched off": ("Tests/OvenTests.cs", OVEN_TEST, OVEN_TEST.replace("[TestMethod]", "[TestMethod, Ignore]")),
            "an assertion removed": ("Tests/OvenTests.cs", OVEN_TEST,
                                     OVEN_TEST.replace("        Assert.AreEqual(230, oven.Degrees);\n", "")),
            "a new open address": ("Bakery.Api/Orders.cs", "class Orders {\n}\n",
                                   'class Orders {\n    api.MapDelete("/orders/{id}", Drop);\n}\n'),
        }
        for name, (path, before, after) in loosened.items():
            with self.subTest(name):
                self.assertFalse(measured(change(self, {path: before}, {path: after}))["small"]["ok"])

    def test_a_neutral_text_that_gains_a_link_or_a_swapped_file_is_not_a_proven_translation(self):
        # Intent: translations are approved unread only when no text gained a link and only texts changed.
        def resx(value, kind=""):
            return '<root>\n  <data name="badge"%s>\n    <value>%s</value>\n  </data>\n</root>\n' % (kind, value)

        typed = ' type="System.Resources.ResXFileRef, System.Windows.Forms"'
        for name, path, before, after in (
                ("link", "Shopfront/i18n/en.json", '{"a": "Open"}\n', '{"a": "Open", "b": "See https://bread.invalid"}\n'),
                ("file", "Res/Badges.resx", resx("loaf.png", typed), resx("bun.png", typed))):
            with self.subTest(name):
                (result,) = measured(change(self, {path: before}, {path: after}))["files"]
                self.assertFalse(result["proven"])

    def test_lines_are_told_apart_in_the_merge_result(self):
        # Intent: the page names the lines that passed no smaller merge request, also when the main branch changed
        # the same file meanwhile and when a line was written while resolving the merge.
        repo = Repo(self)
        path = RECIPE
        body = "".join("flour %d\n" % i for i in range(1, 21))
        repo.commit("base", {path: body})
        repo.git("checkout", "-q", "-b", "season")
        repo.git("checkout", "-q", "-b", "starter")
        repo.commit("starter", {path: body.replace("flour 10\n", "flour 10\nproofed\n")})
        repo.git("checkout", "-q", "season")
        repo.git("merge", "-q", "--no-ff", "-m", "Starter\n\nSee merge request bakery/web!1", "starter")
        repo.commit("hurried", {path: body.replace("flour 10\n", "flour 10\nproofed\n").replace("flour 18\n", "flour 18\nhurried\n")})
        repo.git("checkout", "-q", "master")
        repo.commit("main moves", {path: "salt\nwater\nyeast\n" + body})
        repo.git("merge", "-q", "--no-ff", "--no-commit", "season")
        with open(os.path.join(repo.path, path), "a", encoding="utf-8") as f:
            f.write("settled while merging\n")
        repo.git("commit", "-q", "-a", "-m", "Season\n\nSee merge request bakery/web!2")
        with open(os.path.join(repo.path, path), encoding="utf-8") as f:
            merged = f.read().splitlines()

        found = measured(repo, "2")["outside"]["files"][path]

        self.assertEqual([merged[n - 1] for a, b in found for n in range(a, b + 1)], ["hurried", "settled while merging"])

    def test_the_reader_is_told_every_issue_and_every_file_to_check(self):
        # Intent: the judgement must answer every issue and read every file the checklist points at.
        names = ["Bakery/Checkout%02d.cs" % i for i in range(30)]
        repo = change(self, {}, {n: "class Checkout {}\n" for n in names}, message="Autumn prices #2087")
        text = facts.digest(measured(repo), shop())
        self.assertIn("#2087", text)
        self.assertEqual([n for n in names if "    %s:" % n not in text], [])


def plain(**changes):
    """A judgement with no places, for a change nothing needs reading in."""
    return dict(judgement(), **dict({"places": [], "skim_reasons": {"Desk": "Seen."}}, **changes))


def lacking(test, build):
    """The keys a skim_reasons refusal asks for, each with what its line says it needs, in the refusal's order."""
    with test.assertRaisesRegex(check.Refused, "skim_reasons lacks") as caught:
        build()
    return re.findall(r'^  ("[^"]*"): "<(.*)>",$', str(caught.exception), re.M)


class Judged(unittest.TestCase):
    def setUp(self):
        # Outside the repository, so that committing there never picks up the report's own files.
        self.work = tempfile.mkdtemp(prefix="report-kept-")
        self.addCleanup(shutil.rmtree, self.work)

    def build(self, repo, given, **readers):
        return check.build(measured(repo), given, repo.path, shop(), **readers)

    def render(self, model, repo):
        page.remember(model, self.work)
        return page.render(model)

    def test_database_lines_must_be_in_a_place(self):
        # Intent: lines that must be read closely are always in a place, never only counted.
        repo = till_change(self)
        repo.commit("table", {"Bakery.Data/Migrations/0007_Shelves.cs": "class Shelves {}\n"})
        with self.assertRaisesRegex(check.Refused, "Migrations/0007_Shelves.cs"):
            self.build(repo, judgement())

    def test_two_answers_cannot_read_the_same(self):
        # Intent: the page must tell which answer was chosen, or a "no" could count as a "yes".
        repo = till_change(self)
        given = judgement()
        given["places"][0]["options"][0]["record"] = "Put it back."
        with self.assertRaisesRegex(check.Refused, "share a record sentence"):
            self.build(repo, given)

    def test_the_page_says_when_the_whole_change_may_be_approved_unread(self):
        # Intent: the page says so, with the rule, unless the judgement flagged something.
        repo = change(self, {RECIPE: "rye\n"}, {RECIPE: "spelt\n", "Tests/RecipeTests.cs": "class R {}\n"})
        sentence = "The whole change can probably be approved unread"
        self.assertIn(sentence, self.render(self.build(repo, plain()), repo))
        # One test line for two of code is measured medium on proof; a reader who raises it is heeded.
        raised = plain()
        raised["radar"]["proof"] = {"why": "The new test asserts nothing.", "level": "high"}
        self.assertNotIn(sentence, self.render(self.build(repo, raised), repo))
        flagged = plain()
        item = next(iter(flagged["checklist"]))
        flagged["checklist"][item] = {"answer": "Worth a look.", "flag": True}
        self.assertNotIn(sentence, self.render(self.build(repo, flagged), repo))

    def test_the_page_gives_a_reading_time_for_the_close_reading(self):
        # Intent (similar-tools comparison, reading time): minutes from read-closely lines and the words of the points.
        asked = [{"title": "a b", "text": "c d", "answer": None, "question": "e f"}]
        self.assertEqual(1, page.reading_minutes(0, asked))
        self.assertEqual(3, page.reading_minutes(50, asked))
        self.assertEqual(2, page.reading_minutes(0, [{"title": "w " * 300, "text": "", "answer": None, "question": ""}]))
        repo = change(self, {RECIPE: "rye\n"}, {RECIPE: "spelt\n"})
        self.assertRegex(self.render(self.build(repo, plain()), repo), r"About \d+ minutes? to read closely")

    def test_a_small_code_change_without_tests_may_be_approved_unread(self):
        # Intent: small and away from sensitive areas is enough; the page says that no test changed.
        repo = change(self, {RECIPE: "rye\n"}, {RECIPE: "spelt\n"})
        html = self.render(self.build(repo, plain()), repo)
        self.assertIn("The whole change can probably be approved unread", html)
        self.assertIn("No test changed with it.", html)

    def test_the_page_says_when_it_shows_only_part_of_a_place(self):
        # Intent: the person is never led to believe they saw all the lines a question covers.
        path = RECIPE
        repo = change(self, {path: "rye\n"}, {path: "".join("step %d\n" % i for i in range(60))})
        given = judgement()
        given["places"][0].update(ranges=[{"path": path, "start": 1, "end": 60}], proof=[{"path": path, "line": 1}])
        given["skim_reasons"] = {"Desk": "Seen."}
        self.assertRegex(self.render(self.build(repo, given), repo), r"This shows \d+ of the 61 changed lines")

    def test_a_part_shows_its_lines_to_skim_with_the_lines_around_them(self):
        # Intent: the person can go from a part straight to the code it says to skim, and sees only those lines
        # marked (asked for with filtering the part table on lines in points, to skim or unread).
        path = RECIPE
        repo = change(self, {path: OVEN}, {path: OVEN.replace("preheat();", "warm();").replace("vent();", "open();")})
        given = plain(places=judgement()["places"])
        given["places"][0].update(ranges=[{"path": path, "start": 3, "end": 3}], proof=[{"path": path, "line": 3}])
        (part,) = self.build(repo, given)["parts"]
        (block,) = part["code"]["skim"]["blocks"]
        changed = [(r["old_text"], r["new_text"], r["other"]) for r in block["rows"] if r["kind"] == "change"]
        # The line in the point is shown only as context, since it lies two lines above.
        self.assertEqual(changed, [("        preheat();", "        warm();", True), ("        vent();", "        open();", False)])
        self.assertEqual(part["code"]["skim"]["left"], [])

    def test_code_shown_side_by_side_ends_at_the_last_line_of_the_file(self):
        # Defect: an empty row numbered past the end of the file closed the code beside a line added at the end.
        repo = change(self, {RECIPE: "rye\n"}, {RECIPE: "rye\nspelt\n"})
        (part,) = self.build(repo, plain())["parts"]
        (block,) = part["code"]["unread"]["blocks"]
        self.assertEqual([(r["kind"], r["old"], r["new"], r["old_text"], r["new_text"]) for r in block["rows"]],
                         [("same", 1, 1, "rye", "rye"), ("change", None, 2, None, "spelt")])

    def test_the_page_says_when_it_leaves_out_lines_to_skim(self):
        # Intent: the person is never led to believe they saw all of a part's lines to skim.
        repo = change(self, {RECIPE: "rye\n"}, {RECIPE: "".join("step %d\n" % i for i in range(300))})
        html = self.render(self.build(repo, plain()), repo)
        # 300 added lines and 1 removed are all to skim; each shown row holds one of them, up to the room a part has.
        self.assertIn("This shows %d of the 301 lines to skim here" % check.CODE_ROOM, html)

    def test_two_places_in_one_function_keep_their_numbers(self):
        # Intent: a place keeps its number and its answers while its code is unchanged.
        path = RECIPE
        repo = change(self, {path: OVEN}, {path: OVEN.replace("preheat();", "warm();").replace("vent();", "open();")})
        given = plain(places=judgement()["places"])
        given["places"][0].update(ranges=[{"path": path, "start": 3, "end": 3}], proof=[{"path": path, "line": 3}])
        given["places"].append(dict(given["places"][0], title="And the vent",
                                    ranges=[{"path": path, "start": 5, "end": 5}]))
        first = self.build(repo, given)
        page.remember(first, self.work)
        repo.commit("elsewhere", {"docs/hours.md": "Six.\n"})
        again = self.build(repo, given)
        page.remember(again, self.work)
        self.assertEqual([p["id"] for p in again["places"]], [p["id"] for p in first["places"]])
        self.assertEqual([p["since"] for p in again["places"]], ["Same as last time"] * 2)

    def test_a_point_keeps_the_number_it_was_shown_with(self):
        # Intent: the person finds a point under the same number in the report on a changed version.
        path = RECIPE
        repo = change(self, {path: OVEN}, {path: OVEN.replace("preheat();", "warm();").replace("vent();", "open();")})
        given = plain(places=judgement()["places"])
        given["places"][0].update(ranges=[{"path": path, "start": 3, "end": 3}], proof=[{"path": path, "line": 3}])

        def shown():
            html = self.render(self.build(repo, given), repo)
            cards = re.findall(r'data-title="([^"]*)"><div class="k">Point (\d+) ', html)
            strip = re.findall(r'data-n="(\d+)" aria-label="Point \d+: ([^"]*)"', html)
            self.assertEqual([(t, n) for n, t in strip], cards)
            return {title: int(number) for title, number in cards}

        first = shown()
        asked = given["places"][0]["title"]
        self.assertEqual((first[asked], first["The report ran no tests"]), (1, 2))
        given["places"].insert(0, dict(given["places"][0], title="The vent matters more",
                                       ranges=[{"path": path, "start": 5, "end": 5}],
                                       proof=[{"path": path, "line": 5}]))
        repo.commit("elsewhere", {"docs/hours.md": "Six.\n"})
        again = shown()
        self.assertEqual({k: v for k, v in again.items() if k in first}, first)
        self.assertEqual(again["The vent matters more"], len(first) + 1)

    def test_a_doubted_answer_keeps_its_number_beside_a_new_question_on_the_same_lines(self):
        # Intent: answers and doubts stay with their point in the report on a changed version.
        path = RECIPE
        repo = change(self, {path: "rye\n"}, {path: "spelt\n"})
        given = plain(places=judgement()["places"])
        given["places"][0].update(kind="settled", title="Spelt bakes like rye", ranges=[{"path": path, "start": 1, "end": 1}],
                                  proof=[{"path": path, "line": 1}])
        number = lambda: dict((title, n) for n, title in re.findall(
            r'id="p(\d+)" data-fp="\w+" data-title="([^"]*)"', self.render(self.build(repo, given), repo)))
        first = number()["Spelt bakes like rye"]
        given["places"].insert(0, dict(given["places"][0], kind="decide", title="Does it need longer?"))
        repo.commit("again", {path: "oat\n"})
        self.assertEqual(number()["Spelt bakes like rye"], first)

    def test_a_place_says_how_many_lines_it_covers(self):
        # Intent: a point says how much code its question is about, also when an earlier point holds the same lines.
        path = RECIPE
        repo = change(self, {path: "rye\n"}, {path: "spelt\n"})
        given = plain(places=judgement()["places"])
        given["places"][0].update(ranges=[{"path": path, "start": 1, "end": 1}], proof=[{"path": path, "line": 1}])
        given["places"].append(dict(given["places"][0], title="The same grain again"))
        html = self.render(self.build(repo, given), repo)
        self.assertEqual(re.findall(r'tabindex="0"[^>]*>(\d+ changed lines?)</span>', html), ["2 changed lines"] * 2)
        self.assertIn("2 changed lines in 1 file ", html)

    def test_sensitive_code_with_no_question_is_listed_with_its_own_reason(self):
        # Intent: no changed function in a sensitive area is left to skim without being named.
        before = ("\ufeffusing Bakery;\n\nclass CheckoutDesk\n{\n    public void Reserve()\n    {\n        ChargeFor(2);\n    }\n\n"
                  "    public void Slots()\n    {\n        Load(24);\n    }\n\n"
                  "    public void Cancel()\n    {\n        GiveBack(5);\n    }\n}\n")
        after = (before.replace("using Bakery;", "using Bakery.Orders;").replace("ChargeFor(2)", "ChargeFor(4)")
                 .replace("Load(24)", "Load(48)").replace("\n    public void Cancel()\n    {\n        GiveBack(5);\n    }\n", ""))
        repo = change(self, {SERVICE: before}, {SERVICE: after})
        given = plain(places=judgement()["places"])
        given["places"][0].update(ranges=[{"path": SERVICE, "start": 7, "end": 7}], proof=[{"path": SERVICE, "line": 7}])
        given["skim_reasons"] = {"Desk": "Seen.", SERVICE: "Seen as one file."}
        asked = lacking(self, lambda: self.build(repo, given))
        self.assertEqual([k for k, _ in asked], ['"%s:Slots"' % SERVICE, '"%s:Cancel"' % SERVICE])
        # The removed function has only lines before the change, and the refusal points at them.
        self.assertIn("(new 12-12; old 12-12)", asked[0][1])
        self.assertIn("(old 15-15, 17-17)", asked[1][1])
        given["skim_reasons"].update({SERVICE + ":Slots": "Only the count moved.", SERVICE + ":Cancel": "only  the count moved"})
        with self.assertRaisesRegex(check.Refused, "one sentence.*: %s:Slots, %s:Cancel$" % (SERVICE, SERVICE)):
            self.build(repo, given)
        given["skim_reasons"].update({SERVICE + ":Slots": "Takes twice the slots.", SERVICE + ":Cancel": "No caller is left."})
        html = self.render(self.build(repo, given), repo)
        self.assertIn("Money and access code with no question (2)", html)
        rows = re.findall(r'>(\w+)</a><small>.*?(\d+ lines?)(, all removed)?</small></th><td>([^<]*)</td>',
                          html.split("with no question (2)")[1].split("</table>")[0], re.S)
        self.assertEqual(rows, [("Slots", "2 lines", "", "Takes twice the slots."),
                                ("Cancel", "2 lines", ", all removed", "No caller is left.")])

    def test_each_changed_function_is_listed_under_its_own_name(self):
        # Intent: the list of functions with no question names the function that changed, and each one on its own.
        before = ("class CheckoutDesk\n{\n"
                  "    public void Close()\n    {\n        shelves.Put(\n            new Shelf(\"rye\"));\n    }\n\n"
                  "    public void Rename()\n    {\n        Print();\n    }\n\n"
                  "    public void Open()\n    {\n        Print();\n    }\n\n"
                  "    public void Bake(int loaves)\n    {\n        Knead();\n    }\n\n"
                  "    public void Bake(string order)\n    {\n        Proof();\n    }\n}\n")
        after = (before.replace('new Shelf("rye")', 'new Shelf("oat")')
                 .replace("    public void Open()", '    [Authorize(\n        "baker")]\n    public void Open()')
                 .replace("Knead();", "Fold();").replace("Proof();", "Rest();")
                 .replace("Bake(int loaves)", "Bake(long loaves)").replace("Bake(string order)", "Bake(Guid order)"))
        repo = change(self, {SERVICE: before}, {SERVICE: after})
        found = measured(repo)
        self.assertEqual([p["name"] for p in found["pieces"]],
                         ["Close", "Open", "Bake (line 21)", "Bake (line 26)"])
        # The reader writes each reason from that entry's lines, so they are not merged under a shared name.
        self.assertIn("Bake (line 21)\n    changed lines: new 21-21, 23-23; old 19-19, 21-21\n"
                      "- %s:Bake (line 26)\n    changed lines: new 26-26, 28-28; old 24-24, 26-26\n" % SERVICE,
                      facts.digest(found, shop()))

    def test_a_reader_range_where_nothing_changed_costs_a_sentence_not_the_page(self):
        # Intent (ten-change test): one second-reader range that misses the change left no page at all. A reader's file
        # is never edited once written, so the judgement keeps the finding by its number or drops it, and the page says so.
        repo = till_change(self)
        found = {"findings": [{"id": "1", "title": "Room is never checked", "path": SERVICE, "start": 5, "end": 5},
                              {"id": "2", "title": "The class is wrong", "path": SERVICE, "start": 1, "end": 1},
                              {"id": "3", "title": "The oven guide is old", "path": "docs/guide.md", "start": 1, "end": 3}]}
        given = judgement()
        given["places"][0]["second"] = ["1", "2"]
        with self.assertRaisesRegex(check.Refused, r"second reader's 3 'The oven guide is old' points at docs/guide.md, "
                                                   r"lines 1 to 3, which holds no changed line\. Do not edit second.json"):
            self.build(repo, given, second=found)
        given["dropped"] = [{"from": "second", "id": "3", "why": "The guide is not part of this change."}]
        html = self.render(self.build(repo, given, second=found), repo)
        self.assertIn("finding 2, “The class is wrong”, points at %s, line 1, where nothing changed. "
                      "Claude kept it in a point by its number." % SERVICE, html)
        self.assertIn("finding 3, “The oven guide is old”, points at docs/guide.md, lines 1 to 3, where nothing changed. "
                      "Claude did not make it a point; the reason is listed below.", html)
        self.assertNotIn("finding 1,", html)

    def test_a_skim_reason_under_a_key_the_report_does_not_take_is_refused_with_the_keys_it_takes(self):
        # Intent (ten-change test): a refusal of skim_reasons says how to fix it.
        repo = till_change(self)
        with self.assertRaisesRegex(check.Refused, '"Dsk"\\. A key is the name of a part, the path of a changed file'):
            self.build(repo, dict(judgement(), skim_reasons={"Desk": "Seen.", "Dsk": "Seen."}))
        # The one line to skim is the oven note's; the point holds the rest.
        self.assertEqual(lacking(self, lambda: self.build(repo, dict(judgement(), skim_reasons={}))),
                         [('"Desk"', "why the rest of this part only needs skimming: 1 line to skim")])

    def test_rewriting_outside_lines_reopens_their_question(self):
        # Intent: an answer about lines no smaller merge request covered holds only for the text that was read.
        path = RECIPE
        repo = change(self, {path: "flour\n"}, {path: "flour\nwater\n"})
        repo.git("checkout", "-q", "-b", "starter")
        repo.commit("starter", {path: "flour\nwater\nstarter\n"})
        repo.git("checkout", "-q", "change")
        repo.git("merge", "-q", "--no-ff", "-m", "Starter\n\nSee merge request bakery/web!1", "starter")

        def fingerprint(line):
            repo.commit(line, {path: "flour\nwater\nstarter\n%s\n" % line})
            html = self.render(self.build(repo, plain()), repo)
            self.assertIn("built from 1 smaller merge request. ", html)
            return re.search(r'id="outside" data-fp="(\w+)"', html).group(1)

        self.assertNotEqual(fingerprint("salt"), fingerprint("sea salt"))

    def test_nothing_read_on_an_earlier_version_is_reused(self):
        # Intent: the page speaks only of a second reading that saw this version, and never without the first.
        repo = till_change(self)
        work = tempfile.mkdtemp(prefix="report-work-")
        self.addCleanup(shutil.rmtree, work)
        script = os.path.join(HERE, "..", "scripts", "facts.py")

        def run():
            subprocess.run([sys.executable, script, "change", "--repo", repo.path, "--config", SHOP, "--out", work], check=True,
                           capture_output=True)

        def write(name, value):
            with open(os.path.join(work, name), "w", encoding="utf-8") as f:
                json.dump(value, f)

        run()
        write("judgement.json", judgement())
        with self.assertRaisesRegex(check.Refused, "first.json"):
            check.checked(work)
        kept = ("first.json", "second.json", "judgement.json", "readings.json", "first.sealed.json", "second.sealed.json")
        for name in kept[3:]:
            write(name, {})
        write("first.json", {"places": []})
        write("second.json", {"findings": []})
        run()
        self.assertTrue(os.path.exists(os.path.join(work, "second.json")))
        repo.commit("more", {SERVICE: NEW.replace("ChargeFor(loaves);", "GiveBack(loaves);")})
        run()
        for name in kept:
            self.assertFalse(os.path.exists(os.path.join(work, name)), name)
        self.assertEqual(len([n for n in os.listdir(work) if ".earlier-" in n]), len(kept))


class ReadingOrder(unittest.TestCase):
    """Intent (ten-change test): the first reader never opens the second reader's list before first.json is written,
    and the page can show it."""

    FINDING = {"findings": [{"id": "1", "title": "Room is never checked", "what": "An order needs no oven.",
                             "path": SERVICE, "side": "new", "start": 5, "end": 5}]}
    FIRST = {"places": [{"title": "Orders skip the oven", "ranges": [{"path": SERVICE, "start": 3, "end": 6}]}]}

    def setUp(self):
        self.repo = till_change(self)
        self.work = tempfile.mkdtemp(prefix="report-order-")
        self.addCleanup(shutil.rmtree, self.work)
        subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "facts.py"), "change", "--repo",
                        self.repo.path, "--config", SHOP, "--out", self.work], check=True, capture_output=True)
        given = judgement()
        given["places"][0]["second"] = ["1"]
        self.write("judgement.json", given)

    def write(self, name, value):
        with open(os.path.join(self.work, name), "w", encoding="utf-8") as f:
            json.dump(value, f)

    def readers(self, *args):
        """readers.py's exit status and what it printed."""
        done = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "readers.py")] + list(args) + [self.work],
                              capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def there(self, name):
        return os.path.exists(os.path.join(self.work, name))

    def banner(self):
        model = check.checked(self.work)
        page.remember(model, self.work)
        return re.search(r'<div class="banner">(.*?)</div>', page.render(model), re.S).group(1)

    def test_the_second_list_stays_sealed_until_the_first_is_handed_in(self):
        self.write("second.json", self.FINDING)
        self.assertEqual(self.readers("seal")[0], 0)
        self.assertFalse(self.there("second.json"))
        with open(os.path.join(self.work, "second.sealed.json"), encoding="utf-8") as f:
            self.assertNotIn("Room is never checked", f.read())
        status, said = self.readers("open")
        self.assertNotEqual(status, 0)
        self.assertIn("there is no first.json yet", said)
        self.assertFalse(self.there("second.json"))
        self.write("first.json", self.FIRST)
        with self.assertRaisesRegex(check.Refused, "the second reader's list is still sealed"):
            check.checked(self.work)
        self.assertEqual(self.readers("open")[0], 0)
        with open(os.path.join(self.work, "second.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), self.FINDING)
        self.assertIn("its list stayed sealed until Claude had handed in its own", self.banner())

    def test_a_list_changed_after_the_hand_in_is_refused_until_it_is_put_back(self):
        self.write("second.json", self.FINDING)
        self.readers("seal")
        self.write("first.json", self.FIRST)
        self.readers("open")
        self.write("first.json", {"places": self.FIRST["places"] + self.FIRST["places"]})
        with self.assertRaisesRegex(check.Refused, "first.json has changed since it was handed in.*readers.py restore"):
            check.checked(self.work)
        self.assertEqual(self.readers("restore")[0], 0)
        check.checked(self.work)
        self.write("second.json", {"findings": []})
        with self.assertRaisesRegex(check.Refused, "second.json has changed since it was opened.*readers.py restore"):
            check.checked(self.work)
        self.readers("restore")
        check.checked(self.work)

    def test_an_unsealed_second_list_is_opened_only_when_asked_and_the_page_says_so(self):
        self.write("first.json", self.FIRST)
        self.write("second.json", self.FINDING)
        with self.assertRaisesRegex(check.Refused, "second.json was not opened by readers.py"):
            check.checked(self.work)
        status, said = self.readers("open")
        self.assertNotEqual(status, 0)
        self.assertIn("may still be writing it", said)
        self.assertEqual(self.readers("open", "--unsealed")[0], 0)
        self.assertIn("<b>it did not seal its list</b>", self.banner())

    def test_a_range_where_nothing_changed_is_refused_while_its_list_can_still_be_fixed(self):
        wrong = {"findings": [dict(self.FINDING["findings"][0], start=1, end=1)]}
        self.write("second.json", wrong)
        status, said = self.readers("seal")
        self.assertNotEqual(status, 0)
        self.assertIn("second.json finding 1, “Room is never checked”, points at %s, line 1, where nothing changed." % SERVICE,
                      said)
        self.assertIn("then run readers.py seal again", said)
        self.assertTrue(self.there("second.json"))
        self.assertFalse(self.there("second.sealed.json"))


BROWSER = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")


@unittest.skipUnless(BROWSER, "no Chromium-family browser to run the page in")
class InBrowser(unittest.TestCase):
    def setUp(self):
        self.repo = till_change(self)
        self.work = tempfile.mkdtemp(prefix="report-page-")
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)

    def open(self, steps, given=None, stored=None):
        """Builds the page from the repository as it stands, runs the steps in a browser and returns what they saw.
        The browser profile is kept between calls, as a person's browser keeps the answers. stored is what the
        browser remembers before the page runs."""
        rules = shop()
        model = check.build(facts.collect(self.repo.path, "change", rules), given or judgement(), self.repo.path, rules)
        page.remember(model, self.work)
        # The page's own policy would refuse the driving script.
        html = re.sub(r"<meta http-equiv[^>]*>", "", page.render(model))
        driver = ("<script>var seen=[],points=[].slice.call(document.querySelectorAll('.pt'));"
                  "function word(){seen.push(document.getElementById('word').textContent)}"
                  "function answer(i,e){points[i].querySelector('[data-effect='+e+']').click()}"
                  "function done(){var o=document.createElement('pre');o.id='seen';o.textContent=seen.join('|');"
                  "document.body.appendChild(o)}"
                  "%s</script></body>" % (steps + ";done()"))
        if stored is not None:
            seed = ("<script>var v=document.getElementById('verdict').dataset;"
                    "localStorage.setItem('pr-report:'+v.repo+':'+v.key,%s)</script>" % json.dumps(json.dumps(stored)))
            html = html.replace("<script", seed + "<script", 1)
        target = os.path.join(self.work, "report.html")
        with open(target, "w", encoding="utf-8") as f:
            f.write(html.replace("</body>", driver))
        profile = os.path.join(self.work, "profile")
        dom = subprocess.run([BROWSER, "--headless=new", "--disable-gpu", "--no-sandbox", "--virtual-time-budget=1000",
                              "--user-data-dir=" + profile, "--dump-dom", "file://" + target],
                             check=True, capture_output=True, text=True, timeout=60).stdout
        return re.search(r'<pre id="seen">(.*?)</pre>', dom).group(1).split("|")


class Answers(InBrowser):
    def test_the_answers_decide_and_are_kept_until_the_code_changes(self):
        # Intent: the person's answers give not known yet, approve or do not approve, and they are remembered
        # on a later version of the change until the code behind them changes.
        seen = self.open("word();points.forEach(function(p,i){answer(i,'green')});word();"
                         "answer(0,'red');word();answer(0,'open');word();answer(0,'green')")
        self.assertEqual(seen, ["Not known yet", "You can approve", "Do not approve yet", "Not known yet"])
        self.assertEqual(self.open("word()"), ["You can approve"])
        self.repo.commit("more", {SERVICE: NEW.replace("ChargeFor(loaves);", "ChargeFor(loaves + 1);")})
        seen = self.open("word();seen.push(points[0].querySelector('.state').textContent)")
        self.assertEqual(seen, ["Not known yet", "This point changed since you answered. Decide again."])

    def test_an_earlier_answer_is_not_lost_when_the_answers_are_worded_differently(self):
        # Intent: a later reading words its answers anew; a "no" given to unchanged lines stays a "no".
        reworded = judgement()
        for option in reworded["places"][0]["options"]:
            option["record"] = "Now: " + option["record"]
        state = "word();seen.push(points[0].querySelector('.state').textContent)"
        self.open("answer(0,'red')")
        seen = self.open(state, reworded)
        self.assertEqual(seen[0], "Do not approve yet")
        self.assertIn("Put it back.", seen[1])
        self.open("answer(0,'red');answer(0,'green')")
        seen = self.open(state, reworded)
        self.assertEqual(seen[0], "Not known yet")
        self.assertIn("As wanted.", seen[1])

    def test_a_no_keeps_counting_when_a_later_report_drops_the_question(self):
        # Intent: only the person withdraws their own "no"; a later reading of the change cannot.
        path = RECIPE
        self.repo = change(self, {path: "rye\n"}, {path: "spelt\n"})
        asked = plain(places=judgement()["places"])
        asked["places"][0].update(ranges=[{"path": path, "start": 1, "end": 1}], proof=[{"path": path, "line": 1}])
        self.open("answer(0,'red')", asked)
        settled = plain(places=[dict(asked["places"][0], kind="settled")])
        all_green = "points.forEach(function(p,i){answer(i,'green')});word()"
        self.assertEqual(self.open(all_green, settled), ["Not known yet"])
        gone = plain()
        os.remove(os.path.join(self.work, "places.json"))
        self.assertEqual(self.open(all_green, gone), ["Not known yet"])
        self.assertEqual(self.open("document.querySelector('[data-drop]').click();" + all_green, gone),
                         ["You can approve"])

    def test_the_ordinary_report_keeps_one_answer_under_a_renamed_point(self):
        # Intent: the report keeps working as before: answering a renamed point again settles it.
        renamed = judgement()
        renamed["places"][0]["title"] = "An order is taken with the oven full"
        self.open("answer(0,'red')")
        all_green = "points.forEach(function(p,i){answer(i,'green')});word()"
        self.assertEqual(self.open(all_green, renamed), ["You can approve"])

class Policy(unittest.TestCase):
    def test_the_page_runs_its_own_script_and_no_other(self):
        # Intent: the report holds the repository's code, so the page lets in no script but its own.
        repo = till_change(self)
        rules = shop()
        model = check.build(facts.collect(repo.path, "change", rules), judgement(), repo.path, rules)
        page.remember(model, repo.path)
        html = page.render(model)
        with open(os.path.join(SCRIPTS, "page.js"), encoding="utf-8") as f:
            digest = base64.b64encode(hashlib.sha256(f.read().encode()).digest()).decode()
        self.assertEqual(re.search(r"script-src ([^;]*);", html).group(1), "'sha256-%s'" % digest)

def two_parts():
    """The till change cut in two parts: the desk, whose lines are all in the point, and the oven notes, to skim."""
    given = judgement()
    given["parts"] = [{"name": "Desk", "what": "Ordering", "column": 0, "match": ["Bakery"]},
                      {"name": "Notes", "what": "Oven notes", "column": 1, "match": ["docs"]}]
    given["skim_reasons"] = {"Desk": "Words only.", "Notes": "A note.", SERVICE: "Seen in the point."}
    return given


# Drives the part table: g clicks a group, and parts() writes down the parts the table shows.
TABLE = ("function g(k){document.querySelector('.pile[data-filter='+k+']').click()}"
         "function parts(){seen.push([].filter.call(document.querySelectorAll('#parts tr.top'),function(r){"
         "return r.offsetParent!==null}).map(function(r){return r.querySelector('th').firstChild.textContent}).join(','))}")


class PartTable(InBrowser):
    # Intent of each: the captain asked to filter the part table on the lines in points, to skim or that can
    # probably be approved unread, and to get easily from the table to those pieces of code.
    def test_a_group_shows_only_the_parts_with_its_lines_until_it_is_clicked_again(self):
        seen = self.open(TABLE + "parts();g('skim');parts();g('close');parts();g('close');parts()", two_parts())
        self.assertEqual(seen, ["Desk,Notes", "Notes", "Desk", "Desk,Notes"])

    def test_a_count_opens_the_parts_lines_to_skim_side_by_side(self):
        seen = self.open("document.querySelector('#part1 td[data-g=skim] button.cnt').click();"
                         "var d=document.getElementById('part1-skimcode');seen.push(d.open&&d.offsetParent!==null);"
                         "seen.push(d.querySelector('.dr.change:not(.other) code.w').textContent)", two_parts())
        self.assertEqual(seen, ["true", "Bake\u2067 at six."])

    def test_a_point_in_the_table_opens_with_its_code(self):
        seen = self.open(TABLE + "document.querySelector('[data-go=\"1\"]').click();g('close');"
                         "var b=document.querySelector('#part0 .for.close button.jump');seen.push(b.offsetParent!==null);b.click();"
                         "seen.push(!points[0].hidden);seen.push([].every.call(points[0].querySelectorAll('details'),"
                         "function(d){return d.open}))", two_parts())
        self.assertEqual(seen, ["true", "true", "true"])

WEB = "Bakery.Web/Checkout.tsx"
WEB_BEFORE = ("export function applyDiscount(total: number) {\n  return total - 1;\n}\n\n"
              "export function label(name: string) {\n  return name;\n}\n")
WEB_AFTER = WEB_BEFORE.replace("total - 1", "total - 2").replace("return name;", "return name.trim();")


def big_file(rows):
    return "class Recipes {\n" + "".join("    int Step%d() { return %d; }\n" % (i, i) for i in range(rows)) + "}\n"


class RoundOne(unittest.TestCase):
    """Intent: what the first ten reports taught, built into the engine (web code, big new files, a name in a pattern)."""

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="report-kept-")
        self.addCleanup(shutil.rmtree, self.work)

    def build(self, repo, given):
        return check.build(measured(repo), given, repo.path, shop())

    def test_changed_web_functions_in_a_sensitive_area_are_listed_and_need_a_reason(self):
        repo = change(self, {WEB: WEB_BEFORE}, {WEB: WEB_AFTER})
        found = measured(repo)
        self.assertEqual([(p["path"], p["name"], p["new"]) for p in found["pieces"]],
                         [(WEB, "applyDiscount", [[2, 2]]), (WEB, "label", [[6, 6]])])
        self.assertIn("- %s:applyDiscount\n    changed lines: new 2-2" % WEB, facts.digest(found, shop()))
        given = plain(skim_reasons={"Desk": "Seen.", WEB: "Seen as one file."})
        self.assertEqual([k for k, _ in lacking(self, lambda: self.build(repo, given))],
                         ['"%s:applyDiscount"' % WEB, '"%s:label"' % WEB])
        given["skim_reasons"].update({WEB + ":applyDiscount": "Takes two off instead of one.",
                                      WEB + ":label": "Trims the name shown."})
        self.build(repo, given)

    def test_a_web_file_in_a_sensitive_area_needs_its_own_reason_to_skim(self):
        repo = change(self, {WEB: WEB_BEFORE}, {WEB: WEB_AFTER})
        given = plain(skim_reasons={"Desk": "Seen.", WEB + ":applyDiscount": "Takes two off instead of one.",
                                              WEB + ":label": "Trims the name shown."})
        self.assertEqual([k for k, _ in lacking(self, lambda: self.build(repo, given))], ['"%s"' % WEB])

    def test_a_new_code_file_of_two_hundred_added_lines_needs_a_place(self):
        path = "Bakery.Core/Recipes.cs"
        repo = change(self, {}, {path: big_file(199)})
        self.assertEqual(measured(repo)["files"][0]["added_n"], 201)
        with self.assertRaisesRegex(check.Refused, "200 or more added lines.*: %s$" % path):
            self.build(repo, plain())
        given = plain(places=judgement()["places"])
        given["places"][0].update(ranges=[{"path": path, "start": 2, "end": 9}], proof=[{"path": path, "line": 2}])
        self.build(repo, given)

    def test_a_new_code_file_just_under_the_limit_needs_none(self):
        repo = change(self, {}, {"Bakery.Core/Recipes.cs": big_file(197)})
        self.assertEqual(measured(repo)["files"][0]["added_n"], 199)
        self.build(repo, plain())

    def test_a_sensitive_area_with_most_of_the_code_is_warned_about_in_the_list_and_on_the_page(self):
        repo = till_change(self)
        found = measured(repo)
        self.assertEqual([(w["area"], w["lines"], w["total"]) for w in found["warnings"]], [("money", 4, 4)])
        self.assertIn("takes in 4 of the change's 4 changed code lines, more than half", facts.digest(found, shop()))
        model = check.build(found, judgement(), repo.path, shop())
        page.remember(model, self.work)
        self.assertIn("A word in its pattern in the setup file may be the product&#x27;s or company&#x27;s name", page.render(model))

    def test_no_warning_when_a_sensitive_area_has_half_or_less(self):
        repo = change(self, {SERVICE: OLD, RECIPE: big_file(2)}, {SERVICE: NEW, RECIPE: big_file(12)})
        found = measured(repo)
        self.assertEqual(found["warnings"], [])
        self.assertIn("## Sensitive areas that take in most of the change's code\n- none", facts.digest(found, shop()))


if __name__ == "__main__":
    unittest.main()
