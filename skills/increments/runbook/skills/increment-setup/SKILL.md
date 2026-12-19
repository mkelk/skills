---
name: increment-setup
description: Switch increments on in a repo: detect how it tests, documents and shares resources, write .increments/method.md and .increments/shared.md, and open one pull request that explains each fact. Safe to repeat. Use when asked to switch increments on, or to add what is missing.
---

# Increment setup

The counterpart of dmtix `bootstrap` and streams `init`. Writes two files and one instructions line, in one pull request. Never rewrites anything else in the repo.

## 1. Detect

- Instructions files (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`) and what they say about tests, docs, deploys.
- Docs folders and any docs map; where plans and decision records already live.
- Test commands: package scripts, `Makefile`, `pytest`, `cargo`, `go test`, CI config; which is quick (per part) and which is the whole gate.
- Env example, dev-server and test ports, port settings; deploy commands and what must never run from a crewmate's copy.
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
Whole gate: <command the whole increment runs once>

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

## Never from a crewmate
- `<regex>`: <the repo's words to stop it with>

## Other holds
- `<regex>`: <hold name>, <minutes> min
```

Review: `standard` still gets the independent review the captain chose for every increment run; `careful` adds a careful review of the build itself.
Docs: never list the plans folder under `docs:` (a plan is not documentation of the change); the checks also ignore it.
Ports: the settings file named must be git-ignored (the guard writes block values into the copy's file); only `NAME = base+N` bullets are read, and offsets stay below the block size (ten).
Guard patterns apply per simple command, with quoted text and heredocs removed, so anchor them to the command (`^pnpm myapp deploy`); a pattern matching the empty string is ignored.

Any section may instead say `see <file> → <heading>` and nothing else; the checks follow that single level.
Guard patterns are regular expressions matched against the whole shell command.

## 3. Instructions line

Add one line to the repo's instructions file: increments is on here, files in `.increments/`, runbook "increments" in Infinitary.

## 4. One pull request

One pull request, Default care. Its story explains each fact: what it is, whether detected or chosen, and why, and ends with the question "Is any of this not how you want it to work?". Never merge.

## Safe to repeat

If `.increments/` already exists, read it, show what is missing or differs from detection, and offer only that, each shown first. Never overwrite a line a person wrote.
