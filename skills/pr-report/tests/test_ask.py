"""Asking Claude from the report page: what may start Lavish, and what keeps the page on this computer.

Run: python3 -m unittest discover -s skills/pr-report/tests
"""
import contextlib, io, json, os, re, shutil, socket, subprocess, sys, tempfile, unittest, urllib.error, urllib.request
from unittest import mock

from test_report import HERE, SCRIPTS, SHOP, judgement, till_change
from test_setup import folder, run
import ask
import page


def command(test, repo, work, on):
    """Runs facts.py and page.py as the skill does, with the made-up shop's setup."""
    with open(SHOP, encoding="utf-8") as f:
        data = json.load(f)
    if on is not None:
        data["lavish"] = on
    config = os.path.join(folder(test), "setup.json")
    with open(config, "w", encoding="utf-8") as f:
        json.dump(data, f)
    r = run("--repo", repo.path, "change", "--config", config, "--out", work)
    test.assertEqual(r.returncode, 0, r.stderr)
    for name, value in (("first.json", {"places": []}), ("judgement.json", judgement())):
        with open(os.path.join(work, name), "w", encoding="utf-8") as f:
            json.dump(value, f)
    subprocess.run([sys.executable, os.path.join(SCRIPTS, "page.py"), work], check=True, capture_output=True)
    return config


class Switch(unittest.TestCase):
    def test_lavish_has_a_page_only_while_the_setup_file_says_yes(self):
        # Intent: off unless the setup file says yes; without a page of its own ask.py starts nothing.
        repo, work = till_change(self), folder(self)
        ordinary = os.path.join(work, "report-change.html")
        for on, expected in ((None, False), (True, True), (False, False)):
            with self.subTest(on):
                command(self, repo, work, on)
                self.assertTrue(os.path.isfile(ordinary))
                # The fields that carry answers over an update belong to the asking page alone.
                with open(ordinary, encoding="utf-8") as f:
                    self.assertNotIn('id="kept"', f.read())
                self.assertEqual(os.path.isfile(page.asking_copy(work)), expected)
                if not expected:
                    with mock.patch.object(ask, "server", side_effect=AssertionError("reached Lavish")), \
                            self.assertRaisesRegex(SystemExit, "Lavish was not started"):
                        ask.main(["open", work])

    def test_a_page_written_before_the_setup_said_no_is_not_opened(self):
        # Intent: off unless the setup file says yes, as it reads now and not as it read when the page was written.
        repo, work = till_change(self), folder(self)
        config = command(self, repo, work, True)
        with open(config, encoding="utf-8") as f:
            data = dict(json.load(f), lavish=False)
        with open(config, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertTrue(os.path.isfile(page.asking_copy(work)))
        for words in (["open", work, "--no-open"], ["wait", work], ["say", work, "Yes."]):
            with self.subTest(words[0]), mock.patch.object(ask, "server") as started, \
                    mock.patch.object(ask, "lavish") as ran:
                ran.return_value = subprocess.CompletedProcess([], 0, "", "")
                with self.assertRaisesRegex(SystemExit, "no page to ask from"):
                    ask.main(words)
                started.assert_not_called()
                ran.assert_not_called()

    def test_a_missing_setting_starts_nothing(self):
        # Intent: "Lavish never opens if a setting is missing".
        env = ask.settings({"PATH": folder(self), "HOME": folder(self)})
        for name in ("LAVISH_AXI_HOST", "LAVISH_AXI_TELEMETRY", "LAVISH_AXI_HTML_APP_API_URL"):
            for value in (None, "0.0.0.0"):
                with self.subTest((name, value)):
                    broken = dict(env, **({name: value} if value else {}))
                    if value is None:
                        del broken[name]
                    with self.assertRaisesRegex(SystemExit, name):
                        ask.lavish(["--version"], broken)

    def test_the_persons_own_lavish_settings_do_not_reach_it(self):
        # Intent: serve only this computer, switch usage counts off, block publishing, whatever the shell has set.
        env = ask.settings({"LAVISH_AXI_HOST": "0.0.0.0", "LAVISH_AXI_TELEMETRY": "1",
                            "LAVISH_AXI_HTML_APP_API_URL": "https://publish.example.com",
                            "LAVISH_AXI_HTML_APP_TOKEN": "t", "LAVISH_AXI_ALLOWED_HOSTS": "*", "HOME": "/h"})
        self.assertEqual({k: v for k, v in env.items() if k.startswith("LAVISH_")}, {
            "LAVISH_AXI_HOST": "127.0.0.1", "LAVISH_AXI_TELEMETRY": "0",
            "LAVISH_AXI_HTML_APP_API_URL": "http://127.0.0.1:9", "LAVISH_AXI_PORT": "4397",
            "LAVISH_AXI_STATE_DIR": os.path.join("/h", "pr-reports", ".lavish")})


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return str(s.getsockname()[1])


def fetched():
    """Whether the pinned Lavish can start without the network."""
    npx = shutil.which("npx")
    return bool(npx) and subprocess.run([npx, "--offline", "--yes", "lavish-axi@" + ask.VERSION, "--version"],
                                        cwd=tempfile.gettempdir(), capture_output=True).returncode == 0


@unittest.skipUnless(fetched(), "the pinned Lavish is not in npm's cache; open a report once to fetch it")
class Running(unittest.TestCase):
    def setUp(self):
        cache = subprocess.run(["npm", "config", "get", "cache"], capture_output=True, text=True).stdout.strip()
        self.home = folder(self)
        self.env = ask.settings(dict(os.environ, HOME=self.home, PR_REPORT_ASK_PORT=free_port(),
                                     npm_config_cache=cache, npm_config_offline="true"))
        self.work = folder(self)
        self.page = page.asking_copy(self.work)
        os.makedirs(os.path.dirname(self.page))
        with open(self.page, "w", encoding="utf-8") as f:
            f.write("<!doctype html><title>Oven rota</title><body><p>Rye on Mondays.</p></body>")
        self.addCleanup(lambda: ask.lavish(["stop"], ask.noted(self.env)))

    def opened(self):
        """The page opened as ask.py opens it; returns where its server is and the session's key."""
        self.mine = ask.server(self.env)
        r = ask.lavish([self.page, "--no-open"], self.mine)
        self.assertEqual(r.returncode, 0, r.stdout)
        site = ask.site(self.env)
        return site, re.search(re.escape(site) + r"/session/([0-9a-f]+)", r.stdout).group(1)

    def send(self, url, data):
        site = ask.site(self.env)
        return urllib.request.urlopen(urllib.request.Request(
            url, data=json.dumps(data).encode(), method="POST",
            headers={"Content-Type": "application/json", "Origin": site}), timeout=40)

    def test_the_share_command_cannot_publish(self):
        # Intent: "block publishing; a test shows publishing fails".
        r = ask.lavish(["share", self.page], self.env)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("publish failed", r.stdout)

    def test_the_pages_publish_link_cannot_publish(self):
        # Intent: the person's browser offers "Publish link" too; the server it asks has the same settings.
        site, key = self.opened()
        with self.assertRaises(urllib.error.HTTPError) as refused:
            self.send("%s/api/%s/share" % (site, key), {})
        self.assertEqual(refused.exception.code, 502)
        self.assertIn("publish failed", refused.exception.read().decode())

    def test_a_server_this_launcher_did_not_start_is_replaced(self):
        # Intent: the pinned version, this computer only, no usage counts and no publishing hold for the server
        # that gets the report, not only for the command that reaches it.
        other = dict(self.env, LAVISH_AXI_HTML_APP_API_URL="http://127.0.0.1:8")
        before = self.stray(other)["process_id"]
        ask.server(self.env)
        after = ask.health(self.env)["process_id"]
        self.assertNotEqual(after, before)
        ask.server(self.env)
        self.assertEqual(ask.health(self.env)["process_id"], after)

    def stray(self, env, *more):
        """A Lavish server started by hand on the launcher's port."""
        line = ask.command(["server", "--port", env["LAVISH_AXI_PORT"], *more], self.env)
        started = subprocess.Popen(line, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(started.wait, 30)
        self.addCleanup(ask.lavish, ["stop"], dict(self.env, LAVISH_AXI_STATE_DIR=env["LAVISH_AXI_STATE_DIR"]))
        return ask.wait_for(env, True, 30)

    def test_a_server_started_again_under_the_same_folder_name_is_replaced(self):
        # Intent: the report goes only to the process this launcher verified.
        mine = ask.server(self.env)
        ask.lavish(["stop"], mine)
        other = self.stray(dict(mine, LAVISH_AXI_HTML_APP_API_URL="http://127.0.0.1:8"))["process_id"]
        ask.server(self.env)
        self.assertNotEqual(ask.health(self.env)["process_id"], other)

    def test_a_server_asked_to_serve_another_address_is_replaced(self):
        # Intent: serve only to this computer, also an address the server has not got yet.
        mine = ask.server(self.env)
        ask.lavish(["stop"], mine)
        self.stray(mine, "--also-listen", "elsewhere.invalid")
        ask.server(self.env)
        self.assertEqual(ask.health(self.env)["requested_hosts"], ["127.0.0.1"])

    def test_a_server_that_takes_the_port_first_is_not_taken_for_the_one_started(self):
        # Intent: the report goes only to a server with this launcher's settings.
        stray = dict(self.env, LAVISH_AXI_HTML_APP_API_URL="http://127.0.0.1:8")
        start = subprocess.Popen
        def stand_in(line, **kwargs):
            popen.stop()
            self.stray(stray)
            return start(["true"])
        popen = mock.patch.object(ask.subprocess, "Popen", stand_in)
        popen.start()
        self.addCleanup(mock.patch.stopall)
        with self.assertRaisesRegex(SystemExit, "not the one this skill started"):
            ask.server(self.env)

    def test_ending_starts_nothing(self):
        # Intent: off unless the setup file says yes; tidying up after it never starts Lavish.
        self.assertIn("no session to end", ask.end(self.page, self.env))
        self.assertIsNone(ask.health(self.env))

    def test_a_question_reaches_claude_without_the_pages_snapshot(self):
        # Intent: the person's question and what they marked reach Claude, not the rest of the page, which holds
        # their record; and Claude can tell whether it can still answer on the page.
        site, key = self.opened()
        for end in (False, True):
            with self.subTest(end=end):
                self.send("%s/api/%s/prompts" % (site, key), {
                    "prompts": [{"uid": "1", "prompt": "Is rye baked on Mondays?", "selector": "p", "tag": "p",
                                 "text": "Rye on Mondays."}],
                    "domSnapshot": 'uid=1 RootWebArea\n  uid=2 StaticText "You left the flour order open"',
                    "endSession": end})
                told = ask.passed_on(ask.lavish(["poll", self.page], self.mine).stdout)
                self.assertIn("Is rye baked on Mondays?", told)
                self.assertIn("Rye on Mondays.", told)
                self.assertNotIn("flour order", told)
                self.assertEqual("session_ended: true" in told, end, told)

    def test_the_session_can_be_ended_after_its_page_was_removed(self):
        # Intent: switching asking off removes the page; the session opened before can still be ended.
        site, key = self.opened()
        os.remove(self.page)
        self.assertEqual(ask.end(self.page, self.env), "session: ended")
        self.assertFalse(os.path.exists(self.page))
        # Lavish cannot say the person did not close it meanwhile, so only an asked-for reopen opens it again.
        with open(self.page, "w", encoding="utf-8") as f:
            f.write("<!doctype html><title>Oven rota</title><body><p>Rye on Fridays.</p></body>")
        for words, status in (([], "user-ended"), (["--reopen"], "opened")):
            said = io.StringIO()
            with mock.patch.dict(os.environ, self.env), mock.patch.object(ask, "switched_on", return_value=True), \
                    contextlib.redirect_stdout(said):
                self.assertEqual(ask.main(["open", self.work, "--no-open", *words]), 0)
            self.assertIn("status: " + status, said.getvalue())


if __name__ == "__main__":
    unittest.main()
