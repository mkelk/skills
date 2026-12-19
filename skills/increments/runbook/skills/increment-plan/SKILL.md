---
name: increment-plan
description: Plan a whole increment before any building, in a repo that has increments switched on (.increments/method.md). Use when asked to plan an increment, a long run, or a feature to be built in one go. Writes nothing; ends on one plan card with one run part.
---

# Increment plan

The counterpart of dmtix's `start`: scope the whole increment first, with the captain, then stop on one card.
You write nothing in the repo. The run commits the approved plan.

## 1. Read before asking

1. The repo's instructions (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`) and the docs map named by `.increments/method.md` → `## Docs`.
2. `.increments/method.md` (read it from the default branch: `git show origin/<default>:.increments/method.md`) and `.increments/shared.md`. Note: where its `## Plans` says where plans live, `## Testing` for the part tests and whole gate, `## Re-document` for when, `## Review`, `## Spending`.
3. The code the increment touches, enough to size each epic.
4. Saved knowledge and earlier plans in the plans folder, so the plan does not repeat or contradict them.

If `.increments/method.md` is missing, stop and say increments is not switched on here; offer `increment-setup`.

## 2. Ask only what the repo cannot tell

At most a few questions, as one card, in plain language for someone who has not read the code. Each with a recommended answer. Never ask what the docs or method file already say.

## 3. Draft the plan

One document, in the repo's plan form, with:

- **Goal** in the captain's own words, and **what is out**.
- **Epics**, in order. Each has a checkable **definition of done** (an observable fact, not "implemented") and **the test that proves it**.
- **Order**: which epics must follow which, which can run side by side (they must not touch the same files).
- **Tests each runs**: the method file's part tests; the whole gate runs once at the end.
- **Docs each owes**: the docs the docs map says each epic changes, re-documented once at the end of the increment unless the method file's `when:` says epic.
- **Decisions the run may meet**, each with the default the run takes. The run never stops to ask.
- **Size**: the parts the run will have (one per epic, plus the plan commit, the combine part and the check part), the effort each wants, and the review. The first mate turns this into the cost estimate it asks the captain to approve.
- **Risks**: shared things the run touches (ports, deploy, data).

The plan lives in the card's body and the part's goal; do not write a file. The run commits it.

## 4. One plan card, one part

Show one plan card. It files exactly one implement part, titled "Run increment <name>", whose goal carries the whole plan verbatim and names the `increment-run` skill. Never one part per epic: that would cost a merge click each.
State the size on the card, and that after approval the first mate estimates the run's cost from it and asks the captain to approve that amount before the run starts. Ask for no amount on the plan card: a click there cannot set the run's limit.
If the method file's `## Review` says `increments: careful`, set the part's `review` to a reason (this repo's method file asks a careful review of every increment run), so the card's careful tick is on; otherwise say it gets the independent review before its merge card.

## 5. Report

Report the card's id and nothing else you decided without the captain.
