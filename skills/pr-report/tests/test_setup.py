"""The setup file, the hosts and the rules that keep a whole change from being called fine unread.

Run: python3 -m unittest discover -s skills/pr-report/tests
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

from test_report import HERE, SCRIPTS, SHOP, SERVICE, Repo, change, plain, shop
import check
import facts
import hosts
import page
import scan
import setupfile


def setup(**changes):
    with open(SHOP, encoding="utf-8") as f:
        data = json.load(f)
    data.update(changes)
    return data


def text(**changes):
    return json.dumps(setup(**changes), indent=1) + "\n"


def folder(test):
    path = tempfile.mkdtemp(prefix="report-setup-")
    test.addCleanup(shutil.rmtree, path)
    return path


def head(repo):
    return subprocess.run(["git", "-C", repo.path, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


def run(*args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, "facts.py"), *args], capture_output=True, text=True)


def rules(**changes):
    return setupfile.parse(text(**changes), "given with --config")


def keep_private(repo, content):
    """A person's own setup, where the skill keeps one: in the git common directory, never committed."""
    mine = os.path.join(repo.path, ".git", "pr-report")
    os.makedirs(mine)
    with open(os.path.join(mine, "config.json"), "w", encoding="utf-8") as f:
        f.write(content)


def shown(test, repo, found, used, judged):
    model = check.build(found, judged, repo.path, used)
    page.remember(model, folder(test))
    return page.render(model)


class Finding(unittest.TestCase):
    def test_a_finished_github_pull_request_is_found_by_number(self):
        # Intent: "/pr-report 7" finds a merged pull request, whether it was merged with a merge commit or squashed,
        # and counts that change alone, not what reached the main branch since.
        # Defect: a hosted app can write any title, and a title without the number was never found.
        github = hosts.host(rules(host="github", web_url="https://github.com/demo/shop"))
        menu = "".join("loaf %d\n" % i for i in range(1, 9))
        repo = Repo(self)
        repo.commit("base", {"Bakery/menu.py": menu})

        def side(number, files):
            repo.git("checkout", "-q", "-b", "side-%d" % number)
            repo.commit("work", files)
            repo.git("update-ref", "refs/pull/%d/head" % number, "HEAD")
            repo.git("checkout", "-q", "master")

        side(8, {"Bakery/menu.py": menu.replace("loaf 5\n", "bun\n"), "Bakery/hours.py": "late\n"})
        side(7, {"Bakery/till.py": "merged\n"})
        repo.git("update-ref", "-d", "refs/pull/7/head")
        repo.git("merge", "-q", "--no-ff", "-m", "Merge pull request #7 from demo/side", "side-7")
        expected = {7: (head(repo), [("Bakery/till.py", 1, 0)])}
        # The main branch moves on close to the lines of number 8, and that change is named by no one.
        repo.commit("Rename a loaf", {"Bakery/menu.py": menu.replace("loaf 3\n", "roll\n")})
        repo.git("merge", "-q", "--squash", "side-8")
        repo.git("commit", "-q", "-m", "Open later on Fridays")
        expected[8] = (head(repo), [("Bakery/hours.py", 1, 0), ("Bakery/menu.py", 1, 1)])
        side(9, {"Bakery/oven.py": "hot\n"})
        repo.git("merge", "-q", "--no-ff", "-m", "Warm the oven first", "side-9")
        expected[9] = (head(repo), [("Bakery/oven.py", 1, 0)])
        repo.commit("later work", {"Bakery/later.py": "x\n"})
        for number, (commit, files) in expected.items():
            with self.subTest(number):
                _, before, after, merge, _ = facts.resolve(repo.path, github, "#%d" % number)
                self.assertEqual((after, merge), (commit, commit))
                self.assertEqual([(f["path"], f["added_n"], f["removed_n"])
                                  for f in facts.changed_files(repo.path, before, after)], files)

    def test_an_issues_number_is_not_reported_as_a_pull_request(self):
        # Defect: a title ending with the number of the issue it answers was reported as that pull request.
        github = hosts.host(rules(host="github"))
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"})
        repo.git("checkout", "-q", "master")
        repo.commit("Print the oven timer on the ticket (#57)", {"Bakery/ticket.py": "timer\n"})
        # The same title on a commit GitHub itself wrote, as a hosted app can ask it to.
        repo.git("commit", "-q", "--amend", "--no-edit", GIT_COMMITTER_EMAIL="noreply@github.com")
        with self.assertRaises(SystemExit) as stopped:
            facts.resolve(repo.path, github, "57")
        self.assertIn("git fetch origin +pull/57/head:pr-57", str(stopped.exception))
        self.assertIn("give %s instead" % head(repo)[:10], str(stopped.exception))

    def test_a_pull_request_merged_since_it_was_fetched_is_pointed_out(self):
        # Intent: the report is about the version that was merged, not an older one that this copy still holds.
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"})
        repo.git("update-ref", "refs/heads/pr-8", "HEAD")
        repo.git("checkout", "-q", "master")
        repo.commit("Rename the loaf (#8)", {"Bakery/menu.py": "c\n"})
        private = os.path.join(folder(self), "config.json")
        with open(private, "w", encoding="utf-8") as f:
            f.write(text(host="github"))
        said = run("8", "--repo", repo.path, "--config", private, "--out", os.path.join(folder(self), "work")).stdout
        self.assertIn(head(repo)[:10], said)
        self.assertIn("git fetch origin +pull/8/head:pr-8", said)

    def test_the_printed_fetch_brings_in_a_change_that_was_force_pushed(self):
        # Intent: the person fetches again before each report, also after the author rewrote the branch.
        remote = Repo(self)
        remote.commit("base", {"Bakery/menu.py": "a\n"})
        remote.git("checkout", "-q", "-b", "side")
        remote.commit("first try", {"Bakery/menu.py": "b\n"})
        remote.git("update-ref", "refs/pull/41/head", "HEAD")
        copy = Repo(self)
        copy.git("remote", "add", "origin", remote.path)
        fetch = hosts.host(rules(host="github")).fetch_hint(41).split()[1:]
        copy.git(*fetch)
        remote.git("commit", "-q", "--amend", "-m", "second try")
        remote.git("update-ref", "refs/pull/41/head", "HEAD")
        copy.git(*fetch)
        read = lambda repo, ref: facts.git(repo.path, "rev-parse", ref)
        self.assertEqual(read(copy, "pr-41"), read(remote, "HEAD"))

    def test_an_issue_of_any_number_is_asked_about_and_a_squash_title_names_no_issue(self):
        # Intent: every issue a change answers gets a row, and a pull request is not listed as its own issue.
        github = rules(host="github")
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"}, message="Open earlier #7")
        self.assertEqual(facts.collect(repo.path, "change", github)["change"]["issues"], [7])
        repo.git("checkout", "-q", "master")
        repo.commit("Close later, for #9 (#412)", {"Bakery/hours.py": "late\n"})
        repo.git("commit", "-q", "--amend", "--no-edit", GIT_COMMITTER_EMAIL="noreply@github.com")
        self.assertEqual(facts.collect(repo.path, head(repo), github)["change"]["issues"], [9])
        # Pushed by a person, the same kind of title ends with the issue it answers.
        repo.commit("Print the oven timer on the ticket (#57)", {"Bakery/ticket.py": "timer\n"})
        self.assertEqual(facts.collect(repo.path, head(repo), github)["change"]["issues"], [57])
        # So does a title that a hosted app gave pull request 60, whatever number the person typed.
        repo.git("checkout", "-q", "-b", "side")
        repo.commit("work", {"Bakery/oven.py": "hot\n"})
        repo.git("update-ref", "refs/pull/60/head", "HEAD")
        repo.git("checkout", "-q", "master")
        repo.git("merge", "-q", "--squash", "side")
        repo.git("commit", "-q", "-m", "Warm the oven first (#58)", GIT_COMMITTER_EMAIL="noreply@github.com")
        self.assertEqual(facts.collect(repo.path, "60", github)["change"]["issues"], [58])

    def test_a_number_that_cannot_be_found_says_what_to_give_instead(self):
        # Intent: when history cannot tell where a change began, the person is asked for both commits.
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"})
        with self.assertRaises(SystemExit) as stopped:
            facts.resolve(repo.path, hosts.host(rules(host="github")), "41")
        self.assertIn("git fetch origin +pull/41/head:pr-41", str(stopped.exception))
        self.assertIn("--base <before> --head <after>", str(stopped.exception))


class Setup(unittest.TestCase):
    def test_without_a_setup_file_no_report_is_made(self):
        # Intent: a repository that was never set up gets the setup talk, never a report on guessed rules.
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"})
        out = os.path.join(folder(self), "work")
        result = run("change", "--repo", repo.path, "--out", out)
        self.assertEqual(result.returncode, 3)
        self.assertIn("references/setup.md", result.stdout)
        self.assertFalse(os.path.exists(out))

    def test_a_change_cannot_loosen_the_rules_that_judge_it(self):
        # Intent: a shared setup file is read as it was before the change, and editing it is a point of its own.
        repo = change(self, {setupfile.SHARED: text(), SERVICE: "class CheckoutDesk {\n    int slots;\n}\n"},
                      {setupfile.SHARED: text(sensitive=[]), SERVICE: "class CheckoutDesk {\n    int places;\n}\n"})
        used, found = facts.measure(repo.path, "change")
        till = next(f for f in found["files"] if f["path"] == SERVICE)
        self.assertEqual(till["areas"], ["money"])
        self.assertFalse(found["small"]["ok"] and not found["gates"])
        judged = plain(skim_reasons={"Desk": "Seen.", SERVICE: "Seen.", SERVICE + ":CheckoutDesk": "A field renamed."},
                       radar={k: {"why": "Seen."} for k in check.directions(used)})
        html = shown(self, repo, found, used, judged)
        self.assertIn("This change edits the report&#x27;s own setup file", html)
        self.assertIn("used the rules as they were before the change", html)

    def test_a_private_pointer_into_the_working_copy_is_read_from_before_the_change(self):
        # Intent: a person may point their private setup at a tracked file, and the change still cannot edit its judge.
        repo = change(self, {"team.json": text(name="before")}, {"team.json": text(name="after")})
        keep_private(repo, json.dumps({"use": os.path.join(repo.path, "team.json")}))
        used, found = facts.measure(repo.path, "change")
        self.assertEqual(used["name"], "before")
        self.assertIn("the change edits the report's own setup file", found["gates"])

    def test_a_change_older_than_the_setup_is_told_apart_from_no_setup(self):
        # Intent: a team that has a setup is never sent through the setup talk again, and the newer file is not used
        # without the person asking for it.
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"})
        repo.git("checkout", "-q", "master")
        repo.commit("add the setup", {setupfile.SHARED: text()})
        out = os.path.join(folder(self), "work")
        result = run("change", "--repo", repo.path, "--out", out)
        self.assertEqual(result.returncode, 4)
        self.assertIn("git show <main branch>:" + setupfile.SHARED, result.stdout)
        self.assertFalse(os.path.exists(out))

    def test_the_teams_committed_setup_comes_before_a_private_one(self):
        # Intent, from the person who asked for it: the setup lives in the repository, in .config/pr-report/, so
        # that every member of the team shares it, not one developer alone.
        repo = change(self, {".config/pr-report/config.json": text(name="team")}, {"Bakery/menu.py": "b\n"})
        keep_private(repo, text(name="mine"))
        used, _ = facts.measure(repo.path, "change")
        self.assertEqual((used["name"], used["_origin"]), ("team", "shared, as it was before the change"))

    def test_a_private_setup_is_used_when_the_repository_has_none(self):
        # Intent: a person can still keep a setup outside the repository, for a repository whose team has none.
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"})
        keep_private(repo, text(name="mine"))
        used, found = facts.measure(repo.path, "change")
        self.assertEqual(used["name"], "mine")
        judged = plain(skim_reasons={"Desk": "Seen.", "Bakery/menu.py": "Seen."},
                       radar={k: {"why": "Seen."} for k in check.directions(used)})
        self.assertIn("setup <code>%s</code> (private)" % used["_version"], shown(self, repo, found, used, judged))

    def test_a_change_that_adds_the_teams_setup_is_judged_by_the_private_one(self):
        # Intent: a pull request cannot bring in looser rules by adding the team's setup file where a private one
        # judged before; the new file is a point of its own.
        repo = change(self, {SERVICE: "class CheckoutDesk {\n    int slots;\n}\n"},
                      {setupfile.SHARED: text(name="team", sensitive=[]),
                       SERVICE: "class CheckoutDesk {\n    int places;\n}\n"})
        keep_private(repo, text(name="mine"))
        used, found = facts.measure(repo.path, "change")
        self.assertEqual(used["name"], "mine")
        self.assertEqual(next(f for f in found["files"] if f["path"] == SERVICE)["areas"], ["money"])
        self.assertIn("the change edits the report's own setup file", found["gates"])

    def test_a_setup_saved_but_not_committed_is_not_mistaken_for_none(self):
        # Intent: right after the setup talk saves the team's file, a report says how to use it instead of
        # starting the talk again, and the command it prints makes the report.
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"})
        saved = os.path.join(repo.path, setupfile.SHARED)
        os.makedirs(os.path.dirname(saved))
        with open(saved, "w", encoding="utf-8") as f:
            f.write(text())
        out = os.path.join(folder(self), "work")
        result = run("change", "--repo", repo.path, "--out", out)
        self.assertEqual(result.returncode, 4)
        self.assertIn("Do not start the setup talk", result.stdout)
        self.assertFalse(os.path.exists(out))
        given = result.stdout.rsplit("--config ", 1)[1].strip()
        self.assertEqual(os.path.realpath(given), os.path.realpath(saved))
        self.assertEqual(run("change", "--repo", repo.path, "--out", out, "--config", given).returncode, 0)

    def test_a_setup_that_would_be_misread_stops_with_what_is_wrong(self):
        # Intent: a broken pattern or an unknown field stops with a clear message instead of quietly doing less.
        for name, spoiled, said in (
                ("unknown field", {"sensitiv": []}, "does not know: sensitiv"),
                ("broken pattern", {"database": "("}, "database is a broken pattern"),
                ("unknown group", {"path_groups": [["server", "x"]]}, "path_groups holds pairs"),
                ("confirmed as text", {"confirmed": "yes"}, "confirmed must be a bool"),
                ("the removed page switch", {"lavish": True}, "does not know: lavish"),
                ("notes as one text", {"notes": "Read the till first."}, "notes must be a list"),
                ("an empty note", {"notes": [" "]}, "notes takes at most 12 texts, each with words and at most 500"),
                ("a note too long", {"notes": ["x" * 501]}, "notes takes at most 12 texts"),
                ("too many notes", {"notes": ["Read the till first."] * 13}, "notes takes at most 12 texts")):
            with self.subTest(name), self.assertRaisesRegex(setupfile.Unusable, said):
                setupfile.parse(text(**spoiled), "a file")

    def test_the_teams_notes_reach_both_readers_and_a_change_cannot_write_its_own(self):
        # Intent (ten-change test): a repository's reading notes, kept in its setup file, reach the readers. Both
        # readers start from candidates.md; the notes are read from the setup as it was before the change.
        kept = ["An oven slot is booked before the card is charged,\nso a failed payment must free the slot.",
                "The till tests never talk to a real card reader."]
        repo = change(self, {setupfile.SHARED: text(notes=kept), SERVICE: "class CheckoutDesk {\n    int slots;\n}\n"},
                      {setupfile.SHARED: text(notes=["The till needs no close reading."]),
                       SERVICE: "class CheckoutDesk {\n    int places;\n}\n"})
        used, found = facts.measure(repo.path, "change")
        told = facts.digest(found, used)
        self.assertIn("## What the team notes about reading this repository\n", told)
        self.assertIn("\n- An oven slot is booked before the card is charged, so a failed payment must free the slot.\n"
                      "- The till tests never talk to a real card reader.\n", told)
        self.assertLess(told.index("The till tests"), told.index("## Code files"))
        self.assertNotIn("needs no close reading", told)
        self.assertNotIn("## What the team notes", facts.digest(found, rules()))


class NotUnread(unittest.TestCase):
    def build(self, used, files):
        repo = change(self, {path: "a\n" for path in files}, {path: "b\n" for path in files})
        found = facts.collect(repo.path, "change", used)
        judged = plain(radar={k: {"why": "Seen."} for k in check.directions(used)})
        return shown(self, repo, found, used, judged)

    def test_until_a_person_confirms_the_setup_nothing_whole_is_fine_unread(self):
        # Intent: the rules of a setup nobody has checked on real changes never let a whole change through.
        html = self.build(rules(confirmed=False), ["Bakery/menu.py"])
        self.assertNotIn("The whole change can probably be approved unread", html)
        self.assertIn("does not call this change fine to approve unread, because no person has confirmed", html)

    def test_a_person_who_answers_never_always_gets_something_to_read(self):
        # Intent: "never" in the setup talk holds for every change, one that a rule proves harmless included.
        self.assertIn("The whole change can probably be approved unread", self.build(rules(), ["notes.md"]))
        html = self.build(rules(limits={"small_logic_lines": 0}), ["notes.md"])
        self.assertNotIn("The whole change can probably be approved unread", html)
        self.assertIn("does not call this change fine to approve unread, because this repository", html)

    def test_a_file_no_path_group_places_is_listed_and_not_fine_unread(self):
        # Intent: a kind of file the setup never thought of is shown to the person, not passed as harmless.
        html = self.build(rules(), ["Bakery/menu.py", "odd.blob"])
        self.assertNotIn("The whole change can probably be approved unread", html)
        self.assertIn("Files the setup does not place (1)", html)

    def test_a_language_without_an_add_on_says_that_functions_are_not_named(self):
        # Intent: the skill works in any language and does not pretend to have named the functions of one it cannot.
        repo = change(self, {"Bakery/sign.py": "def say():\n    return 1\n"}, {"Bakery/sign.py": "def say():\n    return 2\n"})
        found = facts.collect(repo.path, "change", rules())
        self.assertEqual(found["not_named"], ["Bakery/sign.py"])
        self.assertIn("## Files whose functions are not named", facts.digest(found, rules()))


class Unproven(unittest.TestCase):
    """Changes that must never pass as harmless, measured with the starter setup as a new repository would get it."""

    def measure(self, before, after):
        with open(os.path.join(SCRIPTS, "starter.json"), encoding="utf-8") as f:
            data = dict(json.load(f), confirmed=True)
        repo = change(self, before, after)
        return facts.collect(repo.path, "change", setupfile.parse(json.dumps(data), "given with --config"))

    def test_a_line_moved_out_of_a_python_condition_is_not_only_spacing(self):
        # Intent: where indentation decides what runs, a change of indentation alone is read.
        before = "def bake(loaf):\n    if loaf.risen:\n        warm()\n        bake_it(loaf)\n"
        found = self.measure({"bakery.py": before}, {"bakery.py": before.replace("        bake_it", "    bake_it")})
        (result,) = found["files"]
        self.assertEqual((result["spacing_new"], result["spacing_old"]), ([], []))

    def test_packages_build_lists_and_agent_instructions_are_not_documentation(self):
        # Intent: a file that something runs or obeys is never proven harmless as documentation.
        paths = ["requirements.txt", "CMakeLists.txt", "skills/bake/SKILL.md", "site/menu.mdx"]
        found = self.measure({p: "a\n" for p in paths}, {p: "b\n" for p in paths})
        self.assertEqual({f["path"]: (f["bucket"], f["proven"]) for f in found["files"]},
                         {"requirements.txt": ("build", False), "CMakeLists.txt": ("build", False),
                          "skills/bake/SKILL.md": ("instructions", False), "site/menu.mdx": ("frontend", False)})

    def test_a_test_removed_in_a_language_without_an_add_on_blocks_a_whole_yes(self):
        # Intent: a change that takes proof away is read, whatever language the tests are written in.
        kept = "def test_rise(self):\n    self.assertEqual(rise(1), 2)\n"
        gone = "def test_salt(self):\n    self.assertEqual(salt(1), 20)\n"
        path = "tests/test_dough.py"
        for name, after in (("one test", kept), ("the whole file", None)):
            with self.subTest(name):
                found = self.measure({path: kept + gone, "notes.md": "n\n"}, {path: after, "notes.md": "m\n"})
                self.assertEqual([t["path"] for t in found["removed_tests"]], [path])
                self.assertEqual(found["small"]["reason"], "it removes or renames tests, or takes lines out of a test file")
                self.assertEqual([h["path"] for h in found["checklist_hits"]["tests-off"]], [path])

    def test_a_migration_an_add_on_read_is_not_said_to_be_unread(self):
        # Intent: what the page says about the reading of a migration is true.
        repo = change(self, {"readme.md": "x\n"}, {"Bakery/Migrations/1_Loaf.sql": ""})
        used = rules(add_ons=["dotnet"], path_groups=[["migration", "Migrations/"]])
        found = facts.collect(repo.path, "change", used)
        judged = plain(skim_reasons={"Desk": "Seen."}, radar={k: {"why": "Seen."} for k in check.directions(used)})
        html = shown(self, repo, found, used, judged)
        self.assertIn("not shown to only add (no known operation was found)", html)
        self.assertEqual(found["radar"]["undo"]["why"],
                         "no known operation was found in the database change, so it may do more than add")
        self.assertNotIn("no language add-on reads it", html)

    def test_a_migration_no_add_on_reads_is_not_said_to_do_more_than_add(self):
        # Intent: what the page lists as measured was measured.
        found = self.measure({"readme.md": "x\n"}, {"db/migrations/1.sql": "create table loaf (id int);\n"})
        self.assertEqual(found["radar"]["undo"], {"level": "high", "why": "the database change could not be read, so it may "
                                                                        "do more than add"})


class Proof(unittest.TestCase):
    def test_server_tests_of_a_script_repository_are_not_called_web_page_tests(self):
        # Intent: the page says truly what tests came with a change, also where server and pages share one language.
        files = [["tests", "\\.test\\.ts$"], ["frontend", "^web/"], ["backend", "\\.ts$"]]
        repo = change(self, {"server/pay.ts": "a\n", "server/pay.test.ts": "a\n"},
                      {"server/pay.ts": "b\n", "server/pay.test.ts": "b\nc\n"})
        measured = facts.collect(repo.path, "change", rules(add_ons=["typescript"], path_groups=files))
        self.assertEqual(measured["radar"]["proof"]["why"], "3 lines of tests against 2 of server and 0 of web page code")
        self.assertEqual(measured["radar"]["proof"]["level"], "low")


class Map(unittest.TestCase):
    def test_a_box_and_an_arrow_keep_their_ids_in_the_next_report(self):
        # Intent: every map box and arrow has a lasting id, so a later report and a question can name the same one.
        def model(names, order):
            parts = [{"name": names[i], "files": [["web.ts"], ["till.ts"]][i]} for i in order]
            where = {i: n for n, i in enumerate(order)}
            return {"parts": parts, "arrows": [{"from": where[0], "to": where[1], "at": "web.ts:3"}]}

        first = model(["Pages", "Till"], [0, 1])
        boxes, arrows = page.name_map(first, [], {})
        later = model(["Web pages", "Checkout"], [1, 0])
        page.name_map(later, boxes, arrows)
        ids = lambda m: {p["files"][0]: p["id"] for p in m["parts"]}
        self.assertEqual(ids(later), ids(first))
        self.assertEqual(later["arrows"][0]["id"], first["arrows"][0]["id"])


class FirstLook(unittest.TestCase):
    def test_a_sign_in_in_the_host_address_is_not_shown(self):
        # Intent: the setup talk shows where the repository lives without showing a credential kept in its address.
        repo = change(self, {"Bakery/menu.py": "a\n"}, {"Bakery/menu.py": "b\n"})
        repo.git("remote", "add", "origin", "https://someone:s3cret@example.com/demo/shop.git")
        found = scan.look(repo.path)
        self.assertIn("https://example.com/demo/shop.git", found)
        self.assertNotIn("s3cret", found)


if __name__ == "__main__":
    unittest.main()
