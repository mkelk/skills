"""Read-only setup view, using the public Ghost example from the approved setup-view plan."""
import json
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

from test_report import Repo, SCRIPTS
import setupfile

GHOST = Path(SCRIPTS).parent / "example" / "ghost.config.json"
SCRIPT = Path(SCRIPTS) / "setup_view.py"


class Page(HTMLParser):
    def __init__(self, content):
        super().__init__()
        self.ids = set()
        self.tags = []
        self.text = []
        self.stack = []
        self.regions = {}
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        ident = dict(attrs).get("id")
        if ident:
            self.ids.add(ident)
            self.regions[ident] = []
        if tag not in ("meta", "link", "br", "hr", "img", "input"):
            self.stack.append(ident)

    def handle_endtag(self, tag):
        if self.stack:
            self.stack.pop()

    def handle_data(self, data):
        self.text.append(data)
        for ident in self.stack:
            if ident:
                self.regions[ident].append(data)


def run_view(test, repo, *args):
    before = subprocess.run(["git", "-C", repo.path, "status", "--porcelain"], text=True, capture_output=True, check=True).stdout
    result = subprocess.run([sys.executable, str(SCRIPT), "--repo", repo.path, "--plain", *args],
                            text=True, capture_output=True, check=True)
    path = Path(result.stdout.splitlines()[0].split(": ", 1)[1])
    test.addCleanup(lambda: path.parent.rmdir() if path.parent.exists() else None)
    test.addCleanup(lambda: path.unlink(missing_ok=True))
    page = Page(path.read_text(encoding="utf-8"))
    after = subprocess.run(["git", "-C", repo.path, "status", "--porcelain"], text=True, capture_output=True, check=True).stdout
    test.assertEqual(before, after)
    return page


class SetupView(unittest.TestCase):
    def test_ghost_active_setup_and_pending_copy_are_distinct(self):
        # Approved plan: the page explains active rules and labels an uncommitted setup separately.
        repo = Repo(self)
        content = GHOST.read_text(encoding="utf-8")
        repo.commit("Add setup", {setupfile.SHARED: content})
        data = json.loads(content)
        data["limits"]["small_logic_lines"] = 0
        Path(repo.path, setupfile.SHARED).write_text(json.dumps(data), encoding="utf-8")
        page = run_view(self, repo)
        text = " ".join(page.text)
        self.assertTrue({"repository", "files", "sensitive", "questions", "limits", "sharing", "limits-small_logic_lines"} <= page.ids)
        self.assertIn("Team setup: .config/pr-report/config.json at master", text)
        self.assertIn("working copy differs from the active setup", text)
        self.assertIn("Lines in a small change: 30", " ".join(page.regions["limits-small_logic_lines"]))
        self.assertIn('"small_logic_lines": 0', text)
        self.assertIn("payments and paid subscriptions", text)
        self.assertIn("not shown as the active rules", text)

    def test_override_defaults_and_untrusted_text(self):
        # Approved plan: an explicit file wins, omitted settings show defaults, and setup text stays data.
        repo = Repo(self)
        repo.commit("Initial files", {"README.md": "Ghost setup example\n"})
        data = json.loads(GHOST.read_text(encoding="utf-8"))
        data.pop("limits")
        data["notes"] = ["<script>not a command</script>"]
        override = Path(repo.path) / "override.json"
        override.write_text(json.dumps(data), encoding="utf-8")
        page = run_view(self, repo, "--config", str(override))
        text = " ".join(page.text)
        self.assertIn("Explicit override:", text)
        self.assertIn("Skill default", text)
        self.assertIn("<script>not a command</script>", text)
        self.assertNotIn("script", page.tags)
        self.assertIn("Lines in a small change: 30", " ".join(page.regions["limits-small_logic_lines"]))
        self.assertIn("Skill default", " ".join(page.regions["limits-small_logic_lines"]))

    def test_private_pointer_uses_the_committed_target(self):
        # Approved plan: a private pointer into the checkout names the ref rather than reading a changed file.
        repo = Repo(self)
        content = GHOST.read_text(encoding="utf-8")
        repo.commit("Add shared rules", {"rules/ghost.json": content})
        pointer = Path(repo.path) / ".git" / "pr-report" / "config.json"
        pointer.parent.mkdir()
        pointer.write_text(json.dumps({"use": "../../rules/ghost.json"}), encoding="utf-8")
        data = json.loads(content)
        data["limits"]["small_logic_lines"] = 0
        Path(repo.path, "rules/ghost.json").write_text(json.dumps(data), encoding="utf-8")
        page = run_view(self, repo)
        text = " ".join(page.text)
        self.assertIn("Private fallback:", text)
        self.assertIn("points to rules/ghost.json at master", text)
        self.assertIn("Lines in a small change: 30", " ".join(page.regions["limits-small_logic_lines"]))
        self.assertIn("working copy differs from the active setup", text)
        self.assertIn('"small_logic_lines": 0', text)

    def test_missing_and_invalid_setup_are_not_replaced(self):
        # Approved plan: missing or invalid settings get an actionable state, not a substitute setup.
        repo = Repo(self)
        repo.commit("Initial files", {"README.md": "Ghost setup example\n"})
        missing = run_view(self, repo)
        self.assertIn("No active setup", " ".join(missing.text))
        self.assertIn("/pr-report setup", " ".join(missing.text))
        team = Path(repo.path) / setupfile.SHARED
        team.parent.mkdir(parents=True)
        team.write_text(GHOST.read_text(encoding="utf-8"), encoding="utf-8")
        uncommitted = run_view(self, repo)
        self.assertIn("Use --config to inspect it", " ".join(uncommitted.text))
        self.assertNotIn("start the setup talk", " ".join(uncommitted.text))
        override = Path(repo.path) / "invalid.json"
        override.write_text('{"format": 1}', encoding="utf-8")
        invalid = run_view(self, repo, "--config", str(override))
        self.assertIn("lacks name", " ".join(invalid.text))
        self.assertNotIn("repository", invalid.ids)


if __name__ == "__main__":
    unittest.main()
