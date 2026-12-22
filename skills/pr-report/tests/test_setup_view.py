"""Read-only setup view, using the public Ghost example."""
import json
import subprocess
import sys
import tempfile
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
    result = subprocess.run([sys.executable, str(SCRIPT), "--repo", repo.path, *args],
                            text=True, capture_output=True, check=True)
    test.assertEqual(len(result.stdout.splitlines()), 1)
    path = Path(result.stdout.splitlines()[0].split(": ", 1)[1])
    test.addCleanup(lambda: path.parent.rmdir() if path.parent.exists() else None)
    test.addCleanup(lambda: path.unlink(missing_ok=True))
    page = Page(path.read_text(encoding="utf-8"))
    after = subprocess.run(["git", "-C", repo.path, "status", "--porcelain"], text=True, capture_output=True, check=True).stdout
    test.assertEqual(before, after)
    return page


class SetupView(unittest.TestCase):
    def test_removed_plain_flag_is_not_accepted(self):
        # Intent: the setup view is always read-only and has no separate plain option.
        repo = Repo(self)
        repo.commit("Initial files", {"README.md": "Ghost setup example\n"})
        result = subprocess.run([sys.executable, str(SCRIPT), "--repo", repo.path, "--plain"],
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unrecognized arguments: --plain", result.stderr)

    def test_ghost_active_setup_and_pending_copy_are_distinct(self):
        # Intent: the page explains active rules and labels an uncommitted setup separately.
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
        # Intent: an explicit file wins, omitted settings show defaults, and setup text stays data.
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
        # Intent: a private pointer into the checkout names the ref rather than reading a changed file.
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
        # Intent: missing or invalid settings get an actionable state, not a substitute setup.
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
        self.assertIn("The working-copy setup is not active yet", " ".join(uncommitted.text))
        self.assertNotIn("differs from the active setup", " ".join(uncommitted.text))
        self.assertNotIn("start the setup talk", " ".join(uncommitted.text))
        override = Path(repo.path) / "invalid.json"
        override.write_text('{"format": 1}', encoding="utf-8")
        invalid = run_view(self, repo, "--config", str(override))
        self.assertIn("Explicit override: " + str(override), " ".join(invalid.text))
        self.assertIn("lacks name", " ".join(invalid.text))
        self.assertNotIn("repository", invalid.ids)

    def test_invalid_active_setup_names_its_source_and_keeps_pending_copy(self):
        # Intent: a validation error names its active source and never hides a separate working-copy setup.
        repo = Repo(self)
        content = GHOST.read_text(encoding="utf-8")
        invalid = json.loads(content)
        del invalid["name"]
        repo.commit("Add invalid setup", {setupfile.SHARED: json.dumps(invalid)})
        Path(repo.path, setupfile.SHARED).write_text(content, encoding="utf-8")
        page = run_view(self, repo)
        text = " ".join(page.text)
        self.assertIn("Team setup: .config/pr-report/config.json at master", text)
        self.assertIn("lacks name", text)
        self.assertIn("working copy differs from the active setup", text)
        self.assertIn('"name": "ghost"', text)

    def test_unchanged_bom_and_crlf_do_not_look_like_pending_changes(self):
        # Intent: an unchanged setup does not appear modified because of its encoding or line endings.
        for content in ("\ufeff" + GHOST.read_text(encoding="utf-8"),
                        GHOST.read_text(encoding="utf-8").replace("\n", "\r\n")):
            with self.subTest(prefix=repr(content[:10])):
                repo = Repo(self)
                repo.commit("Add setup", {setupfile.SHARED: content})
                page = run_view(self, repo)
                text = " ".join(page.text)
                self.assertIn("Team setup: .config/pr-report/config.json at master", text)
                self.assertIn("ghost", text)
                self.assertNotIn("Working-copy setup:", text)
                self.assertNotIn("Setup cannot be used", text)

    def test_external_working_copy_symlink_is_not_read(self):
        # Intent: the setup view never embeds a working-copy link to a file outside the checkout.
        repo = Repo(self)
        repo.commit("Add setup", {setupfile.SHARED: GHOST.read_text(encoding="utf-8")})
        outside = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False)
        self.addCleanup(Path(outside.name).unlink)
        with outside:
            outside.write("outside data must not appear")
        path = Path(repo.path, setupfile.SHARED)
        path.unlink()
        path.symlink_to(outside.name)
        page = run_view(self, repo)
        text = " ".join(page.text)
        self.assertIn("outside the checkout", text)
        self.assertNotIn("outside data must not appear", text)

    def test_pattern_rows_explain_their_effect_before_the_exact_pattern(self):
        # Intent: the view explains patterns before showing their exact values on request.
        repo = Repo(self)
        repo.commit("Add setup", {setupfile.SHARED: GHOST.read_text(encoding="utf-8")})
        page = run_view(self, repo)
        for ident, explanation in (("row-database", "Matching files count as database changes."),
                                   ("row-settings", "Matching files count as settings changes."),
                                   ("row-fix-words", "Matching commit titles count as corrections.")):
            with self.subTest(row=ident):
                parts = page.regions[ident]
                self.assertLess(parts.index(explanation), parts.index("Show exact values"))


if __name__ == "__main__":
    unittest.main()
