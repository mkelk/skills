#!/usr/bin/env python3
"""Opens the report in Lavish, so that the person can mark a place and ask Claude there. The only way this skill
starts Lavish: every call goes through one pinned version with the same settings.

usage: ask.py open <work folder> [--reopen] [--no-open]   open the page in the browser
       ask.py wait <work folder> [--say "answer"]          wait for what the person sends, after showing an answer
       ask.py say <work folder> "answer"                   show an answer and do not wait
       ask.py end <work folder>                            end the session
       ask.py stop                                         stop the server
"""
import argparse, os, shutil, subprocess, sys
from page import asking_copy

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


def lavish(args, env):
    missing = sorted(k for k, v in NEEDED.items() if env.get(k) != v)
    if missing:
        raise SystemExit("Lavish was not started: %s is not set as this skill needs it." % ", ".join(missing))
    npx = shutil.which("npx", path=env.get("PATH"))
    if not npx:
        raise SystemExit("Lavish was not started: it needs Node 22 or newer with npx. The report works without it.")
    folder = env["LAVISH_AXI_STATE_DIR"]
    os.makedirs(folder, exist_ok=True)
    # Run from its own folder, so that no repository's npm settings choose where Lavish is fetched from.
    return subprocess.run([npx, "--yes", "lavish-axi@" + VERSION, *args], env=env, cwd=folder,
                          capture_output=True, text=True)


def without_advice(text):
    """Lavish tells the agent to run it bare and to edit the page. Both are wrong here, so its advice is left out."""
    out, skipping = [], False
    for line in text.splitlines():
        if skipping and line.startswith((" ", "\t")):
            continue
        skipping = line.startswith(("next_step:", "help["))
        if not skipping:
            out.append(line)
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("command", choices=("open", "wait", "say", "end", "stop"))
    p.add_argument("work", nargs="?")
    p.add_argument("answer", nargs="?")
    p.add_argument("--say")
    p.add_argument("--reopen", action="store_true")
    p.add_argument("--no-open", action="store_true")
    a = p.parse_args(argv)
    if a.command == "stop":
        args = ["stop"]
    else:
        if not a.work:
            p.error("name the work folder")
        copy = asking_copy(a.work)
        # page.py writes this copy only when the setup file says yes, and removes it when it no longer does.
        if not os.path.isfile(copy):
            raise SystemExit("Lavish was not started: there is no page to ask from in %s. The setup file must say "
                             "\"lavish\": true, and page.py must have run since." % a.work)
        if a.command == "open":
            args = [copy] + ["--reopen"] * a.reopen + ["--no-open"] * a.no_open
        elif a.command == "wait":
            args = ["poll", copy] + (["--agent-reply", a.say] if a.say else [])
        elif a.command == "say":
            if not a.answer:
                p.error("say what to show")
            args = ["reply", copy, "--agent-reply", a.answer]
        else:
            args = ["end", copy]
    r = lavish(args, settings(os.environ))
    if r.stdout:
        print(without_advice(r.stdout))
    if r.stderr:
        print(r.stderr, end="", file=sys.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
