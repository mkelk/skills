#!/usr/bin/env python3
"""Opens the report in Lavish, so that the person can mark a place and ask Claude there. The only way this skill
starts Lavish: every call goes through one pinned version with the same settings.

usage: ask.py open <work folder> [--reopen] [--no-open]   open the page in the browser
       ask.py wait <work folder> [--say "answer"]          wait for what the person sends, after showing an answer
       ask.py say <work folder> "answer"                   show an answer and do not wait
       ask.py end <work folder>                            end the session
       ask.py stop                                         stop the server
"""
import argparse, hashlib, json, os, secrets, shutil, subprocess, sys, time, urllib.request
from page import asking_copy
import setupfile

VERSION = "0.1.101"
# Serve this computer only, send no usage counts, and give publishing an address where nothing answers.
NEEDED = {"LAVISH_AXI_HOST": "127.0.0.1", "LAVISH_AXI_TELEMETRY": "0",
          "LAVISH_AXI_HTML_APP_API_URL": "http://127.0.0.1:9"}
PORT = "4397"


def settings(ambient):
    """The environment Lavish runs in. Nothing of the person's own Lavish settings reaches it: one of them could
    open the server to the network or name a place to publish to."""
    env = {k: v for k, v in ambient.items() if not k.upper().startswith("LAVISH_")}
    env.update(NEEDED)
    # A port and a folder of its own, so that a server started with other settings is never taken over.
    env["LAVISH_AXI_PORT"] = ambient.get("PR_REPORT_ASK_PORT", PORT)
    env["LAVISH_AXI_STATE_DIR"] = os.path.join(ambient.get("HOME") or os.path.expanduser("~"), "pr-reports", ".lavish")
    return env


def switched_on(work):
    """Whether the setup lets the report of this work folder be opened in Lavish, as it reads now: the page on disk
    may be from before the setup said no."""
    try:
        with open(os.path.join(work, "facts.json"), encoding="utf-8") as f:
            facts = json.load(f)
        repo, base, config = facts["repo"], facts["change"]["base"], facts.get("config")
        return all(rules["lavish"] for rules in (setupfile.first_look(repo, config),
                                                 setupfile.for_change(repo, base, config)))
    except (OSError, ValueError, KeyError, setupfile.Missing, setupfile.Newer, setupfile.Unusable):
        return False


# No proxy of the person's stands between this launcher and its own server.
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def site(env):
    return "http://127.0.0.1:%s" % env["LAVISH_AXI_PORT"]


def health(env):
    try:
        with LOCAL.open(site(env) + "/health", timeout=2) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def wait_for(env, up, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = health(env)
        if bool(found) == up:
            return found
        time.sleep(0.1)
    raise SystemExit("Lavish was not started: its server on %s did not %s." % (site(env), "start" if up else "stop"))


def fits(found, folder):
    """Whether a server's own report of itself is the one asked for. An address it was asked to serve counts
    also while it has not got it yet."""
    return (found.get("app") == "lavish-axi" and found.get("version") == VERSION
            and os.path.realpath(str(found.get("state_dir"))) == folder
            and found.get("hosts") == ["127.0.0.1"] and found.get("requested_hosts") == ["127.0.0.1"])


def note(env):
    """What this launcher noted of the server it last started: its folder, then its process once verified."""
    try:
        with open(os.path.join(os.path.realpath(env["LAVISH_AXI_STATE_DIR"]), "server-folder"), encoding="utf-8") as f:
            return f.read().split()
    except OSError:
        return []


def write_note(root, *words):
    with open(os.path.join(root, "server-folder"), "w", encoding="utf-8") as f:
        f.write(" ".join(words))


def noted(env):
    """The environment with the folder of the server this launcher last started, if it has started one. Lavish
    takes a server for its own by that folder."""
    words = note(env)
    if not words:
        return env
    root = os.path.realpath(env["LAVISH_AXI_STATE_DIR"])
    return dict(env, LAVISH_AXI_STATE_DIR=os.path.join(root, os.path.basename(words[0])))


def ours(env, found):
    """The environment that reaches the running server if it is the very process this launcher verified, else
    None. A folder name alone does not say that: another process can be started with it."""
    mine, words = noted(env), note(env)
    if found and words[1:] == [found.get("process_id")] and fits(found, mine["LAVISH_AXI_STATE_DIR"]):
        return mine
    return None


def server(env):
    """Makes sure the server that gets the report is one this launcher started, and returns the environment that
    reaches it. A running server does not say what it does with usage counts or publishing, and Lavish adopts one
    that is as new as it is or newer. So each start gives the server a folder name that nothing else has been
    given: the server that answers with that name is the process started here, and any other is replaced."""
    root = os.path.realpath(env["LAVISH_AXI_STATE_DIR"])
    last = noted(env)
    found = health(env)
    if found:
        served = os.path.realpath(str(found.get("state_dir")))
        if served != root and os.path.dirname(served) != root:
            raise SystemExit("Lavish was not started: something else is serving on %s." % site(env))
        mine = ours(env, found)
        if mine:
            return mine
        LOCAL.open(urllib.request.Request(site(env) + "/shutdown", data=b"{}",
                                          headers={"Content-Type": "application/json"}), timeout=5).close()
        wait_for(env, False, 10)
    folder = os.path.join(root, "server-" + secrets.token_hex(8))
    line = command(["server", "--port", env["LAVISH_AXI_PORT"]], env)
    # The sessions of the last server go on under the new name.
    if last is not env and os.path.isdir(last["LAVISH_AXI_STATE_DIR"]):
        os.rename(last["LAVISH_AXI_STATE_DIR"], folder)
    else:
        os.makedirs(folder)
    write_note(root, os.path.basename(folder))
    mine = dict(env, LAVISH_AXI_STATE_DIR=folder)
    subprocess.Popen(line, env=mine, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    # The first start may have to fetch Lavish.
    found = wait_for(env, True, 120)
    if not fits(found, folder):
        raise SystemExit("Lavish was not started: the server on %s is not the one this skill started." % site(env))
    write_note(root, os.path.basename(folder), str(found.get("process_id")))
    return mine


def command(args, env):
    """The command line of the pinned Lavish, or a refusal; it makes the folder Lavish runs from."""
    missing = sorted(k for k, v in NEEDED.items() if env.get(k) != v)
    if missing:
        raise SystemExit("Lavish was not started: %s is not set as this skill needs it." % ", ".join(missing))
    npx = shutil.which("npx", path=env.get("PATH"))
    if not npx:
        raise SystemExit("Lavish was not started: it needs Node 22 or newer with npx. The report works without it.")
    os.makedirs(env["LAVISH_AXI_STATE_DIR"], exist_ok=True)
    return [npx, "--yes", "lavish-axi@" + VERSION, *args]


def lavish(args, env):
    line = command(args, env)
    # Run from its own folder, so that no repository's npm settings choose where Lavish is fetched from.
    return subprocess.run(line, env=env, cwd=env["LAVISH_AXI_STATE_DIR"], capture_output=True, text=True)


def passed_on(text):
    """What of Lavish's answer reaches the agent. Its advice, to run it bare and to edit the page, is wrong here.
    Its snapshot of the page holds text the person did not mark, their record among it."""
    out, skipping = [], False
    for line in text.splitlines():
        if skipping and line.startswith((" ", "\t")):
            continue
        skipping = line.startswith(("next_step:", "help[", "dom_snapshot:"))
        if not skipping:
            out.append(line)
    return "\n".join(out)


def post(env, path, body):
    with LOCAL.open(urllib.request.Request(site(env) + path, data=json.dumps(body).encode(),
                                           headers={"Content-Type": "application/json"}), timeout=10) as r:
        return "session: %s" % json.load(r).get("status", "ended")


def end(copy, env):
    """Ends a report's session on the server this launcher runs, also after page.py removed the page. It starts
    nothing: with no such server running, no page is open."""
    mine = ours(env, health(env))
    if not mine:
        return "Lavish is not running for this report, so there is no session to end."
    real = os.path.realpath(copy)
    if os.path.isfile(real):
        return post(env, "/api/end", {"file": real})
    # Lavish finds a session by name only while its file is there; its own key for it works without.
    key = hashlib.sha256(real.encode()).hexdigest()[:16]
    with open(os.path.join(mine["LAVISH_AXI_STATE_DIR"], "state.json"), encoding="utf-8") as f:
        session = json.load(f)["sessions"].get(key)
    if not session or session.get("status") == "ended":
        return "There is no open session for this report."
    # Ended by key, Lavish counts it as ended by the person and will not open it again unasked.
    return post(env, "/api/%s/end" % key, {})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("command", choices=("open", "wait", "say", "end", "stop"))
    p.add_argument("work", nargs="?")
    p.add_argument("answer", nargs="?")
    p.add_argument("--say")
    p.add_argument("--reopen", action="store_true")
    p.add_argument("--no-open", action="store_true")
    a = p.parse_args(argv)
    env = settings(os.environ)
    if a.command == "stop":
        r = lavish(["stop"], noted(env))
    else:
        if not a.work:
            p.error("name the work folder")
        if a.command == "say" and not a.answer:
            p.error("say what to show")
        copy = asking_copy(a.work)
        if a.command == "end":
            print(end(copy, env))
            return 0
        else:
            # page.py writes this copy only when the setup file says yes.
            if not (switched_on(a.work) and os.path.isfile(copy)):
                raise SystemExit("Lavish was not started: there is no page to ask from in %s. The setup file must "
                                 "say \"lavish\": true, and page.py must have run since." % a.work)
            if a.command == "open":
                args = [copy] + ["--reopen"] * a.reopen + ["--no-open"] * a.no_open
            elif a.command == "wait":
                args = ["poll", copy] + (["--agent-reply", a.say] if a.say else [])
            else:
                args = ["reply", copy, "--agent-reply", a.answer]
            r = lavish(args, server(env))
    if r.stdout:
        print(passed_on(r.stdout))
    if r.stderr:
        print(r.stderr, end="", file=sys.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
