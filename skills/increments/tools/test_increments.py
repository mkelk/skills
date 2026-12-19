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
        self.assertIn("port block 4400", r.stderr)
        self.assertIn("release", r.stderr)
        with open(os.path.join(self.a, ".env")) as f:
            env = f.read()
        self.assertIn("WEB_PORT=4400", env)
        self.assertIn("WORKER_PORT=4401", env)
        self.assertIn("FP_UI_DB_DIR=/tmp/fp-ui-4402", env)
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
        for line in ("WEB_PORT=4400", "WORKER_PORT=4401", "FP_UI_DB_DIR=/tmp/fp-ui-4402", "OTHER=2",
                     "REMOTE_HOST=build-host"):
            self.assertIn(line, env.splitlines())
        again = run(GUARD, bash(self.a, "pnpm test:ui"), self.state)
        self.assertEqual((again.returncode, again.stderr), (0, ""))

    def test_mainline_port_values_are_replaced(self):
        run(GUARD, bash(self.a, "next dev"), self.state)
        write(self.a, ".env", "export WEB_PORT=3900\nWORKER_PORT=\"3901\" # main\nWEB_PORT=3900\nFP_UI_DB_DIR=/tmp/fp-ui-4402\n")
        r = run(GUARD, bash(self.a, "next dev"), self.state)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.env_of(self.a).splitlines(),
                         ["WEB_PORT=4400", "WORKER_PORT=4401", "WEB_PORT=4400", "FP_UI_DB_DIR=/tmp/fp-ui-4402"])

    def test_quoted_and_exported_lines_are_kept(self):
        run(GUARD, bash(self.a, "next dev"), self.state)
        text = "export WEB_PORT=4400\nWORKER_PORT='4401'\nFP_UI_DB_DIR=\"/tmp/fp-ui-4402\" # private\n"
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
                    "FP_UI_DB_DIR=/tmp/x npx playwright test",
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
                    "UI_PORT=4302 FP_UI_DB_DIR=/tmp/fp-ui-a npx playwright test --workers=2",
                    "UI_PORT=4302 pnpm playwright test --workers=2",
                    "infinitary-load-axi run --processors 4 --memory-mib 8192 -- env UI_PORT=4302 pnpm exec playwright test",
                    "UI_PORT=4302 infinitary-load-axi run --processors 4 --memory-mib 8192 -- npx playwright test",
                    "env UI_PORT=4302 npx playwright test",
                    "cross-env UI_PORT=4302 playwright test",
                    "export UI_PORT=4302 FP_UI_DB_DIR=/tmp/x && npx playwright test",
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
        for name in ("README.md", "GUIDE.md", "explainer.html", "runbook/runbook.json", "tools/sync_to_skills_repo.py"):
            self.assertTrue(os.path.isfile(os.path.join(top, name)), name)
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "README.md")))
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "explainer.html")))
        self.assertFalse(os.path.exists(os.path.join(top, "tools", "__pycache__")))
        r = self.sync("--repo", self.repo, "--check")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("matches", r.stdout)

    def test_panel_is_copied_too(self):
        self.sync("--repo", self.repo)
        top = os.path.join(self.repo, "skills", "increments")
        for name in ("panel/manifest.json", "panel/panel.tsx", "panel/server.ts"):
            self.assertTrue(os.path.isfile(os.path.join(top, name)), name)
        write(top, "panel/old.tsx", "")
        r = self.sync("--repo", self.repo, "--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("stale: skills/increments/panel/old.tsx", r.stdout)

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
