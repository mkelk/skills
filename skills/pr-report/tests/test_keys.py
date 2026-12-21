"""Tests for the key and password warning and for the docs question.

Run: python3 -m unittest discover -s skills/pr-report/tests
Intent: SKIL-29 ideas "warn when changed lines hold a key or password" and "ask whether the change leaves docs out of
date". The key shapes are put together here from parts, so that no real-looking key sits in this file.
"""
import json, os, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "scripts")]
import check, facts, keys, page  # noqa: E402
from test_report import Repo, change, judgement, measured, plain, shop  # noqa: E402

AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
PASSWORD = "hunter" + "2-oven-key"
BEGIN = "-----BEGIN " + "RSA PRIVATE KEY-----"
END = "-----END " + "RSA PRIVATE KEY-----"
BODY = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"
SETTINGS = "Bakery.Settings/Credentials.py"


class Scan(unittest.TestCase):
    def test_each_shape_of_key_and_password_is_found_and_masked(self):
        lines = {1: 'aws = "%s"' % AWS, 2: 'password = "%s"' % PASSWORD,
                 3: 'url = "postgres://baker:%s@db/shop"' % PASSWORD, 4: "ghp_" + "a1" * 20,
                 5: BEGIN, 6: BODY, 7: END, 8: "x = 1"}
        got = [(h["line"], h["kind"], h["masked"]) for h in keys.scan("Pantry.py", lines)]
        self.assertEqual(got, [
            (1, "an AWS access key", "AKIA\u2026 (20 characters)"),
            (2, "a password or secret", "hidden (%d characters)" % len(PASSWORD)),
            (3, "a password in an address", "hidden (%d characters)" % len(PASSWORD)),
            (4, "a GitHub token", "ghp_\u2026 (44 characters)"),
            (5, "a private key", "hidden"), (6, "a private key", "hidden"), (7, "a private key", "hidden")])

    def test_stand_ins_and_references_to_where_a_secret_lives_are_not_keys(self):
        lines = {1: 'password = os.environ["BAKERY_PASSWORD"]', 2: 'password = "changeme"',
                 3: "password: ${BAKERY_PASSWORD}", 4: 'token = "your-token-here"', 5: 'password = "xxxxxxxx"',
                 6: "password = request.form['password']", 7: 'secret = "<secret>"', 8: "def check_password(user):"}
        self.assertEqual(keys.scan("Pantry.py", lines), [])
        # A settings file holds literals unquoted, but never a reference.
        self.assertEqual([h["line"] for h in keys.scan("deploy.yml", {1: "password: %s" % PASSWORD, 2: "password: $PW"})], [1])

    def test_a_committed_env_file_is_found_but_its_template_is_not(self):
        lines = {1: "# oven settings", 2: "OVEN_CODE=%s" % PASSWORD}
        self.assertEqual([h["line"] for h in keys.scan(".env", lines)], [2])
        self.assertEqual(keys.scan(".env.example", lines), [])

    def test_hiding_never_leaves_the_value(self):
        shown = keys.hide("Pantry.py", 'aws = "%s"; password = "%s"' % (AWS, PASSWORD))
        self.assertEqual(shown, 'aws = "\u2039hidden\u203a"; password = "\u2039hidden\u203a"')


class Warned(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="report-kept-")
        self.addCleanup(shutil.rmtree, self.work)
        added = 'OVEN = 230\nAWS = "%s"\nPASSWORD = "%s"\n%s\n%s\n%s\n' % (AWS, PASSWORD, BEGIN, BODY, END)
        self.repo = change(self, {SETTINGS: "OVEN = 230\n"}, {SETTINGS: added})
        self.facts = measured(self.repo)

    def place(self, kind="fault"):
        given = plain(places=[dict(judgement()["places"][0], kind=kind, proof=[{"path": SETTINGS, "line": 2}],
                                   ranges=[{"path": SETTINGS, "start": 2, "end": 6}])],
                      skim_reasons={"Desk": "Seen."})
        if kind == "decide":
            given["places"][0].pop("proof")
        return given

    def test_the_hits_keep_a_mask_and_never_the_value(self):
        self.assertEqual([(h["line"], h["kind"]) for h in self.facts["keys"]],
                         [(2, "an AWS access key"), (3, "a password or secret"),
                          (4, "a private key"), (5, "a private key"), (6, "a private key")])
        saved = json.dumps(self.facts)
        for secret in (AWS, PASSWORD, BODY):
            self.assertNotIn(secret, saved)

    def test_the_file_with_a_key_is_never_approved_unread(self):
        f = next(f for f in self.facts["files"] if f["path"] == SETTINGS)
        self.assertFalse(f["proven"])
        self.assertFalse(self.facts["small"]["ok"])
        self.assertIn("key or a password", self.facts["small"]["reason"])

    def test_the_lines_must_be_in_a_point_that_a_person_decides(self):
        with self.assertRaisesRegex(check.Refused, "must be in a place.*Credentials.py"):
            check.build(self.facts, plain(), self.repo.path, shop())
        with self.assertRaisesRegex(check.Refused, "look like a key or a password"):
            check.build(self.facts, self.place("settled"), self.repo.path, shop())

    def test_the_page_warns_and_shows_no_value(self):
        model = check.build(self.facts, self.place(), self.repo.path, shop())
        page.remember(model, self.work)
        html = page.render(model)
        self.assertIn("look like a key or a password. The page hides the value", html)
        for secret in (AWS, PASSWORD, BODY):
            self.assertNotIn(secret, html)
        self.assertIn("\u2039hidden\u203a", html)
        self.assertEqual(model["counts"]["unread"], 0)

    def test_a_removed_condition_never_carries_a_key_into_the_facts(self):
        repo = change(self, {SETTINGS: 'if password != "%s":\n    deny()\n' % PASSWORD}, {SETTINGS: "deny()\n"})
        saved = json.dumps(measured(repo))
        self.assertNotIn(PASSWORD, saved)


class Docs(unittest.TestCase):
    OLD = "def bake_loaf(oven):\n    return oven.heat()\n\n\ndef sell(oven):\n    return bake_loaf(oven)\n"

    def rules(self):
        item = {"id": "stale-docs", "title": "Docs that may now be out of date",
                "question": "Do the docs still describe something this change removed or renamed?", "stale_docs": True}
        return dict(shop(), checklist=shop()["checklist"] + [item])

    def measure(self, after_docs, after_code=None):
        code = after_code or self.OLD.replace("bake_loaf", "bake_bread")
        repo = change(self, {"Bakery/Oven.py": self.OLD, "docs/oven.md": "Call bake_loaf to heat.\n"},
                      {"Bakery/Oven.py": code, "docs/oven.md": after_docs})
        return facts.collect(repo.path, "change", self.rules())

    def test_docs_that_still_use_a_renamed_name_are_listed_and_asked_about(self):
        got = self.measure("Call bake_loaf to heat.\n")
        self.assertEqual(got["stale_docs"], [{"name": "bake_loaf", "was_in": "Bakery/Oven.py",
                                              "docs": [{"path": "docs/oven.md", "line": 1}]}])
        self.assertEqual(got["checklist_hits"]["stale-docs"],
                         [{"path": "docs/oven.md", "side": "new", "line": 1, "count": 1}])

    def test_nothing_is_asked_when_the_docs_changed_with_the_name(self):
        got = self.measure("Call bake_bread to heat.\n")
        self.assertEqual(got["stale_docs"], [])
        self.assertNotIn("stale-docs", got["checklist_hits"])

    def test_a_name_that_code_still_uses_is_not_gone(self):
        got = self.measure("Call bake_loaf to heat.\n", self.OLD.replace("def bake_loaf", "def bake_bread"))
        self.assertEqual(got["stale_docs"], [])

    def test_the_starter_setup_asks_the_question(self):
        with open(os.path.join(HERE, "..", "scripts", "starter.json")) as f:
            starter = json.load(f)
        item = next(i for i in starter["checklist"] if i["id"] == "stale-docs")
        self.assertTrue(item["stale_docs"])


if __name__ == "__main__":
    unittest.main()
