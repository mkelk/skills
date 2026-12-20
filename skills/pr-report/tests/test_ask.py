"""Asking Claude from the report page: what may start Lavish, and what keeps the page on this computer.

Run: python3 -m unittest discover -s skills/pr-report/tests
"""
import json, os, re, shutil, socket, subprocess, sys, tempfile, unittest, urllib.error, urllib.request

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


class Switch(unittest.TestCase):
    def test_lavish_has_a_page_only_while_the_setup_file_says_yes(self):
        # Intent: off unless the setup file says yes; without a page of its own ask.py starts nothing.
        repo, work = till_change(self), folder(self)
        ordinary = os.path.join(work, "report-change.html")
        for on, expected in ((None, False), (True, True), (False, False)):
            with self.subTest(on):
                command(self, repo, work, on)
                self.assertTrue(os.path.isfile(ordinary))
                self.assertEqual(os.path.isfile(page.asking_copy(work)), expected)
                if not expected:
                    with self.assertRaisesRegex(SystemExit, "Lavish was not started"):
                        ask.main(["open", work])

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
class Publishing(unittest.TestCase):
    def setUp(self):
        cache = subprocess.run(["npm", "config", "get", "cache"], capture_output=True, text=True).stdout.strip()
        self.home = folder(self)
        self.env = ask.settings(dict(os.environ, HOME=self.home, PR_REPORT_ASK_PORT=free_port(),
                                     npm_config_cache=cache, npm_config_offline="true"))
        self.page = os.path.join(folder(self), "report.html")
        with open(self.page, "w", encoding="utf-8") as f:
            f.write("<!doctype html><title>Oven rota</title><body><p>Rye on Mondays.</p></body>")
        self.addCleanup(ask.lavish, ["stop"], self.env)

    def test_the_share_command_cannot_publish(self):
        # Intent: "block publishing; a test shows publishing fails".
        r = ask.lavish(["share", self.page], self.env)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("publish failed", r.stdout)

    def test_the_pages_publish_link_cannot_publish(self):
        # Intent: the person's browser offers "Publish link" too; the server it asks has the same settings.
        r = ask.lavish([self.page, "--no-open"], self.env)
        self.assertEqual(r.returncode, 0, r.stdout)
        site = "http://127.0.0.1:%s" % self.env["LAVISH_AXI_PORT"]
        key = re.search(re.escape(site) + r"/session/([0-9a-f]+)", r.stdout).group(1)
        request = urllib.request.Request("%s/api/%s/share" % (site, key), data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json", "Origin": site})
        with self.assertRaises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(request, timeout=40)
        self.assertEqual(refused.exception.code, 502)
        self.assertIn("publish failed", refused.exception.read().decode())


if __name__ == "__main__":
    unittest.main()
