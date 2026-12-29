#!/usr/bin/env python3
"""Tests for guard.py, docs_owed.py and sync_to_skills_repo.py against scratch git repositories.

Run: python3 test_increments.py
Uses a scratch state folder (INCREMENTS_STATE), never the real sheet.
"""
import html
import json
import os
import re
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
# The setup view's server: beside these tools in the personal workspace, under panel/ in the shared copy.
WORKSPACE = os.path.realpath(os.path.join(HERE, "..", ".."))
IN_WORKSPACE = os.path.isdir(os.path.join(WORKSPACE, "increments-setup"))
PANEL_DIR = os.path.join(WORKSPACE, "increments-setup") if IN_WORKSPACE else os.path.join(os.path.dirname(HERE), "panel")
SERVER = os.path.join(PANEL_DIR, "server.ts")
# README.md, GUIDE.md and the explainer sit beside these tools in the workspace and at the top of the shared copy.
TOP_DIR = HERE if IN_WORKSPACE else os.path.dirname(HERE)
README = os.path.join(TOP_DIR, "README.md")
GUIDE = os.path.join(TOP_DIR, "GUIDE.md")
EXPLAINER = os.path.join(TOP_DIR, "explainer.html")

SHARED = """# Increments: shared things

## Never from a crewmate
- `myapp deploy`: Deploys run only from master in the main checkout.

## Ports
settings file: .env
- `WEB_PORT` = base
- `WORKER_PORT` = base+1
- `APP_UI_DB_DIR` = /tmp/app-ui-{base+2}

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


def sync_module():
    sys.path.insert(0, HERE)
    try:
        import sync_to_skills_repo as mod
    finally:
        sys.path.remove(HERE)
    return mod


def workspace_from_copy(top, dest):
    """Lay the shared copy at top (skills/increments/) out again as a personal workspace at dest,
    the reverse of sync_to_skills_repo.py, so the sync tests can run inside the skills repository."""
    skip = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc")
    tools = os.path.join(dest, "tools", "increments")
    shutil.copytree(os.path.join(top, "runbook"), os.path.join(dest, "runbooks", "increments"), ignore=skip)
    shutil.copytree(os.path.join(top, "tools"), tools, ignore=skip)
    for name in sync_module().TOP:
        if os.path.isfile(os.path.join(top, name)):
            shutil.copy2(os.path.join(top, name), os.path.join(tools, name))
    shutil.copytree(os.path.join(top, "panel"), os.path.join(dest, "increments-setup"), ignore=skip)
    return dest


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
        self.assertIn("port block 4400", r.stderr)
        self.assertIn("release", r.stderr)
        with open(os.path.join(self.a, ".env")) as f:
            env = f.read()
        self.assertIn("WEB_PORT=4400", env)
        self.assertIn("WORKER_PORT=4401", env)
        self.assertIn("APP_UI_DB_DIR=/tmp/app-ui-4402", env)
        self.assertIn("OTHER=1", env)
        self.assertEqual(env.count("WEB_PORT"), 1)
        again = run(GUARD, bash(self.a, "pnpm test:ui"), self.state)
        self.assertEqual((again.returncode, again.stderr), (0, ""))

    def test_block_stop_reads_as_an_allowance(self):
        """Infinitary follows a hook stop with "report that it is blocked"; the guard's own first words
        must say the same command goes next time, so a crewmate retries instead of reporting."""
        r = run(GUARD, bash(self.a, "pnpm test:ui"), self.state)
        first = r.stderr.splitlines()[0]
        self.assertTrue(first.startswith("Not a refusal: run this same command again, unchanged"), first)
        self.assertIn("not a way around it", first)
        self.assertIn("WEB_PORT=4400, WORKER_PORT=4401", first)
        self.assertTrue(r.stderr.splitlines()[1].startswith("Register the block's release now: infinitary-stops-axi add"))

    def test_default_range_clears_stream_companions(self):
        """Streams in 3900-4099 run UI companions at +100, +200 and +300, up to 4399: no block starts below 4400,
        and a block's own companions (base+100..+309) stay out of the range."""
        bases = []
        for i in range(10):
            c = make_repo(self.tmp, "r%d" % i, {".increments/shared.md": SHARED})
            r = run(GUARD, bash(c, "playwright test"), self.state)
            bases.append(int(r.stderr.split("port block ")[1].split(",")[0]))
        self.assertEqual(bases, list(range(4400, 4500, 10)))
        streams = set(range(3900, 4100))
        companions = {p + k for p in streams for k in (100, 200, 300)}
        blocks = {b + i for b in bases for i in range(10)}
        self.assertFalse(blocks & (streams | companions))
        self.assertFalse(blocks & {p + k for p in blocks for k in (100, 200, 300)})

    def test_computer_config_still_sets_the_range(self):
        os.makedirs(self.state)
        with open(os.path.join(self.state, "config.json"), "w") as f:
            json.dump({"start": 5000}, f)
        r = run(GUARD, bash(self.a, "playwright test"), self.state)
        self.assertIn("port block 5000", r.stderr)

    def env_of(self, copy):
        with open(os.path.join(copy, ".env")) as f:
            return f.read()

    def test_lost_port_lines_are_restored(self):
        """A fresh-copy step that copies the main checkout's file over the copy's must not send the
        next dev server to the mainline's port: the guard writes the block's lines back, and the call goes."""
        run(GUARD, bash(self.a, "pnpm test:ui"), self.state)
        write(self.a, ".env", "REMOTE_HOST=build-host\nOTHER=2\n")  # cp ~/git/x/.env .env
        r = run(GUARD, bash(self.a, "pnpm test:ui"), self.state)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("lost block 4400's lines", r.stderr)
        env = self.env_of(self.a)
        for line in ("WEB_PORT=4400", "WORKER_PORT=4401", "APP_UI_DB_DIR=/tmp/app-ui-4402", "OTHER=2",
                     "REMOTE_HOST=build-host"):
            self.assertIn(line, env.splitlines())
        again = run(GUARD, bash(self.a, "pnpm test:ui"), self.state)
        self.assertEqual((again.returncode, again.stderr), (0, ""))

    def test_mainline_port_values_are_replaced(self):
        run(GUARD, bash(self.a, "next dev"), self.state)
        write(self.a, ".env", "export WEB_PORT=3900\nWORKER_PORT=\"3901\" # main\nWEB_PORT=3900\nAPP_UI_DB_DIR=/tmp/app-ui-4402\n")
        r = run(GUARD, bash(self.a, "next dev"), self.state)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.env_of(self.a).splitlines(),
                         ["WEB_PORT=4400", "WORKER_PORT=4401", "WEB_PORT=4400", "APP_UI_DB_DIR=/tmp/app-ui-4402"])

    def test_quoted_and_exported_lines_are_kept(self):
        run(GUARD, bash(self.a, "next dev"), self.state)
        text = "export WEB_PORT=4400\nWORKER_PORT='4401'\nAPP_UI_DB_DIR=\"/tmp/app-ui-4402\" # private\n"
        write(self.a, ".env", text)
        r = run(GUARD, bash(self.a, "next dev"), self.state)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual(self.env_of(self.a), text)

    def test_settings_file_outside_the_copy_stops(self):
        run(GUARD, bash(self.a, "next dev"), self.state)
        outside = os.path.join(self.tmp, "main.env")
        write(self.tmp, "main.env", "WEB_PORT=3900\n")
        os.remove(os.path.join(self.a, ".env"))
        os.symlink(outside, os.path.join(self.a, ".env"))
        r = run(GUARD, bash(self.a, "next dev"), self.state)
        self.assertEqual(r.returncode, 2)
        self.assertIn("points outside the copy", r.stderr)
        with open(outside) as f:
            self.assertEqual(f.read(), "WEB_PORT=3900\n")
        self.assertEqual(run(GUARD, bash(self.a, "ls"), self.state).returncode, 0)

    def test_second_copy_gets_next_block_and_release_frees(self):
        run(GUARD, bash(self.a, "playwright test"), self.state)
        r = run(GUARD, bash(self.b, "playwright test"), self.state)
        self.assertIn("port block 4410", r.stderr)
        self.assertEqual(run(GUARD, {}, self.state, "release", self.a).returncode, 0)
        c = make_repo(self.tmp, "c", {".increments/shared.md": SHARED})
        r = run(GUARD, bash(c, "next dev"), self.state)
        self.assertIn("port block 4400", r.stderr)

    def test_block_freed_when_copy_folder_is_gone(self):
        run(GUARD, bash(self.a, "playwright test"), self.state)
        subprocess.run(["rm", "-rf", self.a])
        r = run(GUARD, bash(self.b, "playwright test"), self.state)
        self.assertIn("port block 4400", r.stderr)

    def test_all_blocks_held(self):
        os.makedirs(self.state)
        with open(os.path.join(self.state, "ports.json"), "w") as f:
            json.dump({"holds": [{"base": 4400 + 10 * i, "copy": self.tmp, "until": time.time() + 3600} for i in range(10)],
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


ANCHORED = """# Increments: shared things

## Ports
settings file: .env
- `WEB_PORT` = base

## Needs a block
- `^(\\w+=\\S+\\s+)*pnpm app (test:ui|dev)\\b`
- `^pnpm exec playwright test\\b`
- `^(pnpm( --filter \\S+)? )?(exec )?next dev\\b`

## Never from a crewmate
- `^(\\w+=\\S+\\s+)*pnpm app deploy\\b`: Deploys run only from the main checkout
- `^pkill\\b`: stop a process by its pid
"""
ROOT_PACKAGE = '{"name": "x", "scripts": {"app": "tsx scripts/app.ts", "test": "vitest run"}}'
WEB_PACKAGE = '{"name": "@x/web", "scripts": {"dev": "next dev --port ${WEB_PORT:-3900}", "build": "next build"}}'


ASKING = """# Increments: shared things

## Never from a crewmate
- `^pnpm app remote:status\\b`: Production reads are the captain's.
- `^pnpm app remote:logs\\b`: Logs are the captain's.
- `^pnpm app remote:deliver\\b`: Delivering mail is the captain's.
- `^ssh example-prod\\b`: Production shell is the captain's.
- `^pnpm app deploy\\b`: Deploys are the captain's.

## Ask the captain first
- `^pnpm app remote:status\\b`: Production status waits for the captain's yes.
- `^pnpm app remote:logs\\b`: Logs wait for the captain's yes.
- `^pnpm app remote:deliver\\b`: Delivering waits for the captain's yes.
- `^ssh example-prod\\b`

## Crewmates may run
- `^pnpm app remote:logs\\b`

## A grant may cover
- `^pnpm app remote:status\\b`
- `^ssh example-prod\\b`
"""
STATUS = "DEPLOY_HOST=example-prod pnpm app remote:status"


class AskAndGrantTests(unittest.TestCase):
    """## Ask the captain first, ## Crewmates may run, ## A grant may cover and guard.py grant."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, "state")
        self.a = make_repo(self.tmp, "a", {".increments/shared.md": ASKING})
        self.b = make_repo(self.tmp, "b", {".increments/shared.md": ASKING})
        self.plain = make_repo(self.tmp, "plain", {".increments/shared.md": SHARED})
        self.none = make_repo(self.tmp, "none", {"README.md": "x"})

    def env(self, **extra):
        e = dict(os.environ, INCREMENTS_STATE=self.state)
        e.pop("CLAUDE_CODE_SESSION_ID", None)
        e.update(extra)
        return e

    def hook(self, copy, cmd, session="s1", shell_session="s1"):
        env = self.env(**({"CLAUDE_CODE_SESSION_ID": shell_session} if shell_session else {}))
        event = bash(copy, cmd)
        event["session_id"] = session
        return subprocess.run([sys.executable, GUARD], input=json.dumps(event), capture_output=True, text=True, env=env)

    def asked(self, r):
        self.assertEqual((r.returncode, r.stderr), (0, ""), r.stderr)
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "ask")
        return out["permissionDecisionReason"]

    def went(self, r):
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""), r.stderr)

    def grant(self, copy, *args, session="s1"):
        env = self.env(**({"CLAUDE_CODE_SESSION_ID": session} if session else {}))
        return subprocess.run([sys.executable, GUARD, "grant"] + list(args), cwd=copy, capture_output=True,
                              text=True, env=env)

    def grants(self):
        with open(os.path.join(self.state, "grants.json")) as f:
            return json.load(f)["grants"]

    # 1. ask instead of stop
    def test_a_never_command_also_listed_to_ask_is_held_with_the_repos_words(self):
        why = self.asked(self.hook(self.a, "pnpm app remote:status"))
        self.assertIn("Production status waits for the captain's yes", why)
        self.assertIn("consent card", why)
        self.assertIn("this exact command", why)

    def test_held_in_every_wrapping_the_never_rule_reads(self):
        for cmd in ("DEPLOY_HOST=example-prod pnpm app remote:status", "timeout 60 pnpm app remote:status",
                    "bash -c 'pnpm app remote:status'", "echo hi && pnpm app remote:status | head"):
            self.asked(self.hook(self.a, cmd))

    def test_env_options_do_not_hide_a_never_command(self):
        for cmd in ("env -vu X pnpm app deploy", "env -iu X pnpm app deploy", "env -S 'pnpm app deploy'",
                    "env --split-string='pnpm app deploy' --"):
            self.assertEqual(self.hook(self.a, cmd).returncode, 2, cmd)
        self.asked(self.hook(self.a, "env -vu X pnpm app remote:status"))

    def test_a_never_command_not_listed_to_ask_is_still_stopped(self):
        r = self.hook(self.a, "pnpm app deploy --prod")
        self.assertEqual(r.returncode, 2)
        self.assertIn("Deploys are the captain's", r.stderr)
        self.assertEqual(r.stdout, "")

    def test_fails_closed_a_stop_beats_an_ask_in_the_same_call(self):
        for cmd in ("pnpm app remote:status; pnpm app deploy", "pnpm app deploy && pnpm app remote:status",
                    "bash -c 'pnpm app remote:status; pnpm app deploy'"):
            r = self.hook(self.a, cmd)
            self.assertEqual(r.returncode, 2, cmd)
            self.assertEqual(r.stdout, "", cmd)

    def test_a_repo_without_the_section_stops_as_before(self):
        # what an older guard does with the same file: it never reads the section, so the Never line stops
        text = ASKING.split("## Ask the captain first")[0]
        copy = make_repo(self.tmp, "old", {".increments/shared.md": text})
        r = self.hook(copy, "pnpm app remote:status")
        self.assertEqual(r.returncode, 2)

    def test_the_ask_section_alone_never_lets_a_command_through(self):
        text = "## Ask the captain first\n- `^pnpm app remote:status\\b`: words\n"
        copy = make_repo(self.tmp, "only", {".increments/shared.md": text})
        self.went(self.hook(copy, "pnpm app remote:status"))  # nothing marks it never, so nothing changes

    def test_a_stop_for_a_missing_setting_still_beats_an_ask(self):
        text = ASKING + "\n## Needs a setting\n- `^pnpm app remote:status\\b` needs `APP_X`: needs it\n"
        copy = make_repo(self.tmp, "set", {".increments/shared.md": text})
        self.assertEqual(self.hook(copy, "pnpm app remote:status").returncode, 2)
        self.asked(self.hook(copy, "APP_X=1 pnpm app remote:status"))

    def test_unrelated_commands_and_other_repos_go(self):
        self.went(self.hook(self.a, "ls -la"))
        self.went(self.hook(self.none, "pnpm app remote:status"))
        self.assertEqual(self.hook(self.plain, "myapp deploy").returncode, 2)

    # 2. standing: Crewmates may run
    def test_a_held_command_listed_to_run_goes_for_every_task(self):
        self.went(self.hook(self.a, "pnpm app remote:logs --tail 20"))
        self.went(self.hook(self.b, "bash -c 'pnpm app remote:logs'"))
        self.asked(self.hook(self.a, "pnpm app remote:logs; pnpm app remote:status"))  # one held form needs the yes
        self.assertEqual(self.hook(self.a, "pnpm app remote:logs; pnpm app deploy").returncode, 2)

    def test_the_crew_section_alone_does_not_loosen_a_stop(self):
        text = ASKING.replace("## Ask the captain first\n", "## Ask the captain first\n- `^none\\b`\n").replace(
            "- `^pnpm app remote:logs\\b`: Logs wait for the captain's yes.\n", "")
        copy = make_repo(self.tmp, "nologs", {".increments/shared.md": text})
        self.assertEqual(self.hook(copy, "pnpm app remote:logs").returncode, 2)

    # 3. grants
    def test_the_ask_names_the_exact_grant_line_where_a_grant_could_cover_it(self):
        why = self.asked(self.hook(self.a, STATUS))
        self.assertIn("grant --host example-prod --hours 12 '^pnpm app remote:status\\b'", why)
        self.assertIn(GUARD, why)
        self.assertNotIn("grant --host", self.asked(self.hook(self.a, "pnpm app remote:deliver")))

    def test_a_grant_is_recorded_with_copy_conversation_host_entries_and_end(self):
        before = time.time()
        r = self.grant(self.a, "--host", "example-prod", "--hours", "2", "^pnpm app remote:status\\b")
        self.assertEqual(r.returncode, 0, r.stderr)
        g = self.grants()
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["copy"], g[0]["conversation"], g[0]["host"], g[0]["entries"]),
                         (self.a, "s1", "example-prod", ["^pnpm app remote:status\\b"]))
        self.assertAlmostEqual(g[0]["end"], before + 7200, delta=30)

    def test_a_held_command_that_needs_a_block_or_a_hold_still_gets_it_before_the_ask(self):
        text = ASKING + "\n## Needs a block\n- `^pnpm app remote:status\\b`\n\n## Ports\nsettings file: .env\n- `WEB_PORT` = base\n"
        copy = make_repo(self.tmp, "blk", {".increments/shared.md": text})
        first = self.hook(copy, "pnpm app remote:status")
        self.assertEqual(first.returncode, 2)
        self.assertIn("port block", first.stderr)
        self.asked(self.hook(copy, "pnpm app remote:status"))

    def test_a_grants_file_with_wrong_types_cannot_make_the_guard_fail_open(self):
        os.makedirs(self.state)
        with open(os.path.join(self.state, "grants.json"), "w") as f:
            json.dump({"grants": [{"copy": self.a, "host": "example-prod", "end": time.time() + 99,
                                   "conversation": "", "entries": 5}, 7, {"copy": 1}]}, f)
        self.asked(self.hook(self.a, STATUS))
        self.assertEqual(self.hook(self.a, "pnpm app deploy").returncode, 2)

    def test_the_grant_command_is_always_held_for_the_captains_yes(self):
        line = "python3 %s grant --host example-prod --hours 2 '^pnpm app remote:status\\b'" % GUARD
        for copy in (self.a, self.plain, self.none):
            why = self.asked(self.hook(copy, line))
            self.assertIn("makes a grant", why)
        self.asked(self.hook(self.a, "bash -c %s" % json.dumps(line)))
        self.asked(self.hook(self.a, "cd /tmp && python3 ./guard.py grant --host x --hours 1 e"))
        self.asked(self.hook(self.a, "G=grant; python3 guard.py $G --host x --hours 1 e"))
        self.assertFalse(os.path.exists(self.state), "the hook alone records nothing")

    def test_a_grant_refuses_an_entry_not_on_the_default_branchs_list(self):
        for entry in ("^pnpm app remote:deliver\\b", "^pnpm app deploy\\b", "pnpm app remote:status"):
            r = self.grant(self.a, "--host", "example-prod", "--hours", "1", entry)
            self.assertEqual(r.returncode, 1, entry)
            self.assertIn("not on the default branch's list", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.state, "grants.json")))
        # the copy's own file does not count: only the default branch's
        write(self.a, ".increments/shared.md", ASKING + "- `^pnpm app remote:deliver\\b`\n")
        r = self.grant(self.a, "--host", "example-prod", "--hours", "1", "^pnpm app remote:deliver\\b")
        self.assertEqual(r.returncode, 1)

    def test_a_grant_ends_at_most_twelve_hours_away(self):
        for hours in ("12.5", "13", "100", "0", "-1", "x"):
            r = self.grant(self.a, "--host", "example-prod", "--hours", hours, "^pnpm app remote:status\\b")
            self.assertEqual(r.returncode, 1, hours)
            self.assertIn("at most 12 hours", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.state, "grants.json")))
        r = self.grant(self.a, "--host", "example-prod", "--hours", "12", "^pnpm app remote:status\\b")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_grant_needs_a_plain_host_and_a_repo_with_increments(self):
        bad = self.grant(self.a, "--host", "bad host;x", "--hours", "1", "^pnpm app remote:status\\b")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("such as example-prod", bad.stderr)  # the refusal's example is a neutral alias
        self.assertEqual(self.grant(self.none, "--host", "h", "--hours", "1", "e").returncode, 1)
        self.assertEqual(self.grant(self.plain, "--host", "h", "--hours", "1", "e").returncode, 1)

    def grant_status(self, copy=None, hours="2", session="s1"):
        r = self.grant(copy or self.a, "--host", "example-prod", "--hours", hours, "^pnpm app remote:status\\b",
                       session=session)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_held_command_goes_under_a_live_grant_with_its_own_host(self):
        self.grant_status()
        self.went(self.hook(self.a, STATUS))
        self.went(self.hook(self.a, "bash -c 'DEPLOY_HOST=example-prod pnpm app remote:status'"))
        self.went(self.hook(self.a, "env DEPLOY_HOST=example-prod pnpm app remote:status --json"))
        self.went(self.hook(self.a, "timeout 60 env DEPLOY_HOST=example-prod pnpm app remote:status"))
        self.went(self.hook(self.a, "env -S 'DEPLOY_HOST=example-prod pnpm app remote:status'"))

    def test_the_host_must_be_the_grants_and_set_by_the_command_itself(self):
        self.grant_status()
        for cmd in ("pnpm app remote:status", "DEPLOY_HOST=example-stage pnpm app remote:status",
                    "DEPLOY_HOST=example-prod true; pnpm app remote:status",
                    "DEPLOY_HOST=example-prod env -u DEPLOY_HOST pnpm app remote:status",
                    "DEPLOY_HOST=$H pnpm app remote:status",
                    # only a setting in front of the command (or after env) counts: nothing that merely
                    # looks like it, or that a shell may skip, run elsewhere or undo
                    "export DEPLOY_HOST=example-prod; pnpm app remote:status",
                    "(export DEPLOY_HOST=example-prod); pnpm app remote:status",
                    "true || export DEPLOY_HOST=example-prod; pnpm app remote:status",
                    "DEPLOY_HOST=example-prod; pnpm app remote:status",
                    "DEPLOY_HOST=example-prod env -vu DEPLOY_HOST pnpm app remote:status",
                    "DEPLOY_HOST=example-prod env -S 'DEPLOY_HOST=evil pnpm app remote:status'",
                    "DEPLOY_HOST=example-prod env -iS 'pnpm app remote:status'",
                    "DEPLOY_HOST=example-prod sudo pnpm app remote:status",
                    "DEPLOY_HOST=example-prod bash -c '{ export DEPLOY_HOST=evil; pnpm app remote:status; }'",
                    "DEPLOY_HOST=example-prod bash -c 'unset DEPLOY_HOST; pnpm app remote:status'",
                    "DEPLOY_HOST=example-prod bash -c 'command export DEPLOY_HOST=evil; pnpm app remote:status'",
                    "DEPLOY_HOST=example-prod pnpm app remote:status; DEPLOY_HOST=other pnpm app remote:status"):
            self.asked(self.hook(self.a, cmd))

    def test_a_grant_covers_only_the_entries_it_names(self):
        self.grant_status()
        self.asked(self.hook(self.a, "DEPLOY_HOST=example-prod ssh example-prod uptime"))
        self.asked(self.hook(self.a, "DEPLOY_HOST=example-prod pnpm app remote:deliver"))
        self.assertEqual(self.hook(self.a, "DEPLOY_HOST=example-prod pnpm app deploy").returncode, 2)
        self.asked(self.hook(self.a, STATUS + "; DEPLOY_HOST=example-prod ssh example-prod uptime"))

    def test_a_grant_is_bound_to_its_copy_and_conversation(self):
        self.grant_status()
        self.asked(self.hook(self.b, STATUS))
        self.asked(self.hook(self.a, STATUS, session="s2", shell_session="s2"))
        self.went(self.hook(self.a, STATUS, session="s1", shell_session="s1"))

    def test_when_the_hooks_session_is_not_the_shells_the_grant_binds_to_the_copy_alone_and_says_so(self):
        self.grant_status()
        self.went(self.hook(self.a, STATUS, session="other", shell_session="s1"))
        self.went(self.hook(self.a, STATUS, session="s1", shell_session=""))
        self.asked(self.hook(self.b, STATUS, session="other", shell_session="s1"))
        why = self.asked(self.hook(self.a, "pnpm app remote:deliver", session="other", shell_session="s1"))
        self.assertIn("binds to this copy alone", why)
        line = "python3 %s grant --host h --hours 1 e" % GUARD
        self.assertIn("binds to the copy alone", self.asked(self.hook(self.a, line, session="other", shell_session="s1")))
        self.assertNotIn("copy alone", self.asked(self.hook(self.a, line)))

    def test_an_ended_grant_no_longer_covers_and_is_dropped_when_another_is_made(self):
        self.grant_status()
        data = self.grants()
        data[0]["end"] = time.time() - 1
        with open(os.path.join(self.state, "grants.json"), "w") as f:
            json.dump({"grants": data}, f)
        self.asked(self.hook(self.a, STATUS))
        self.grant_status(self.b)
        self.assertEqual([g["copy"] for g in self.grants()], [self.b])

    def test_a_grant_for_a_removed_copy_does_not_cover(self):
        self.grant_status()
        data = self.grants()
        data[0]["copy"] = os.path.join(self.tmp, "gone")
        with open(os.path.join(self.state, "grants.json"), "w") as f:
            json.dump({"grants": data}, f)
        self.asked(self.hook(self.a, STATUS))

    def test_an_entry_taken_off_the_list_stops_covering(self):
        self.grant_status()
        text = ASKING.replace("- `^pnpm app remote:status\\b`\n", "")
        self.assertNotEqual(text, ASKING)
        self.went(self.hook(self.a, STATUS))
        pusher = os.path.join(self.tmp, "pusher")
        sh(self.tmp, "git", "clone", "-q", os.path.join(self.tmp, "a.git"), pusher)
        write(pusher, ".increments/shared.md", text)
        sh(pusher, "git", "commit", "-qam", "drop the entry")
        sh(pusher, "git", "push", "-q", "origin", "HEAD:main")
        sh(self.a, "git", "fetch", "-q", "origin")
        self.asked(self.hook(self.a, STATUS))

    def test_a_second_grant_for_the_same_copy_and_conversation_replaces_the_first(self):
        self.grant_status(hours="1")
        self.grant_status(hours="3")
        self.assertEqual(len(self.grants()), 1)
        self.grant_status(session="s9")
        self.assertEqual(len(self.grants()), 2)

    def test_release_removes_a_copys_grants_only(self):
        self.grant_status()
        self.grant_status(self.b)
        r = subprocess.run([sys.executable, GUARD, "release", self.a], capture_output=True, text=True, env=self.env())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([g["copy"] for g in self.grants()], [self.b])
        self.asked(self.hook(self.a, STATUS))

    # the file itself
    def test_a_command_naming_the_grants_file_is_stopped_everywhere(self):
        for copy in (self.a, self.plain, self.none):
            for cmd in ("cat ~/.local/state/increments/grants.json", "echo '{}' > grants.json",
                        "bash -c 'rm grants.json'", "python3 -c \"open('x/grants.json','w')\""):
                r = self.hook(copy, cmd)
                self.assertEqual(r.returncode, 2, cmd)
                self.assertIn("grants.json", r.stderr)

    # explain
    def explain(self, copy, cmd, **extra):
        env = self.env(**extra)
        r = subprocess.run([sys.executable, GUARD, "explain", copy, cmd], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_explain_reports_ask_standing_and_granted(self):
        e = self.explain(self.a, STATUS)
        self.assertEqual((e["verdict"], e["host"], e["grant_entries"]),
                         ("ask", "example-prod", ["^pnpm app remote:status\\b"]))
        self.assertIn("waits for the captain's yes", e["words"])
        self.assertEqual(self.explain(self.a, "pnpm app remote:deliver")["grant_entries"], [])
        self.assertEqual(self.explain(self.a, "pnpm app remote:logs")["verdict"], "standing")
        self.assertEqual(self.explain(self.a, "pnpm app deploy")["verdict"], "never")
        self.assertEqual(self.explain(self.a, "cat grants.json")["verdict"], "never")
        self.grant_status()
        self.assertEqual(self.explain(self.a, STATUS, CLAUDE_CODE_SESSION_ID="s1")["verdict"], "granted")
        self.assertEqual(self.explain(self.a, STATUS, CLAUDE_CODE_SESSION_ID="s2")["verdict"], "ask")
        self.assertEqual(self.explain(self.b, STATUS, CLAUDE_CODE_SESSION_ID="s1")["verdict"], "ask")
        self.assertEqual(self.explain(self.a, "ls")["verdict"], "go")

    def test_explain_writes_nothing(self):
        self.explain(self.a, STATUS)
        self.assertFalse(os.path.exists(self.state))

    # only a command that runs guard.py grant is a grant; the words alone are not
    HARMLESS = ("python3 prepare.py --note 'the guard must not hold a grant for this story'",
                "grep -n grant tools/increments/guard.py", "sed -n 1400,1420p tools/increments/guard.py",
                "echo guard grant")
    REAL = ("python3 tools/increments/guard.py grant --host h",
            "cd tools/increments && python3 guard.py grant --host h",
            "bash -c 'python3 guard.py grant --host h'",
            "bash <<EOF\npython3 guard.py grant --host h\nEOF")

    def test_harmless_commands_naming_guard_and_grant_go(self):
        for cmd in self.HARMLESS:
            self.went(self.hook(self.a, cmd))
            self.assertEqual(self.explain(self.a, cmd)["verdict"], "go", cmd)

    def test_real_grant_calls_stay_held(self):
        for cmd in self.REAL:
            self.asked(self.hook(self.a, cmd))
            self.assertEqual(self.explain(self.a, cmd)["verdict"], "ask", cmd)



class ExplainTests(unittest.TestCase):
    """guard.py explain: what the guard would do, with no block and no hold taken."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, "state")
        self.a = make_repo(self.tmp, "a", {".increments/shared.md": SHARED + "\n## Needs a setting\n- `playwright test` needs `UI_PORT`: it takes a fixed port otherwise\n"})
        self.none = make_repo(self.tmp, "none", {"README.md": "x"})

    def explain(self, copy, command):
        env = dict(os.environ, INCREMENTS_STATE=self.state)
        r = subprocess.run([sys.executable, GUARD, "explain", copy, command], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_verdicts(self):
        self.assertEqual(self.explain(self.a, "pnpm myapp deploy")["verdict"], "never")
        self.assertIn("Deploys run only", self.explain(self.a, "myapp deploy")["words"])
        self.assertEqual(self.explain(self.a, "npx playwright test")["verdict"], "setting")
        self.assertEqual(self.explain(self.a, "UI_PORT=1 npx playwright test")["verdict"], "block")
        self.assertEqual(self.explain(self.a, "pnpm test:ui")["verdict"], "block")
        self.assertEqual(self.explain(self.a, "deploy-host-lock")["verdict"], "hold")
        self.assertEqual(self.explain(self.a, "ls -la")["verdict"], "go")
        self.assertEqual(self.explain(self.none, "myapp deploy")["verdict"], "go")

    def test_takes_no_block_and_writes_nothing(self):
        self.explain(self.a, "pnpm test:ui")
        self.explain(self.a, "deploy-host-lock")
        self.assertFalse(os.path.exists(self.state))
        self.assertFalse(os.path.exists(os.path.join(self.a, ".env")))


class WrappedCommandTests(unittest.TestCase):
    """Anchored patterns, as the setup skill asks for, still catch a command however it is wrapped:
    the forms a trial found slipping past, and more of the same kind."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.copy = make_repo(self.tmp, "w", {".increments/shared.md": ANCHORED, "package.json": ROOT_PACKAGE,
                                              "apps/web/package.json": WEB_PACKAGE, "scripts/app.ts": "x"})
        self.n = 0

    def guard(self, cmd):
        self.n += 1  # a fresh sheet each time, so every block command is handed a block
        return run(GUARD, bash(self.copy, cmd), os.path.join(self.tmp, "state%d" % self.n))

    def test_wrapped_never_commands_stop(self):
        for cmd in ("pnpm app deploy",
                    "DEPLOY_HOST=prod pnpm app deploy",
                    'bash -c "pnpm app deploy"',
                    "sh -lc 'cd apps/web && pnpm app deploy'",
                    "infinitary-load-axi run --processors 2 --memory-mib 2048 -- pnpm app deploy",
                    "env DEPLOY_HOST=prod pnpm app deploy",
                    "env -i PATH=/usr/bin pnpm app deploy",
                    "timeout 900 pnpm app deploy",
                    "timeout -k 5 900 pnpm app deploy",
                    "nice -n 10 pnpm app deploy",
                    "nohup pnpm app deploy",
                    "time pnpm app deploy",
                    "sudo -E pkill -f next",
                    "pnpm run app deploy",
                    "pnpm -s app deploy",
                    "pnpm --silent run app -- deploy",
                    "npm run app -- deploy",
                    "yarn app deploy",
                    "npx tsx scripts/app.ts deploy",
                    "pnpm exec tsx ./scripts/app.ts deploy",
                    "pnpm tsx scripts/app.ts deploy",
                    "node_modules/.bin/tsx scripts/app.ts deploy",
                    "(pnpm app deploy)",
                    "{ pnpm app deploy; }",
                    "echo start; $(pnpm app deploy)",
                    'echo "$(pnpm app deploy)"',
                    "echo `pnpm app deploy`",
                    "OUT=$(pnpm app deploy) ls",
                    "echo x`pnpm app deploy`y",
                    'eval "pnpm app deploy"',
                    "if true; then pnpm app deploy; fi",
                    "! pnpm app deploy",
                    "bash <<'EOF'\npnpm app deploy\nEOF",
                    "cat <<'EOF' > notes.md && pnpm app deploy\nnotes\nEOF",
                    "infinitary-load-axi run --processors 1 --memory-mib 512 -- timeout 60 env X=1 bash -c 'pnpm run app deploy'"):
            with self.subTest(cmd=cmd):
                r = self.guard(cmd)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("never a crewmate's here", r.stderr)

    def test_wrapped_block_commands_get_a_block(self):
        for cmd in ("pnpm app test:ui",
                    "infinitary-load-axi run --processors 4 --memory-mib 8192 -- pnpm app test:ui",
                    "env FOO=1 timeout 600 pnpm app dev",
                    "infinitary-load-axi run --processors 4 --memory-mib 8192 -- npx tsx scripts/app.ts test:ui",
                    "npx playwright test",
                    "node_modules/.bin/playwright test --workers=2",
                    "UI_PORT=4302 pnpm exec playwright test",
                    "pnpm --filter @x/web exec next dev",
                    "pnpm --filter @x/web dev",
                    "pnpm --filter web run dev",
                    "pnpm --filter ./apps/web dev",
                    "pnpm -C apps/web dev",
                    "cd apps/web && pnpm dev",
                    "npm run dev --workspace @x/web",
                    "yarn workspace @x/web dev",
                    'npx concurrently "pnpm app dev" "pnpm --filter @x/web build"'):
            with self.subTest(cmd=cmd):
                r = self.guard(cmd)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("port block 4400", r.stderr)

    def test_data_and_unlisted_commands_still_go(self):
        for cmd in ('git commit -m "pnpm app deploy later"',
                    "git commit -m 'run `pnpm app deploy` only from main'",
                    'git commit -m "run \\`pnpm app deploy\\` only from main"',
                    "echo 'pnpm app deploy' | cat",
                    "grep -rn \"pnpm app deploy\" docs",
                    "cat <<'EOF' > notes.md\npnpm app deploy\nEOF",
                    "git commit -m \"$(cat <<'EOF'\ndocs: pnpm app deploy is not ours\nEOF\n)\"",
                    "python3 - <<'EOF'\nprint('pnpm app deploy')\nEOF",
                    "git log -3  # pnpm app deploy",
                    "infinitary-load-axi run --processors 4 --memory-mib 8192 -- pnpm app test scripts",
                    "timeout 600 pnpm test",
                    "pnpm --filter @x/web build",
                    "pnpm install --frozen-lockfile",
                    "command -v pkill",
                    "ls -la 2>&1 && git status &> /dev/null"):
            with self.subTest(cmd=cmd):
                r = self.guard(cmd)
                self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_substitutions_are_read_in_order(self):
        """A command substitution is read where it sits, so a cd before it counts, as in the shell."""
        for cmd in ("cd apps/web && OUT=$(pnpm dev) true", 'cd apps/web && echo "$(pnpm dev)"'):
            with self.subTest(cmd=cmd):
                r = self.guard(cmd)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("port block 4400", r.stderr)
        self.assertEqual(self.guard("OUT=$(pnpm dev) true").returncode, 0)

    def test_stop_names_the_reading(self):
        r = self.guard("npx tsx scripts/app.ts deploy")
        self.assertIn("Deploys run only from the main checkout.", r.stderr)
        self.assertIn("read it as: pnpm app deploy", r.stderr)
        r = self.guard("timeout 9 pnpm app deploy")
        self.assertNotIn("read it as", r.stderr)

    def test_copy_scripts_only_add(self):
        """A script the copy itself adds is read too; the copy cannot hide one from the default branch."""
        write(self.copy, "package.json", '{"scripts": {"ship": "pnpm app deploy"}}')
        self.assertEqual(self.guard("pnpm ship").returncode, 2)
        self.assertEqual(self.guard("npx tsx scripts/app.ts deploy").returncode, 2)


SETTING = """# Increments: shared things

## Ports
settings file: .env
- `WEB_PORT` = base

## Needs a block
- `^(pnpm (exec )?|npx )?playwright test\\b`

## Never from a crewmate
- `^pnpm app deploy\\b`: Deploys run only from the main checkout

## Needs a setting
- `^(pnpm (exec )?|npx )?playwright test\\b` needs `UI_PORT`: without UI_PORT the test server takes 3900, the main checkout's port; put UI_PORT=<block base + 2> in front
- `^pnpm app shot\\b` needs `UI_PORT` and `SHOT_DIR`: a shot run needs its own port and folder
"""
SETTING_PACKAGE = '{"name": "x", "scripts": {"app": "tsx scripts/app.ts", "e2e": "playwright test"}}'


class NeedsASettingTests(unittest.TestCase):
    """A command listed under Needs a setting runs only with that setting on its own command line,
    however it is wrapped; the readings with the settings taken off must not hide them."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.copy = make_repo(self.tmp, "s", {".increments/shared.md": SETTING, "package.json": SETTING_PACKAGE,
                                              "scripts/app.ts": "x"})
        self.n = 0

    def guard(self, cmd, state=None):
        self.n += 1
        return run(GUARD, bash(self.copy, cmd), state or os.path.join(self.tmp, "state%d" % self.n))

    def held(self, state):
        try:
            with open(os.path.join(state, "ports.json")) as f:
                return json.load(f)["holds"]
        except FileNotFoundError:
            return []

    def test_missing_setting_stops_with_the_repos_words_and_holds_no_block(self):
        for cmd in ("pnpm exec playwright test",
                    "npx playwright test --workers=2",
                    "pnpm playwright test",
                    "playwright test",
                    "node_modules/.bin/playwright test",
                    "timeout 600 npx playwright test",
                    "infinitary-load-axi run --processors 4 --memory-mib 8192 -- pnpm exec playwright test",
                    "bash -c 'npx playwright test'",
                    "pnpm e2e",
                    "pnpm run e2e -- --workers=2",
                    "APP_UI_DB_DIR=/tmp/x npx playwright test",
                    "UI_PORT=4302 pnpm build && npx playwright test",
                    "UI_PORT=4302; npx playwright test",
                    "UI_PORT= npx playwright test",
                    'UI_PORT="" npx playwright test',
                    "UI_PORT=4302 env -i PATH=/usr/bin npx playwright test",
                    "UI_PORT=4302 env -u UI_PORT npx playwright test",
                    "export UI_PORT=4302; unset UI_PORT; npx playwright test",
                    "bash -c 'export UI_PORT=4302'; npx playwright test",
                    "UI_PORT=4302 pnpm e2e; pnpm e2e"):
            with self.subTest(cmd=cmd):
                state = os.path.join(self.tmp, "state-%d" % self.n)
                r = self.guard(cmd, state)
                self.assertEqual(r.returncode, 2, r.stderr)
                first = r.stderr.splitlines()[0]
                self.assertTrue(first.startswith("Stopped by the increments guard: this command needs UI_PORT set "
                                                 "on its own command line here"), first)
                self.assertIn("the test server takes 3900", first)
                self.assertIn("Run it again with UI_PORT=<value> in front", first)
                self.assertEqual(self.held(state), [])

    def test_prescribed_forms_get_their_block_then_go(self):
        for cmd in ("UI_PORT=4302 pnpm exec playwright test",
                    "UI_PORT=4302 APP_UI_DB_DIR=/tmp/app-ui-a npx playwright test --workers=2",
                    "UI_PORT=4302 pnpm playwright test --workers=2",
                    "infinitary-load-axi run --processors 4 --memory-mib 8192 -- env UI_PORT=4302 pnpm exec playwright test",
                    "UI_PORT=4302 infinitary-load-axi run --processors 4 --memory-mib 8192 -- npx playwright test",
                    "env UI_PORT=4302 npx playwright test",
                    "cross-env UI_PORT=4302 playwright test",
                    "export UI_PORT=4302 APP_UI_DB_DIR=/tmp/x && npx playwright test",
                    "UI_PORT=4302; export UI_PORT; npx playwright test",
                    "bash -c 'UI_PORT=4302 npx playwright test'",
                    "UI_PORT=4302 bash -c 'pnpm exec playwright test'",
                    "UI_PORT=4302 pnpm e2e",
                    "UI_PORT=$(( $(grep WEB_PORT .env | cut -d= -f2) + 2 )) npx playwright test",
                    "UI_PORT=`cat .ui-port` npx playwright test",
                    "cd apps && UI_PORT=4302 timeout 900 npx playwright test"):
            with self.subTest(cmd=cmd):
                state = os.path.join(self.tmp, "state-%d" % self.n)
                r = self.guard(cmd, state)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertTrue(r.stderr.startswith("Not a refusal: run this same command again"), r.stderr)
                again = self.guard(cmd, state)
                self.assertEqual((again.returncode, again.stderr), (0, ""))

    def test_several_settings_are_all_needed(self):
        r = self.guard("UI_PORT=4302 pnpm app shot home")
        self.assertEqual(r.returncode, 2)
        self.assertIn("needs SHOT_DIR set", r.stderr)
        self.assertIn("own port and folder", r.stderr)
        r = self.guard("pnpm app shot home")
        self.assertIn("needs UI_PORT and SHOT_DIR set", r.stderr)
        self.assertEqual(self.guard("UI_PORT=4302 SHOT_DIR=/tmp/s pnpm app shot home").returncode, 0)
        r = self.guard("npx tsx scripts/app.ts shot home")
        self.assertIn("The guard read it as: pnpm app shot home.", r.stderr)

    def test_line_naming_no_setting_is_ignored(self):
        p = make_repo(self.tmp, "bad", {".increments/shared.md": SETTING + "- `^pnpm app forgot\\b`: names no setting\n"})
        r = run(GUARD, bash(p, "pnpm app forgot"), os.path.join(self.tmp, "bad-state"))
        self.assertEqual(r.returncode, 0)
        self.assertIn("ignored a line under Needs a setting that names no setting", r.stderr)

    def test_never_still_comes_first_and_others_go(self):
        r = self.guard("UI_PORT=4302 pnpm app deploy")
        self.assertIn("never a crewmate's here", r.stderr)
        for cmd in ("npx playwright install chromium",
                    'git commit -m "npx playwright test needs UI_PORT"',
                    "echo 'playwright test'",
                    "pnpm app status"):
            with self.subTest(cmd=cmd):
                r = self.guard(cmd)
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_settings_section_may_point_elsewhere(self):
        shared = SETTING.split("## Needs a setting")[0] + "## Needs a setting\nsee CLAUDE.md → Test runs\n"
        p = make_repo(self.tmp, "ptr", {".increments/shared.md": shared,
                                        "CLAUDE.md": "# X\n\n## Test runs\n- `^npx playwright test\\b` needs `UI_PORT`: "
                                                     "name your port\n\n## Other\n"})
        r = run(GUARD, bash(p, "npx playwright test"), os.path.join(self.tmp, "ptr-state"))
        self.assertIn("name your port", r.stderr)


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

    def test_bare_docs_none_line_stops(self):
        """The reason must be on the Docs-none line itself, not borrowed from the next line."""
        for msg in ("fix: x\n\nDocs-none:\nsee the pull request", "fix: x\n\nDocs-none: \t\n\nmore words",
                    "fix: x\n\nDocs-none:"):
            with self.subTest(msg=msg):
                c = make_repo(self.tmp, "dn%d" % len(msg), {".increments/method.md": METHOD, "apps/a.ts": "1"})
                self.commit(c, "apps/b.ts", msg)
                r = run(DOCS, self.ev(c), self.tmp)
                self.assertEqual(r.returncode, 2, msg)
                self.assertIn("the reason on the same line", r.stderr)

    def test_uncommitted_docs_do_not_count(self):
        """The pull request carries only commits, so docs edited but not committed owe the same as none."""
        self.commit(self.copy, "apps/b.ts")
        write(self.copy, "docs/current/x.md", "edited")
        write(self.copy, "docs/current/new.md", "new")
        r = run(DOCS, self.ev(self.copy), self.tmp)
        self.assertEqual(r.returncode, 2)
        self.assertIn("committed no docs", r.stderr)
        self.assertIn("not committed", r.stderr)
        self.assertIn("docs/current/new.md, docs/current/x.md", r.stderr)
        sh(self.copy, "git", "add", "-A")
        sh(self.copy, "git", "commit", "-qm", "docs")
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

    def test_new_docs_folder_counts_once_committed(self):
        write(self.copy, "apps/n.ts", "1")
        write(self.copy, "docs/current/new/n.md", "1")
        r = run(DOCS, self.ev(self.copy), self.tmp)
        self.assertEqual(r.returncode, 2)
        self.assertIn("docs/current/new/n.md", r.stderr)
        sh(self.copy, "git", "add", "docs")
        sh(self.copy, "git", "commit", "-qm", "docs")
        self.assertEqual(run(DOCS, self.ev(self.copy), self.tmp).returncode, 0)

    def test_untracked_code_in_a_new_folder_counts(self):
        write(self.copy, "apps/new/deep/n.ts", "1")
        r = run(DOCS, self.ev(self.copy), self.tmp)
        self.assertEqual(r.returncode, 2)
        self.assertIn("apps/new/deep/n.ts", r.stderr)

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


class ExplainerExampleTests(unittest.TestCase):
    """The explainer's two example files: the checks read them as the page says they do."""

    @classmethod
    def setUpClass(cls):
        with open(EXPLAINER) as f:
            cls.page = f.read()

        def plain(pid):
            m = re.search(r'<pre id="%s"><code>(.*?)</code></pre>' % pid, cls.page, re.S)
            return html.unescape(m.group(1)) + "\n"

        cls.method, cls.shared = plain("example-method"), plain("example-shared")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.state)
        with open(os.path.join(self.state, "config.json"), "w") as f:
            json.dump({"start": 4410}, f)  # the block the page's table uses
        self.copy = make_repo(self.tmp, "shop", {".increments/method.md": self.method,
                                                 ".increments/shared.md": self.shared,
                                                 "apps/web/src/cart.ts": "1", "docs/current/cart.md": "d"})

    def guard(self, cmd):
        return run(GUARD, bash(self.copy, cmd), self.state)

    def test_annotated_view_shows_the_same_files(self):
        for nid, text in (("example-method-notes", self.method), ("example-shared-notes", self.shared)):
            block = self.page.split('id="%s"' % nid, 1)[1].split("</details>", 1)[0]
            rows = []
            for code in re.findall(r'<div class="ann-code"><code>(.*?)</code></div>', block, re.S):
                lines = re.split(r'<span class="l[^"]*">', code)[1:]
                rows.append("\n".join(html.unescape(re.sub(r"<[^>]+>", "", l)) for l in lines))
            self.assertEqual("\n\n".join(rows) + "\n", text, nid)

    def test_guard_table(self):
        r = self.guard("pnpm shop dev")
        self.assertEqual(r.returncode, 2)
        self.assertIn("port block 4410", r.stderr)
        with open(os.path.join(self.copy, ".env")) as f:
            env = f.read()
        self.assertIn("WEB_PORT=4410", env)
        self.assertIn("WORKER_PORT=4411", env)
        self.assertEqual(self.guard("pnpm shop dev").returncode, 0)
        r = self.guard("npx playwright test")
        self.assertEqual(r.returncode, 2)
        self.assertIn("UI_PORT", r.stderr)
        self.assertEqual(self.guard("UI_PORT=4412 npx playwright test").returncode, 0)
        for cmd in ("pnpm shop deploy", "timeout 600 pnpm run shop deploy"):
            r = self.guard(cmd)
            self.assertEqual(r.returncode, 2, cmd)
            self.assertIn("Only a person deploys, from the main checkout, after a merge.", r.stderr)
        self.assertEqual(self.guard("pnpm shop test:payments").returncode, 0)
        other = make_repo(self.tmp, "shop2", {".increments/shared.md": self.shared})
        r = run(GUARD, bash(other, "pnpm shop test:payments"), self.state)
        self.assertEqual(r.returncode, 2)
        self.assertIn("'payment sandbox' is held by another copy", r.stderr)
        self.assertEqual(self.guard("pnpm shop test").returncode, 0)

    def test_docs_notes(self):
        ev = {"tool_name": "mcp__infinitary__prepare_change", "cwd": self.copy, "tool_input": {}}

        def commit(path):
            write(self.copy, path, "2")
            sh(self.copy, "git", "add", "-A")
            sh(self.copy, "git", "commit", "-qm", "change")

        commit("apps/web/src/cart.test.ts")
        self.assertEqual(run(DOCS, ev, self.state).returncode, 0)  # a test alone owes no docs
        commit("apps/web/src/cart.ts")
        r = run(DOCS, ev, self.state)
        self.assertEqual(r.returncode, 2)
        self.assertIn("Repo rule: a change to behaviour", r.stderr)
        commit("README.md")
        self.assertEqual(run(DOCS, ev, self.state).returncode, 0)


class SyncTests(unittest.TestCase):
    """sync_to_skills_repo.py against scratch skills clones; the workspace itself is only read.
    In the skills repository's copy there is no workspace above the script, so the tests lay the
    copy out as one in a scratch folder and name it with --workspace."""

    @classmethod
    def setUpClass(cls):
        cls.ws_args = []
        if not IN_WORKSPACE:
            cls._ws = tempfile.TemporaryDirectory()
            cls.addClassCleanup(cls._ws.cleanup)
            ws = workspace_from_copy(os.path.dirname(HERE), os.path.join(cls._ws.name, "personal"))
            cls.ws_args = ["--workspace", ws]

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = self._t.name
        self.repo = make_repo(self.tmp, "skills", {"skills/other/SKILL.md": "x"})

    def tearDown(self):
        self._t.cleanup()

    def sync(self, *args, script=SYNC, workspace=None):
        ws = ["--workspace", workspace] if workspace else self.ws_args
        return subprocess.run([sys.executable, script, *ws, *args], capture_output=True, text=True, timeout=120)

    def test_workspace_names_where_the_files_come_from(self):
        ws = os.path.join(self.tmp, "ws")
        write(ws, "runbooks/increments/runbook.json", "{}\n")
        write(ws, "tools/increments/guard.py", "# guard\n")
        write(ws, "tools/increments/README.md", "# readme\n")
        write(ws, "increments-setup/manifest.json", '{"title": "T", "origin": {"taskId": "x"}}\n')
        self.assertEqual(self.sync("--repo", self.repo, workspace=ws).returncode, 0)
        top = os.path.join(self.repo, "skills", "increments")
        self.assertEqual(sorted(os.path.relpath(os.path.join(d, n), top) for d, _, ns in os.walk(top) for n in ns),
                         ["README.md", "panel/manifest.json", "runbook/runbook.json", "tools/guard.py"])
        with open(os.path.join(top, "panel", "manifest.json")) as f:
            self.assertEqual(json.load(f), {"title": "T"})
        self.assertEqual(self.sync("--repo", self.repo, "--check", workspace=ws).returncode, 0)
        self.assertEqual(self.sync("--repo", self.repo, "--check").returncode, 1)

    def test_refuses_a_folder_that_is_no_workspace(self):
        self.assertEqual(self.sync("--repo", self.repo).returncode, 0)
        top = os.path.join(self.repo, "skills", "increments")
        before = sorted(os.listdir(top))
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(os.path.join(empty, "tools", "increments"))
        r = self.sync("--repo", self.repo, workspace=empty)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("increments-setup/", r.stderr)
        self.assertEqual(self.sync("--repo", self.repo, "--check", workspace=empty).returncode, 2)
        # The script with no workspace two folders above it, as in the skills repository's copy,
        # refuses instead of marking the whole copy stale.
        lone = os.path.join(self.tmp, "elsewhere", "tools", "sync.py")
        os.makedirs(os.path.dirname(lone))
        shutil.copy2(SYNC, lone)
        r = subprocess.run([sys.executable, lone, "--repo", self.repo], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("--workspace", r.stderr)
        self.assertEqual(sorted(os.listdir(top)), before)
        self.assertEqual(self.sync("--repo", self.repo, "--check").returncode, 0)

    def test_copy_then_check_matches(self):
        self.assertEqual(self.sync("--repo", self.repo, "--check").returncode, 1)
        self.assertEqual(self.sync("--repo", self.repo).returncode, 0)
        top = os.path.join(self.repo, "skills", "increments")
        for name in ("README.md", "GUIDE.md", "explainer.html", "runbook/runbook.json", "tools/sync_to_skills_repo.py"):
            self.assertTrue(os.path.isfile(os.path.join(top, name)), name)
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "README.md")))
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "explainer.html")))
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "__pycache__")))
        r = self.sync("--repo", self.repo, "--check")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("matches", r.stdout)

    @unittest.skipUnless(IN_WORKSPACE, "this is the run it starts: the copy does not start another")
    def test_whole_file_passes_in_the_skills_repo_copy(self):
        # The README promises this file passes in the copy too, and the skills repository runs no checks of its own.
        # So build the copy the sync builds and run this whole file there once (about as long as a run here).
        self.assertEqual(self.sync("--repo", self.repo).returncode, 0)
        r = subprocess.run([sys.executable, os.path.join("skills", "increments", "tools", "test_increments.py")],
                           cwd=self.repo, capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr[-4000:])
        self.assertRegex(r.stderr, r"\nOK(?: \(skipped=\d+\))?\n$")

    def test_panel_is_copied_too(self):
        self.sync("--repo", self.repo)
        top = os.path.join(self.repo, "skills", "increments")
        for name in ("panel/manifest.json", "panel/panel.tsx", "panel/server.ts"):
            self.assertTrue(os.path.isfile(os.path.join(top, name)), name)
        write(top, "panel/old.tsx", "")
        r = self.sync("--repo", self.repo, "--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("stale: skills/increments/panel/old.tsx", r.stdout)

    def test_manifest_origin_stays_out_of_the_copy(self):
        self.sync("--repo", self.repo)
        with open(os.path.join(self.repo, "skills", "increments", "panel", "manifest.json")) as f:
            copied = json.load(f)
        self.assertNotIn("origin", copied)
        self.assertEqual(copied.get("title"), "Increments setup")
        self.assertEqual(self.sync("--repo", self.repo, "--check").returncode, 0)

    def test_published_drops_only_the_app_stamp(self):
        mod = sync_module()
        panel = os.path.join(self.tmp, "panel")
        self.addCleanup(setattr, mod, "PANEL", mod.PANEL)
        mod.PANEL = panel
        stamped = '{\n  "api": 2,\n  "title": "T",\n  "key": "\u21e7\u2318I",\n  "origin": {\n    "taskId": "abc123"\n  }\n}\n'
        write(panel, "manifest.json", stamped)
        out = mod.published(os.path.join(panel, "manifest.json")).decode("utf-8")
        self.assertEqual(out, '{\n  "api": 2,\n  "title": "T",\n  "key": "\u21e7\u2318I"\n}\n')
        clean = '{"api": 2}'
        write(panel, "manifest.json", clean)
        self.assertEqual(mod.published(os.path.join(panel, "manifest.json")), clean.encode())
        write(panel, "manifest.json", "not json {")
        self.assertEqual(mod.published(os.path.join(panel, "manifest.json")), b"not json {")
        write(panel, "other.json", stamped)  # only the manifest is changed
        self.assertEqual(mod.published(os.path.join(panel, "other.json")).decode("utf-8"), stamped)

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


class PublicTextTests(unittest.TestCase):
    """The files the skills repository copies name no clone's folder and carry no app task id."""

    def sources(self):
        roots = [os.path.join(WORKSPACE, "runbooks", "increments"), HERE, PANEL_DIR] if IN_WORKSPACE else [os.path.dirname(HERE)]
        for root in roots:
            for d, dirs, names in os.walk(root):
                dirs[:] = [x for x in dirs if x not in ("__pycache__", ".pytest_cache")]
                for n in names:
                    if not n.endswith(".pyc"):
                        yield os.path.join(d, n)

    def test_only_the_personal_workspace_is_named_under_the_fleet_folder(self):
        # Infinitary's own personal workspace is a fixed, documented place; any other folder there is
        # one person's clone and must not be written into the shared files.
        pattern = re.compile(r"""infinitary/fleet/([A-Za-z0-9_.-]+)|["']fleet["']\s*,\s*["']([A-Za-z0-9_.-]+)["']""")
        hits = []
        for path in self.sources():
            with open(path, encoding="utf-8", errors="replace") as f:
                for i, line in enumerate(f, 1):
                    for m in pattern.finditer(line):
                        if (m.group(1) or m.group(2)) != "personal":
                            hits.append("%s:%d: %s" % (os.path.relpath(path, WORKSPACE), i, line.strip()))
        self.assertEqual(hits, [])

    def test_published_manifest_has_no_task_id(self):
        manifest = os.path.join(PANEL_DIR, "manifest.json")
        if IN_WORKSPACE:
            data = json.loads(sync_module().published(manifest).decode("utf-8"))
        else:
            with open(manifest) as f:
                data = json.load(f)
        self.assertNotIn("origin", data)
        self.assertNotIn("taskId", json.dumps(data))


RUNBOOK = os.path.join(WORKSPACE, "runbooks", "increments") if IN_WORKSPACE else os.path.join(os.path.dirname(HERE), "runbook")


def read_text(*parts):
    with open(os.path.join(RUNBOOK, *parts), encoding="utf-8") as f:
        return f.read()


class IssuesFileTests(unittest.TestCase):
    """The third increments file, .increments/issues.md: its skill, setup format, crew line and public text."""

    def test_runbook_names_the_crew_file_and_it_exists(self):
        manifest = json.loads(read_text("runbook.json"))
        files = [c["file"] for c in manifest["crew"]]
        self.assertIn("crew-issues.md", files)
        for name in files:
            self.assertTrue(os.path.isfile(os.path.join(RUNBOOK, name)), name)
        self.assertIn(".increments/issues.md", manifest["description"])

    def test_skill_has_frontmatter_and_the_shared_rules(self):
        text = read_text("skills", "increment-issues", "SKILL.md")
        self.assertTrue(text.startswith("---\nname: increment-issues\n"))
        self.assertRegex(text, r"(?m)^description: .+")
        for rule in ("Look first", "five headings", "Claim before work", "Release", "Landed in", "No secrets",
                     "Only through", "Ready means"):
            self.assertIn(rule, text)

    def test_a_runs_claim_comment_ends_with_the_marker(self):
        # The two patterns a repo's claim check reads: the claim line anywhere, the marker only as the final line.
        claim = re.compile(r"^\s*(?:\*\*)?Taken(?:\*\*)? by `([A-Za-z0-9._-]+)`", re.M)
        marker = re.compile(r"<!-- infinitary-run: ([A-Za-z0-9._-]+) -->")
        skill = read_text("skills", "increment-issues", "SKILL.md")
        section = skill.split("## An increment run's claim\n", 1)[1].split("\n## ", 1)[0]
        comment = section.split("```\n", 2)[1]
        for blank, value in (("<increment>", "sample-fixes"), ("<YYYY-MM-DD>", "2026-12-20"),
                             ("<run id>", "run-sample-fixes-1a2b")):
            self.assertEqual(comment.count(blank), 1, blank)
            comment = comment.replace(blank, value)
        self.assertEqual(claim.search(comment).group(1), "sample-fixes")
        last = marker.fullmatch(comment.rstrip().split("\n")[-1])
        self.assertIsNotNone(last, comment)
        self.assertEqual(last.group(1), "run-sample-fixes-1a2b")
        self.assertIn("run marker", read_text("skills", "increment-run", "SKILL.md"))

    def test_side_findings_go_to_the_backlog_not_the_issues(self):
        for path in (("skills", "increment-issues", "SKILL.md"), ("crew-issues.md",), ("guide.md",),
                     ("skills", "increment-run", "SKILL.md")):
            text = read_text(*path)
            self.assertIn("Backlog", text, path)
        skill = read_text("skills", "increment-issues", "SKILL.md")
        self.assertIn("file_followup", skill)
        self.assertIn("only when the captain asks", skill)
        self.assertIn("never turns unasked filing on", skill)
        self.assertNotIn("anything noted for later becomes", skill.lower())

    def test_off_without_the_file(self):
        for path in (("crew-issues.md",), ("skills", "increment-issues", "SKILL.md")):
            self.assertIn("`.increments/issues.md`", read_text(*path))
        self.assertIn("this applies only if the repo has `.increments/issues.md`", read_text("crew-issues.md"))

    def test_setup_format_lists_every_section_the_skill_reads(self):
        setup = read_text("skills", "increment-setup", "SKILL.md")
        block = setup.split("# Increments: issues", 1)[1].split("```", 1)[0]
        sections = re.findall(r"(?m)^## (.+)$", block)
        self.assertEqual(sections, ["Tracker", "Kinds", "Areas", "Flags", "Shapes", "Claims", "Only through",
                                    "Old codes", "When to file"])
        skill = read_text("skills", "increment-issues", "SKILL.md")
        for name in ("## Kinds", "## Areas", "## Flags", "## Shapes", "## Claims", "## Only through", "## When to file"):
            self.assertIn(name, skill)

    def test_plan_run_explain_and_setup_know_the_file(self):
        for skill in ("increment-plan", "increment-run", "increment-explain", "increment-setup"):
            self.assertIn("issues", read_text("skills", skill, "SKILL.md"), skill)
        self.assertIn("claim", read_text("skills", "increment-run", "SKILL.md"))
        self.assertIn("Issues taken", read_text("skills", "increment-plan", "SKILL.md"))

    def test_the_two_checks_ignore_the_file(self):
        # Adding the third file must not change either check: they read only method.md and shared.md.
        for script in (GUARD, DOCS):
            with open(script, encoding="utf-8") as f:
                self.assertNotIn("issues.md", f.read())

    @staticmethod
    def leak_hits(root):
        # Home folders as a group and F[H] as a class, so this line holds nothing the skills repo's leak check flags.
        # A project's short name alone counts too, in any case. Caches are skipped, as the sync skips them.
        bad = re.compile(r"/(?:home|Users)/|\b(?:SCR|PERS|F[H])-\d+\b|\bBRB-\d+\b|(?i:\bf[h]\b)")
        hits = []
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if x not in ("__pycache__", ".pytest_cache")]
            for n in names:
                path = os.path.join(d, n)
                with open(path, encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f, 1):
                        if bad.search(line):
                            hits.append("%s:%d" % (os.path.relpath(path, root), i))
        return hits

    def test_published_files_have_no_home_path_task_id_or_project_name(self):
        # Every folder the skills repo copies: here the three workspace folders, there the one copy that holds them.
        for root in (RUNBOOK, HERE, PANEL_DIR) if IN_WORKSPACE else (os.path.dirname(HERE),):
            self.assertEqual(self.leak_hits(root), [], root)

    def test_leak_scan_catches_planted_leaks_and_skips_caches(self):
        # Planted lines are joined from parts, again so this file holds none of them.
        planted = ["/".join(["", "home", "someone", "notes"]), "/".join(["", "Users", "someone", "notes"]),
                   "-".join(["PERS", "12"]), "-".join(["F" + "H", "7"]), "-".join(["BRB", "3"]),
                   "the meaning " + "f" + "h" + "'s method gave it", "a clean line"]
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, "skills/any/SKILL.md", "\n".join(planted) + "\n")
            write(tmp, "skills/any/__pycache__/x.pyc", "\n".join(planted) + "\n")
            self.assertEqual(self.leak_hits(tmp), ["skills/any/SKILL.md:%d" % i for i in (1, 2, 3, 4, 5, 6)])

    @unittest.skipUnless(IN_WORKSPACE, "the proposal note lives only in the personal workspace")
    def test_proposal_note_is_saved(self):
        path = os.path.join(WORKSPACE, "docs", "thoughts", "2026-12-19-generic-issues-runbook.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(".increments/issues.md", text)
        self.assertIn("Backlog", text)





LIVE = ("the change runs for real: in the real runtime, talking to the real services it uses (the model, mail, the tracker, "
        "the task runner, the host), on this machine or a host. Mocked tests, recorded answers, stand-in services, fixtures, "
        "a file read and a text search are not live.")


def increments_texts():
    """Every text the runbook, the two people guides, the README and the setup view's parser hold."""
    files = [os.path.join(d, n) for d, _, names in os.walk(RUNBOOK) for n in names if n.endswith((".md", ".json"))]
    files += [GUIDE, README, EXPLAINER, os.path.join(PANEL_DIR, "parse.ts")]
    for path in files:
        with open(path, encoding="utf-8") as f:
            yield path, f.read()


class LiveTests(unittest.TestCase):
    """One term, live, in the meaning the earlier method gave it: a change run for real. Verified is kept apart: a test or
    a read verifies a done item and is never a live proof. A plan names its live proofs and the human gates among them; a
    Careful change asks about those human gates before its first edit, as planned gaps; the setup writes each repo's own
    way to run live into its method file."""

    def test_live_is_defined_once_in_a_crew_file_every_project_task_gets(self):
        manifest = json.loads(read_text("runbook.json"))
        entry = [c for c in manifest["crew"] if c["file"] == "crew-live.md"]
        self.assertEqual(entry, [{"file": "crew-live.md", "when": {"place": ["project"]}}])
        text = read_text("crew-live.md")
        self.assertIn("this applies only if the repo has `.increments/method.md`", text)
        self.assertIn("Live means " + LIVE, text)
        for path, other in increments_texts():
            if os.path.basename(path) != "crew-live.md":
                self.assertNotIn("Live means", other, path)
                if path.startswith(RUNBOOK + os.sep):
                    # The people guides repeat the same words for people (checked below); the runbook says them once.
                    self.assertNotIn("Mocked tests, recorded answers", other, path)

    def test_one_term_no_second_name_for_it(self):
        for path, text in increments_texts():
            for other in ("real system", "realsystem", "against the real", "not here:"):
                self.assertNotIn(other, text.lower(), path)

    def test_people_guides_carry_the_same_definition(self):
        with open(GUIDE, encoding="utf-8") as f:
            guide = f.read()
        with open(EXPLAINER, encoding="utf-8") as f:
            explainer = html.unescape(re.sub(r"<[^>]+>", "", f.read()))
        self.assertIn("- **Live**: " + LIVE + "\n", guide)
        self.assertIn("Live" + LIVE[0].upper() + LIVE[1:], explainer)
        for text in (guide, explainer):
            self.assertIn("A test or a read verifies; it is never a", text)
            self.assertIn("to accept the human gates as known gaps", text)
            self.assertIn("A test, a screenshot or a read can verify a done item; it is never a live proof.", text)

    def test_verified_is_not_live_and_a_read_never_passes_a_required_check(self):
        text = read_text("crew-live.md")
        self.assertIn("Verified means a done item is shown met by evidence named beside it", text)
        self.assertIn("A check observed only by a file read, text search or a unit test counts as verified, never as live: "
                      "it is never a live proof and never passes a required check.", text)
        self.assertIn("a file read, text search or unit test is never a required check's `observedBy`", text)
        for path in (("skills", "increment-plan", "SKILL.md"), ("skills", "increment-run", "SKILL.md")):
            self.assertRegex(read_text(*path), r"it is never a live (?:proof|pass)", path)

    def test_no_text_lets_a_read_count_as_live(self):
        # Every sentence naming a pass or a live proof beside a read, a search or a test says it is not one.
        seen = 0
        for path, text in increments_texts():
            text = re.sub(r"<[^>]+>", "", text)
            for sentence in re.split(r"(?<=\.)\s+", text):
                if re.search(r"\blive (?:pass|proof)|\bpass(?:es)? a required", sentence) and \
                        re.search(r"(?i)file read|a read\b(?! of real data)|text search|unit test|a test\b", sentence):
                    seen += 1
                    self.assertRegex(sentence, r"\b(?:not|never|neither|is a finding)\b", "%s: %s" % (os.path.basename(path), sentence))
        self.assertGreaterEqual(seen, 6)

    def test_careful_tasks_ask_about_human_gates_before_the_first_edit(self):
        rule = read_text("crew-live.md").split("Careful tasks", 1)[1]
        for words in ("before your first edit", "required checks are the live proofs the plan names",
                      "the crew can run live or a human gate", "Record a planned gap", "`planned true`",
                      "for each human gate then", "ask the captain about all of them on one card with the plan",
                      "keep building while it waits", "asks for that consent then", "found at the proof run"):
            self.assertIn(words, rule)
        self.assertIn("`## Live` section", read_text("crew-live.md"))

    def test_plan_names_its_live_proofs_and_human_gates(self):
        text = read_text("skills", "increment-plan", "SKILL.md")
        self.assertIn("**the test that proves it** and how it is **verified**", text)
        self.assertIn("- **Live proofs**:", text)
        self.assertIn("as a **human gate**", text)
        self.assertIn("`## Live` (`how:` and `human gates:`)", text)
        card = text.split("## 4. One plan card, one part", 1)[1]
        self.assertIn("The card lists the live proofs in plain words, and the human gates among them.", card)
        self.assertIn("accept the human gates as known gaps on one card before its first edit", card)

    def test_run_asks_once_before_its_first_edit_without_waiting(self):
        text = read_text("skills", "increment-run", "SKILL.md")
        before = text.split("## Before the first edit", 1)[1].split("## Shape", 1)[0]
        step = re.search(r"(?m)^4\. On a Careful run .+$", before)
        self.assertIsNotNone(step)
        for words in ("before the first edit", "Each live proof the crew can run is a required check",
                      "each human gate gets a planned gap", "one card asks the captain about them all",
                      "Start the epics without waiting for that card"):
            self.assertIn(words, step.group(0))
        self.assertIn("does not stop it either", text.split("## Before the first edit", 1)[0])
        self.assertIn("each live proof and how it ran, each human gate still owed", text.split("## Ship", 1)[1])
        guide = read_text("guide.md")
        self.assertIn("The run asks nothing between your cost card and its merge card, except on a Careful run:", guide)
        self.assertIn("accept the plan's human gates (live proofs only a person can give) as planned gaps", guide)

    def test_review_flags_a_read_as_a_required_check_or_an_unasked_human_gate(self):
        text = read_text("crew-review.md")
        self.assertIn("read the scenario list in the first code round", text)
        self.assertIn("a required check observed only by a file read, text search or a unit test", text)
        self.assertIn("neither a required check nor a planned gap asked before the first edit, is a finding", text)

    def test_setup_writes_the_repos_live_section(self):
        setup = read_text("skills", "increment-setup", "SKILL.md")
        block = setup.split("`.increments/method.md`:", 1)[1].split("```", 2)[1]
        self.assertEqual(re.findall(r"(?m)^## (.+)$", block),
                         ["Plans", "Testing", "Docs", "Re-document", "Review", "Live", "Spending"])
        live = block.split("## Live\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual([l.split(":", 1)[0] for l in live.splitlines()], ["how", "human gates"])
        self.assertIn("- Live:", setup.split("## 2. Write the files", 1)[0])
        self.assertIn("Live: this repo's facts for the runbook's one definition of live", setup)
        self.assertIn("so does the `## Live` section", setup.split("## Safe to repeat", 1)[1])
        self.assertIn("`human gates:`", read_text("skills", "increment-explain", "SKILL.md"))
        with open(README, encoding="utf-8") as f:
            self.assertIn("`## Live` (`how:`, `human gates:`", f.read())

    def test_explainer_example_has_the_section(self):
        with open(EXPLAINER, encoding="utf-8") as f:
            page = f.read()
        method = re.search(r'<pre id="example-method"><code>(.*?)</code></pre>', page, re.S).group(1)
        self.assertRegex(method, r"## Live\nhow: .+\nhuman gates: .+\n")

    def test_setup_view_lists_the_section(self):
        with open(os.path.join(PANEL_DIR, "parse.ts"), encoding="utf-8") as f:
            parse = f.read()
        self.assertIn('{ key: "live", file: "method", heading: "live", title: "Live"', parse)
        self.assertIn('case "live":', parse)
        self.assertIn('field(lines, "human gates")', parse)

    def test_setup_view_and_formats_list_the_ask_and_grant_sections(self):
        with open(os.path.join(PANEL_DIR, "parse.ts"), encoding="utf-8") as f:
            parse = f.read()
        for key, heading in (("askfirst", "ask the captain first"), ("mayrun", "crewmates may run"),
                             ("grantcover", "a grant may cover")):
            self.assertIn('{ key: "%s", file: "shared", heading: "%s"' % (key, heading), parse)
            self.assertIn('case "%s":' % key, parse)
        skill = read_text("skills", "increment-setup", "SKILL.md")
        for heading in ("## Ask the captain first", "## Crewmates may run", "## A grant may cover"):
            self.assertIn(heading, skill)


DRIVER = """
import { pathToFileURL } from "node:url";
const [server, store, repo, command] = process.argv.slice(2);
const { actions } = await import(pathToFileURL(server).href);
const kept = JSON.parse(store);
const ctx = { db: { get: async (k) => kept[k] } };
process.stdout.write(JSON.stringify(await actions.test({ repo, command }, ctx)));
"""


@unittest.skipUnless(shutil.which("node") and os.path.isfile(SERVER), "needs node and the setup view's server.ts")
class SetupViewFindsTheGuardTests(unittest.TestCase):
    """The setup view's "Try a command" box finds guard.py wherever it sits, under a scratch home folder."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = self._t.name
        self.home = os.path.join(self.tmp, "home")
        self.fleet = os.path.join(self.home, ".config", "infinitary", "fleet")
        os.makedirs(os.path.join(self.home, "git"))
        self.app = make_repo(os.path.join(self.home, "git"), "app", {".increments/shared.md": SHARED})
        write(self.tmp, "driver.mjs", DRIVER)

    def tearDown(self):
        self._t.cleanup()

    def put_guard(self, folder, place):
        target = os.path.join(folder, place, "guard.py")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy(GUARD, target)
        return target

    def ask(self, store=None, command="myapp deploy"):
        env = dict(os.environ, HOME=self.home, INCREMENTS_STATE=os.path.join(self.tmp, "state"))
        r = subprocess.run(["node", os.path.join(self.tmp, "driver.mjs"), SERVER, json.dumps(store or {}), "app", command],
                           capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_finds_the_personal_workspace_guard(self):
        self.put_guard(os.path.join(self.fleet, "personal"), os.path.join("tools", "increments"))
        v = self.ask()
        self.assertEqual(v["verdict"], "never", v)
        self.assertIn("Deploys run only", v["words"])
        self.assertEqual(self.ask(command="ls -la")["verdict"], "go")

    def test_finds_the_shared_copy_in_a_listed_project_folder(self):
        shared = os.path.join(self.home, "elsewhere", "shared")  # not one of the folders the view searches
        self.put_guard(shared, os.path.join("skills", "increments", "tools"))
        write(self.fleet, "personal/records/project-folders.json", json.dumps({"folders": {"SHARE": "~/elsewhere/shared"}}))
        self.assertEqual(self.ask()["verdict"], "never")

    def test_finds_the_shared_copy_in_a_clone_under_a_usual_folder(self):
        clone = os.path.join(self.home, "code", "any-name")
        os.makedirs(clone)
        sh(clone, "git", "init", "-q")
        self.put_guard(clone, os.path.join("skills", "increments", "tools"))
        self.assertEqual(self.ask()["verdict"], "never")

    def test_a_kept_guard_path_comes_first(self):
        kept = self.put_guard(os.path.join(self.tmp, "kept"), "")
        os.makedirs(os.path.join(self.fleet, "personal", "tools", "increments"))
        write(self.fleet, "personal/tools/increments/guard.py", "raise SystemExit(3)\n")  # would fail if run
        self.assertEqual(self.ask({"guard": kept})["verdict"], "never")

    def test_says_so_when_no_guard_is_found(self):
        v = self.ask()
        self.assertEqual(v["verdict"], "unknown")
        self.assertIn("guard (guard.py) was not found", v["why"])


if __name__ == "__main__":
    unittest.main()
