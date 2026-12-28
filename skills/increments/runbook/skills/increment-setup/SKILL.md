---
name: increment-setup
description: Switch increments on in a repo: detect how it tests, documents and shares resources, write .increments/method.md and .increments/shared.md (and .increments/issues.md when issues are asked for), and open one pull request that explains each fact. Safe to repeat. Use when asked to switch increments on, or to add what is missing.
---

# Increment setup

The counterpart of dmtix `bootstrap` and streams `init`. Writes two files (three when issues are asked for) and one instructions line, in one pull request. Never rewrites anything else in the repo.

## 1. Detect

- Instructions files (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`) and what they say about tests, docs, deploys.
- Docs folders and any docs map; where plans and decision records already live.
- Test commands: package scripts, `Makefile`, `pytest`, `cargo`, `go test`, CI config; which is quick (per part), which is the epic gate (the whole gate without its slow screen, picture or device steps; propose it) and which is the whole gate.
- Live: how a crewmate runs a change live here (a live test command, the dev server with real keys, a host it may use), and which live proofs only a person can give (a production run, a key on the host, a sign-in the crew lacks, real payments). The instructions, env example, testing and deploy docs usually say.
- Env example, dev-server and test ports, port settings; a test runner whose server takes a fixed port unless a setting names another (for Needs a setting); deploy commands and what must never run from a crewmate's copy.
- Only when issues are asked for: the issue tracker and its labels in use (list them from the tracker), an existing issues skill or page and what it says, and any claim command. Report labels in use that nothing describes; offer them, never drop them.
- `.tick/config.md` and `.devmeta/streams.md`: when present, the captain chose to copy their relevant sections into the new files (not point at them), so the new files stand alone. Copy only Testing, Docs, ports and never-from-a-crewmate content; leave streams' own mechanics out.

## 2. Write the files

Use these formats. Write only sections that have content; an absent section means the default.

`.increments/method.md`:

```
# Increments: method

## Plans
where: docs/thoughts/<date>-<slug>.md

## Testing
Part tests: <command a part runs>
Epic gate: <command run once after each epic's check, on everything built so far: the whole gate without its slow screen, picture or device steps>
Whole gate: <command the whole increment runs once, at the end>

## Docs
code: <path prefix>, <path prefix>
ignore: <glob>, <glob>
docs: <path prefix>, <path prefix>
Rule: <one sentence: what docs every notable change updates>

## Re-document
when: increment
At epic end:
- <step>
At increment end:
- <step>

## Review
increments: careful | standard
epics: check | review | none

## Live
how: <how a crewmate runs a change live in this repo>
human gates: <live proofs only a person can give, such as a production run, a key on the host or a sign-in>

## Spending
<what this repo adds to the run's cost estimate: heavy gates, paid services, a per-part cost>
```

`.increments/shared.md`:

```
# Increments: shared things

## Fresh copy
- <command a new copy needs once>

## Ports
settings file: .env
- `WEB_PORT` = base
- `WORKER_PORT` = base+1
(offsets are for a block of ten; companions are listed as notes)

## Needs a block
- `<regex>`

## Needs a setting
- `<regex>` needs `<NAME>`: <the repo's words to stop it with when NAME is not set>

## Never from a crewmate
- `<regex>`: <the repo's words to stop it with>

## Ask the captain first
- `<regex>`: <the repo's words to hold it with>

## Crewmates may run
- `<regex>`

## A grant may cover
- `<regex>`

## Other holds
- `<regex>`: <hold name>, <minutes> min
```

`.increments/issues.md` (only when asked for; every section optional):

```
# Increments: issues

## Tracker
where: github <owner>/<repo>
page: <the repo's own issues page for people, if any>

## Kinds
report: <report labels>
task: <task label>
optional: <label for an optional task>

## Areas
required: yes | no
labels: <area labels>

## Flags
parked: <label for a parked issue>
needs-owner: <label for an issue waiting on the owner>
taken: <label for a claimed issue>
- `<other label>`: <what it means>

## Shapes
report body: <the headings or form a report's body takes, if the repo has its own; otherwise leave the line out>
task line: - **Added:** <date> · **Source:** <who, quoted> · **Target:** <increment or unscheduled>

## Claims
take: <command, if the repo has one>
check: <command, if the repo has one>
milestone: <how a milestone is named, if one per increment>

## Only through
- `<kind>`: <the command that files it>

## Old codes
see <file> → <heading>

## When to file
<the repo's words for when the captain has asked an issue to be filed>
```

Defaults: report label `bug`, task label `task`, taken label `taken`, no areas, claim by label plus comment. Side findings never go onto issues unasked: that rule is shared and not written here.
Spending: optional. Without it the first mate still estimates each run from its parts and this project's recent task costs and asks the captain to approve the amount before the run starts; the section only adds what is particular to the repo.
Epic gate: run after each epic's check by an increment run. Without the line, the run uses the whole gate minus its slow steps and says so.
epics: what runs after each group of epics. `check` (the default when the line is absent): one fresh high-effort step reads the epic, fixes it, then runs the epic gate once. `review`: a read-only review step, then a fix step. `none`: no per-epic step; all checking stays at the end.
Review: `standard` still gets the independent review the captain chose for every increment run; `careful` adds a careful review of the build itself.
Live: this repo's facts for the runbook's one definition of live, which your increments crew guidance carries; the story quotes that definition when it explains the section. A plan names a live proof only where a change needs one, runs it the way `how:` says, and names any proof `human gates:` covers as owed; a careful run asks about those before its first edit. Write detected facts only; leave a line out rather than guess. Without the section, the crew works both out from the repo's instructions.
Docs: never list the plans folder under `docs:` (a plan is not documentation of the change); the checks also ignore it.
Ports: the settings file named must be git-ignored (the guard writes block values into the copy's file); only `NAME = base+N` bullets are read, and offsets stay below the block size (ten).
Guard patterns are regular expressions tried against each simple command, with quoted text and heredocs removed, so anchor them to the command (`^pnpm myapp deploy`); a pattern matching the empty string is ignored.
Write each pattern for the plain command only. The guard also reads a command with its wrappers taken off (settings like `X=1`, the load line, `env`, `timeout`, `nice`, `bash -c`, subshells) and a package script or binary in its usual spellings (`pnpm run x`, `npm run x`, `npx x`, a script's own command line), so `^pnpm myapp deploy` also stops `timeout 60 pnpm run myapp deploy`.
Needs a setting: for a command that is safe only with a setting on its own command line, such as a test runner whose server takes a fixed port unless `UI_PORT` names another. The guard stops it, with the repo's words, unless the command line sets each named setting to a non-empty value: in front of it (`UI_PORT=4302 npx playwright test`), through `env` or `cross-env`, or by `export UI_PORT=4302` earlier in the same call. Names joined by `and` are all needed. Neither the settings file nor an earlier call counts. A command it lets through still gets its port block when Needs a block lists it. Never write such a rule as a lookahead for the setting under Never from a crewmate: the reading with settings taken off never shows it, so that rule would also stop the form that sets it.

Ask the captain first, Crewmates may run and A grant may cover are optional, written only when the repo asks for commands a crewmate may run on the captain's yes (production reads, say). Keep every such command under Never from a crewmate too: a guard that does not read the new sections then still stops it, so the file fails closed. A command that matches a Never pattern and a pattern under Ask the captain first is held: Infinitary raises a consent card with its exact text and one click lets that one call run. Crewmates may run is a subset of those held commands that goes for every task with no card: reads only, and only when the captain chose that for the repo. A grant may cover lists the held commands the captain may allow one task to run for up to 12 hours with `guard.py grant --host <alias> --hours <n> <entry>...`, where an entry is a line's pattern text exactly as written; the grant command is always held for the captain's yes, and the command it covers must set `DEPLOY_HOST=<that host>` itself, in front of the command. Never put a command that changes production or sends mail under Crewmates may run, and put it under A grant may cover only when the captain chose that.

Any section may instead say `see <file> → <heading>` and nothing else; the checks follow that single level.

## 3. Instructions line

Add one line to the repo's instructions file: increments is on here, files in `.increments/`, runbook "increments" in Infinitary. With issues on, the repo's own issues page and skill keep working until a person removes them; the story says the page and the file must say the same.

## 4. One pull request

One pull request, Default care. Its story explains each fact: what it is, whether detected or chosen, and why, and ends with the question "Is any of this not how you want it to work?". Never merge.

## Safe to repeat

If `.increments/` already exists, read it, show what is missing or differs from detection, and offer only that, each shown first. The `Epic gate:` and `epics:` lines count as missing when absent, and are offered with the detected epic gate and the default `epics: check`; so does the `## Live` section, offered with its detected `how:` and `human gates:` lines. Never overwrite a line a person wrote. Never add `.increments/issues.md` unless issues were asked for.
