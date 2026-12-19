#!/usr/bin/env python3
"""Tests for guard.py, docs_owed.py and sync_to_skills_repo.py against scratch git repositories.

Run: python3 test_increments.py
Uses a scratch state folder (INCREMENTS_STATE), never the real sheet.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "guard.py")
DOCS = os.path.join(HERE, "docs_owed.py")
SYNC = os.path.join(HERE, "sync_to_skills_repo.py")

SHARED = """# Increments: shared things

## Never from a crewmate
- `myapp deploy`: Deploys run only from master in the main checkout.

## Ports
settings file: .env
- `WEB_PORT` = base
- `WORKER_PORT` = base+1
- `FP_UI_DB_DIR` = /tmp/fp-ui-{base+2}

## Needs a block
- `test:ui|playwright|next dev`

## Other holds
- `deploy-host-lock`: deploy host, 30 min
"""
METHOD = """# Increments: method

## Docs
code: apps/, packages/
ignore: **/*.test.ts, **/fixtures/
docs: docs/current/
Rule: every notable change updates the living docs
"""


def sh(cwd, *args, env=None):
    e = dict(os.environ)
    e.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
              "GIT_COMMITTER_EMAIL": "t@t"})
    e.update(env or {})
    return subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, check=True).stdout


def write(root, path, text):
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write(text)


def make_repo(tmp, name, files):
    """origin (bare) + a clone, so origin/HEAD resolves as in a crewmate's copy."""
    seed = os.path.join(tmp, name + "-seed")
    os.makedirs(seed)
    sh(seed, "git", "init", "-q", "-b", "main")
    for p, t in files.items():
        write(seed, p, t)
    sh(seed, "git", "add", "-A")
    sh(seed, "git", "commit", "-qm", "seed")
    bare = os.path.join(tmp, name + ".git")
    sh(tmp, "git", "clone", "-q", "--bare", seed, bare)
    copy = os.path.join(tmp, name)
    sh(tmp, "git", "clone", "-q", bare, copy)
    sh(copy, "git", "checkout", "-q", "-b", "inf/work")
    return os.path.realpath(copy)


def run(script, event, state, *extra):
    env = dict(os.environ, INCREMENTS_STATE=state)
    return subprocess.run([sys.executable, script] + list(extra), input=json.dumps(event),
                          capture_output=True, text=True, env=env)


def bash(copy, cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": copy, "session_id": "s"}


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, "state")
        self.a = make_repo(self.tmp, "a", {".increments/shared.md": SHARED, ".env": "WEB_PORT=3000\nOTHER=1\n"})
        self.b = make_repo(self.tmp, "b", {".increments/shared.md": SHARED})
        self.none = make_repo(self.tmp, "none", {"README.md": "x"})

    def test_does_nothing_without_files(self):
        r = run(GUARD, bash(self.none, "myapp deploy; pnpm test:ui"), self.state)
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_never_from_a_crewmate(self):
        r = run(GUARD, bash(self.a, "pnpm myapp deploy --prod"), self.state)
        self.assertEqual(r.returncode, 2)
        self.assertIn("Deploys run only from master", r.stderr)

    def test_ordinary_command_goes(self):
        r = run(GUARD, bash(self.a, "ls -la"), self.state)
        self.assertEqual(r.returncode, 0)

    def test_block_handed_out_once_then_goes(self):
        r = run(GUARD, bash(self.a, "pnpm test:ui"), self.state)
        self.assertEqual(r.returncode, 2)
        self.assertIn("Block 4300", r.stderr)
        self.assertIn("release", r.stderr)
        with open(os.path.join(self.a, ".env")) as f:
            env = f.read()
        self.assertIn("WEB_PORT=4300", env)
        self.assertIn("WORKER_PORT=4301", env)
        self.assertIn("FP_UI_DB_DIR=/tmp/fp-ui-4302", env)
        self.assertIn("OTHER=1", env)
        self.assertEqual(env.count("WEB_PORT"), 1)
        again = run(GUARD, bash(self.a, "pnpm test:ui"), self.state)
        self.assertEqual(again.returncode, 0)

    def test_second_copy_gets_next_block_and_release_frees(self):
        run(GUARD, bash(self.a, "playwright test"), self.state)
        r = run(GUARD, bash(self.b, "playwright test"), self.state)
        self.assertIn("Block 4310", r.stderr)
        self.assertEqual(run(GUARD, {}, self.state, "release", self.a).returncode, 0)
        c = make_repo(self.tmp, "c", {".increments/shared.md": SHARED})
        r = run(GUARD, bash(c, "next dev"), self.state)
        self.assertIn("Block 4300", r.stderr)

    def test_block_freed_when_copy_folder_is_gone(self):
        run(GUARD, bash(self.a, "playwright test"), self.state)
        subprocess.run(["rm", "-rf", self.a])
        r = run(GUARD, bash(self.b, "playwright test"), self.state)
        self.assertIn("Block 4300", r.stderr)

    def test_all_blocks_held(self):
        os.makedirs(self.state)
        with open(os.path.join(self.state, "ports.json"), "w") as f:
            json.dump({"holds": [{"base": 4300 + 10 * i, "copy": self.tmp, "until": time.time() + 3600} for i in range(10)],
                       "other": []}, f)
        r = run(GUARD, bash(self.a, "playwright test"), self.state)
        self.assertEqual(r.returncode, 2)
        self.assertIn("all 10 port blocks are held", r.stderr)

    def test_other_hold(self):
        self.assertEqual(run(GUARD, bash(self.a, "x deploy-host-lock"), self.state).returncode, 0)
        r = run(GUARD, bash(self.b, "x deploy-host-lock"), self.state)
        self.assertEqual(r.returncode, 2)
        self.assertIn("deploy host", r.stderr)
        self.assertEqual(run(GUARD, bash(self.a, "x deploy-host-lock"), self.state).returncode, 0)

    def test_reads_default_branch_not_the_copy(self):
        write(self.a, ".increments/shared.md", "# loosened\n")
        r = run(GUARD, bash(self.a, "myapp deploy"), self.state)
        self.assertEqual(r.returncode, 2)

    def test_see_pointer(self):
        shared = SHARED.replace("- `myapp deploy`: Deploys run only from master in the main checkout.",
                                "see CLAUDE.md → Deploys")
        p = make_repo(self.tmp, "p", {".increments/shared.md": shared,
                                      "CLAUDE.md": "# X\n\n## Deploys\n- `myapp ship`: never from here\n\n## Other\n"})
        r = run(GUARD, bash(p, "myapp ship now"), self.state)
        self.assertEqual(r.returncode, 2)
        self.assertIn("never from here", r.stderr)

    def test_words_inside_quotes_and_heredocs_do_not_match(self):
        for cmd in ('git commit -m "docs: about myapp deploy"', "echo 'myapp deploy' | cat",
                    "cat <<EOF\nmyapp deploy\nEOF\nls"):
            self.assertEqual(run(GUARD, bash(self.a, cmd), self.state).returncode, 0, cmd)

    def test_matches_inside_a_chain_and_a_shell_c(self):
        for cmd in ("cd x && pnpm myapp deploy", 'bash -c "myapp deploy"', "ls; myapp deploy"):
            self.assertEqual(run(GUARD, bash(self.a, cmd), self.state).returncode, 2, cmd)

    def test_pattern_matching_everything_is_ignored(self):
        shared = SHARED.replace("`myapp deploy`", "`.*`")
        p = make_repo(self.tmp, "all", {".increments/shared.md": shared})
        self.assertEqual(run(GUARD, bash(p, "ls"), self.state).returncode, 0)

    def test_non_bash_and_bad_input_go(self):
        self.assertEqual(run(GUARD, {"tool_name": "Read", "cwd": self.a}, self.state).returncode, 0)
        r = subprocess.run([sys.executable, GUARD], input="not json", capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)


class DocsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.copy = make_repo(self.tmp, "r", {".increments/method.md": METHOD, "apps/a.ts": "1",
                                              "docs/current/x.md": "d"})
        self.none = make_repo(self.tmp, "n", {"apps/a.ts": "1"})
        self.ev = lambda c: {"tool_name": "mcp__infinitary__open_change", "cwd": c, "tool_input": {}}

    def commit(self, copy, path, msg="change"):
        write(copy, path, "2")
        sh(copy, "git", "add", "-A")
        sh(copy, "git", "commit", "-qm", msg)

    def test_no_method_file_goes(self):
        self.commit(self.none, "apps/b.ts")
        self.assertEqual(run(DOCS, self.ev(self.none), self.tmp).returncode, 0)

    def test_code_without_docs_stops(self):
        self.commit(self.copy, "apps/b.ts")
        r = run(DOCS, self.ev(self.copy), self.tmp)
        self.assertEqual(r.returncode, 2)
        self.assertIn("apps/b.ts", r.stderr)
        self.assertIn("living docs", r.stderr)

    def test_code_with_docs_goes(self):
        self.commit(self.copy, "apps/b.ts")
        self.commit(self.copy, "docs/current/y.md")
        self.assertEqual(run(DOCS, self.ev(self.copy), self.tmp).returncode, 0)

    def test_docs_none_line_passes(self):
        self.commit(self.copy, "apps/b.ts", "fix: x\n\nDocs-none: internal rename")
        self.assertEqual(run(DOCS, self.ev(self.copy), self.tmp).returncode, 0)

    def test_ignored_tests_and_other_paths_go(self):
        self.commit(self.copy, "apps/b.test.ts")
        self.commit(self.copy, "apps/fixtures/f.json")
        self.commit(self.copy, "scripts/s.sh")
        self.assertEqual(run(DOCS, self.ev(self.copy), self.tmp).returncode, 0)

    def test_uncommitted_code_counts(self):
        write(self.copy, "apps/c.ts", "3")
        self.assertEqual(run(DOCS, self.ev(self.copy), self.tmp).returncode, 2)

    def test_other_tools_go(self):
        self.commit(self.copy, "apps/b.ts")
        e = self.ev(self.copy)
        e["tool_name"] = "mcp__infinitary__note_progress"
        self.assertEqual(run(DOCS, e, self.tmp).returncode, 0)

    def test_root_level_test_file_is_ignored(self):
        self.commit(self.copy, "a.test.ts")
        self.commit(self.copy, "apps/z.test.ts")
        self.assertEqual(run(DOCS, self.ev(self.copy), self.tmp).returncode, 0)

    def test_new_untracked_docs_folder_counts(self):
        write(self.copy, "apps/n.ts", "1")
        write(self.copy, "docs/current/new/n.md", "1")
        self.assertEqual(run(DOCS, self.ev(self.copy), self.tmp).returncode, 0)

    def test_plan_commit_is_not_docs(self):
        m = METHOD.replace("docs: docs/current/", "docs: docs/") + "\n## Plans\nwhere: docs/thoughts/<date>-<slug>.md\n"
        c = make_repo(self.tmp, "pl", {".increments/method.md": m, "apps/a.ts": "1", "docs/x.md": "d"})
        self.commit(c, "apps/b.ts")
        self.commit(c, "docs/thoughts/2026-01-01-plan.md")
        self.assertEqual(run(DOCS, self.ev(c), self.tmp).returncode, 2)
        self.commit(c, "docs/y.md")
        self.assertEqual(run(DOCS, self.ev(c), self.tmp).returncode, 0)

    def test_no_diff_goes(self):
        self.assertEqual(run(DOCS, self.ev(self.copy), self.tmp).returncode, 0)


class SyncTests(unittest.TestCase):
    """sync_to_skills_repo.py against scratch skills clones; the workspace itself is only read."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = self._t.name
        self.repo = make_repo(self.tmp, "skills", {"skills/other/SKILL.md": "x"})

    def tearDown(self):
        self._t.cleanup()

    def sync(self, *args):
        return subprocess.run([sys.executable, SYNC, *args], capture_output=True, text=True, timeout=120)

    def test_copy_then_check_matches(self):
        self.assertEqual(self.sync("--repo", self.repo, "--check").returncode, 1)
        self.assertEqual(self.sync("--repo", self.repo).returncode, 0)
        top = os.path.join(self.repo, "skills", "increments")
        for name in ("README.md", "GUIDE.md", "runbook/runbook.json", "tools/sync_to_skills_repo.py"):
            self.assertTrue(os.path.isfile(os.path.join(top, name)), name)
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "README.md")))
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "__pycache__")))
        r = self.sync("--repo", self.repo, "--check")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("matches", r.stdout)

    def test_check_names_differs_and_stale(self):
        self.sync("--repo", self.repo)
        top = os.path.join(self.repo, "skills", "increments")
        write(top, "GUIDE.md", "older words\n")
        write(top, "tools/gone.py", "")
        r = self.sync("--repo", self.repo, "--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("differs: skills/increments/GUIDE.md", r.stdout)
        self.assertIn("stale: skills/increments/tools/gone.py", r.stdout)
        self.assertEqual(self.sync("--repo", self.repo).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "gone.py")))
        self.assertEqual(self.sync("--repo", self.repo, "--check").returncode, 0)

    def test_github_checks_a_fresh_clone(self):
        url = "file://" + self.repo
        self.assertEqual(self.sync("--check", "--github", url).returncode, 1)
        self.sync("--repo", self.repo)
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-qm", "sync")
        r = self.sync("--check", "--github", url)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("matches", r.stdout)

    def test_github_only_checks_and_errors_are_two(self):
        self.assertEqual(self.sync("--github", "file://" + self.repo).returncode, 2)
        self.assertEqual(self.sync("--check", "--github", "file://" + self.tmp + "/none").returncode, 2)
        self.assertEqual(self.sync("--check", "--repo", self.tmp).returncode, 2)


if __name__ == "__main__":
    unittest.main()
