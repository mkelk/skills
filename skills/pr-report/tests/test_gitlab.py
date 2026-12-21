"""GitLab text in the report, tested against a small stand-in for GitLab's REST answers on this computer.

Intent (the task that added it): the report may read the merge request's description, review comments, approvals,
pipeline result and closed-issue text through a read-only key, and must keep working, and say so, without GitLab.
The answers below follow GitLab's documented merge request, notes, approvals, jobs and issues shapes.

Run: python3 -m unittest discover -s skills/pr-report/tests
"""
import http.server, json, os, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import check, facts, gitlab, hosts, page  # noqa: E402
from test_report import HOSTILE, till_change, judgement, shop  # noqa: E402

KEY = "glpat-test-key-0123456789"
P = "/api/v4/projects/demo%2Fshop"
BASE = {
    P + "/merge_requests/7": {
        "title": "Let the baker close an order", "state": "merged", "author": {"username": "dana", "name": "Dana"},
        "sha": "a" * 40, "description": "Closes #3.\n\nThe desk now checks the oven.",
        "head_pipeline": {"id": 55, "status": "failed", "web_url": "https://git.example.com/demo/shop/-/pipelines/55"}},
    P + "/merge_requests/7/notes": [
        {"system": True, "body": "added 2 commits", "author": {"username": "bot"}, "created_at": "2026-03-01T10:00:00Z"},
        {"system": False, "body": "Should a full oven still take orders?", "author": {"username": "eli"},
         "created_at": "2026-03-02T09:30:00Z", "resolvable": True, "resolved": False}],
    P + "/merge_requests/7/approvals": {"approved_by": [{"user": {"username": "eli"}}], "approvals_left": 1},
    P + "/pipelines/55/jobs": [{"name": "unit-tests", "status": "failed"}],
    P + "/merge_requests/7/closes_issues": [{"iid": 3, "title": "Orders pass a full oven"}],
    P + "/issues/3": {"iid": 3, "title": "Orders pass a full oven", "state": "closed",
                      "description": "A customer ordered ten loaves while the oven was full."},
}


class Fake:
    """Serves BASE; `answers` overrides a path with (status, body); `seen` keeps every request's path and key."""

    def __init__(self, test, answers=None, redirect=None):
        self.answers, self.seen = dict(BASE, **(answers or {})), []
        outer, redirect_to = self, redirect

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                outer.seen.append((path, self.headers.get("PRIVATE-TOKEN")))
                if redirect_to:
                    self.send_response(302)
                    self.send_header("Location", redirect_to)
                    self.end_headers()
                    return
                found = outer.answers.get(path)
                status, body = found if isinstance(found, tuple) else (200, found) if found is not None else (404, {})
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        test.addCleanup(self.server.server_close)
        test.addCleanup(self.server.shutdown)
        self.host = hosts.GitLab("http://127.0.0.1:%d/demo/shop" % self.server.server_address[1])


class Reading(unittest.TestCase):
    def test_every_kind_of_text_is_read_with_the_key_and_system_notes_are_left_out(self):
        fake = Fake(self)
        g = gitlab.read(fake.host, 7, [], env={gitlab.KEY_ENV: KEY})
        self.assertEqual("gitlab", g["source"])
        self.assertEqual("Closes #3.\n\nThe desk now checks the oven.", g["description"])
        self.assertEqual([("eli", "2026-03-02", False, "Should a full oven still take orders?")],
                         [(n["author"], n["date"], n["resolved"], n["body"]) for n in g["notes"]])
        self.assertEqual({"by": ["eli"], "left": 1}, g["approvals"])
        self.assertEqual(("failed", ["unit-tests"]), (g["pipeline"]["status"], g["pipeline"]["failed"]))
        self.assertEqual([(3, "closed", "A customer ordered ten loaves while the oven was full.")],
                         [(i["number"], i["state"], i["description"]) for i in g["issues"]])
        self.assertTrue(fake.seen and all(key == KEY for _, key in fake.seen))
        self.assertNotIn(KEY, json.dumps(g))

    def test_without_a_key_nothing_is_asked_of_gitlab_and_the_reason_is_given(self):
        fake = Fake(self)
        g = gitlab.read(fake.host, 7, [], env={})
        self.assertEqual("none", g["source"])
        self.assertIn(gitlab.KEY_ENV, g["why"])
        self.assertEqual([], fake.seen)

    def test_a_refused_key_gives_no_text_and_never_prints_the_key(self):
        fake = Fake(self, {P + "/merge_requests/7": (401, {"message": "401 Unauthorized"})})
        g = gitlab.read(fake.host, 7, [], env={gitlab.KEY_ENV: KEY})
        self.assertEqual("none", g["source"])
        self.assertIn("401", g["why"])
        self.assertNotIn(KEY, json.dumps(g))

    def test_one_part_refused_keeps_the_rest_and_names_the_gap(self):
        fake = Fake(self, {P + "/merge_requests/7/approvals": (403, {})})
        g = gitlab.read(fake.host, 7, [], env={gitlab.KEY_ENV: KEY})
        self.assertEqual("gitlab", g["source"])
        self.assertEqual("Closes #3.", g["description"].split("\n")[0])
        self.assertEqual([], g["approvals"]["by"])
        self.assertTrue(any("403" in x and "approvals" in x for x in g["gaps"]), g["gaps"])

    def test_the_key_is_not_sent_on_to_where_a_redirect_points(self):
        other = Fake(self)
        fake = Fake(self, redirect="http://127.0.0.1:%d/api/v4/x" % other.server.server_address[1])
        g = gitlab.read(fake.host, 7, [], env={gitlab.KEY_ENV: KEY})
        self.assertEqual("none", g["source"])
        self.assertEqual([], other.seen)

    def test_an_issue_named_only_in_the_commit_text_is_read_too(self):
        fake = Fake(self, {P + "/merge_requests/7/closes_issues": []})
        g = gitlab.read(fake.host, 7, [3], env={gitlab.KEY_ENV: KEY})
        self.assertEqual([3], [i["number"] for i in g["issues"]])

    def test_a_host_other_than_gitlab_has_nothing_to_read(self):
        g = gitlab.read(hosts.GitHub("https://example.com/a/b"), 7, [], env={gitlab.KEY_ENV: KEY})
        self.assertEqual("none", g["source"])

    def test_saved_text_stands_in_and_every_length_is_capped(self):
        g = gitlab.read(hosts.GitLab("https://git.example.com/demo/shop"), 7, [],
                        saved={"description": "x" * 20000, "notes": [{"author": "eli", "body": "ok"}] * 100}, env={})
        self.assertEqual("saved", g["source"])
        self.assertLessEqual(len(g["description"]), gitlab.LIMITS["description"] + 6)
        self.assertEqual(gitlab.LIMITS["notes"], len(g["notes"]))


class OnThePage(unittest.TestCase):
    def setUp(self):
        self.repo = till_change(self)
        self.facts = facts.collect(self.repo.path, "change", shop())

    def render(self, g):
        self.facts["gitlab"] = g
        model = check.build(self.facts, judgement(), self.repo.path, shop())
        page.remember(model, self.repo.path)
        return page.render(model)

    def test_a_report_without_gitlab_says_so_and_no_longer_claims_to_have_seen_nothing_else(self):
        html = self.render({"source": "none", "why": "no GitLab key was given"})
        self.assertIn("made without GitLab text, because no GitLab key was given", html)
        self.assertIn("It did not see</b> the description", html)

    def test_text_from_gitlab_is_shown_as_text_with_its_pipeline_and_approvals(self):
        fake = Fake(self)
        g = gitlab.read(fake.host, 7, [], env={gitlab.KEY_ENV: KEY})
        g["description"] = "Closes #3. " + HOSTILE
        g["sha"] = self.facts["change"]["head"]
        html = self.render(g)
        self.assertNotIn("<b onmouseover", html)
        self.assertIn("Closes #3. &lt;b onmouseover=grab()&gt;", html)
        for want in ("Pipeline: failed (failed: unit-tests)", "Approved by eli, 1 approval still needed",
                     "1 review comment", "Issue #3: Orders pass a full oven (closed)", "not resolved",
                     "from the code history and the GitLab text"):
            self.assertIn(want, html)
        self.assertNotIn("It did not see</b>", html)

    def test_text_about_another_version_is_marked(self):
        g = gitlab.tidy({"title": "t", "sha": "b" * 40}, "saved")
        self.assertIn("is about version <code>bbbbbbbbbb</code>", self.render(g))

    def test_a_reading_made_before_this_existed_still_makes_a_page(self):
        self.facts.pop("gitlab", None)
        model = check.build(self.facts, judgement(), self.repo.path, shop())
        self.assertEqual("none", model["gitlab"]["source"])


class Command(unittest.TestCase):
    def test_no_gitlab_reads_nothing_even_with_a_key_set(self):
        # Intent (captain): a test of the skill's quality must not see reviewers' comments.
        import subprocess, tempfile
        repo = till_change(self)
        fake = Fake(self)
        cfg = dict(json.load(open(os.path.join(HERE, "fixtures", "shop.json"))), web_url=fake.host.web)
        work = tempfile.mkdtemp(prefix="report-nogl-")
        self.addCleanup(__import__("shutil").rmtree, work)
        conf = os.path.join(work, "c.json")
        json.dump(cfg, open(conf, "w"))
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "facts.py"), "--repo", repo.path,
                            "--config", conf, "--out", os.path.join(work, "w"), "--no-gitlab", "change"],
                           capture_output=True, text=True, env=dict(os.environ, **{gitlab.KEY_ENV: KEY}))
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("none, because it was asked not to read any", r.stdout)
        self.assertEqual([], fake.seen)


if __name__ == "__main__":
    unittest.main()
