---
name: increment-explain
description: Explain, read-only, how increments is set up in a repo: what the two files say, why, and what is still the default. Use when asked to explain increments in a repo.
---

# Increment explain

Read only. Change nothing.

1. Read `.increments/method.md` and `.increments/shared.md` from the default branch. If neither exists, say increments is not on here and what switching it on would add.
1b. Read `.increments/issues.md` too if it exists: say what the repo's issue facts are (tracker, labels, areas, parked and owner flags, claims, anything only filed through a command) and what is left at the default. Say that side findings still go to Infinitary's Backlog and reach the repo's issues only when the captain asks. If it does not exist, say issues are off here.
2. Say, in plain language for someone who has not read the files: what each section does for the person (plans, tests including the epic gate that runs after each epic's check, docs, re-documenting (the checks keep a list of docs each epic made stale, used once at the end unless `when: epic`), review including `epics: check | review | none`, with `check` the default when absent, live (as your increments crew guidance defines it: how `how:` runs a change live, and which live proofs `human gates:` leaves to a person, which a careful run asks about before its first edit), spending (who estimates a run's cost and who approves it), ports, deploys), what the repo chose, and what is left at the default.
3. Say which of its two checks apply: the port and deploy guard, and the docs-owed check; and whether Hooks in Settings is on (ask the first mate if unknown). Name the port blocks a copy gets on this computer: 4400 to 4499 unless `~/.local/state/increments/config.json` sets another `start`, and whether that range is clear of the ports the repo's own runs and their extra test servers use.
4. Name every fact the files point at elsewhere (`see <file> → <heading>`) and whether that target still exists.
5. End with what a person would change to alter each behaviour.
