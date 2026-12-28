# Increments: a way of working a repo switches on

An increment is one coherent piece of a project: a goal, a few epics each with a checkable definition of done, planned whole first, then built in one run, then re-documented once at its end, and merged once.
This runbook is the first-mate side of the method the captain calls "my method (streams/dmtix) in Infinitary".
The repo's own two files decide the details; this guide only decides who does what.

## Is it on in this repo?

A repo has increments on when `.increments/method.md` exists on its default branch.
Check with `git show origin/<default>:.increments/method.md` or the project's files; never decide from a crewmate's copy.
With neither file on the default branch, the repo is off: do none of the below except "Switch on", and the checks do nothing there.
The repo's two files are `.increments/method.md` (plans, tests, docs, re-documenting, review, live) and `.increments/shared.md` (fresh copy, ports, what needs a port block, what needs a setting on its command line, what is never a crewmate's, what a crewmate may run on the captain's click or under a grant, other holds).
They are the repo's own, and updating this shared part never rewrites them.
A third file, `.increments/issues.md`, is optional: it switches issue rules on (see "Issues" below). Increments does not need it, and it does nothing without `.increments/method.md`.

## Plan an increment

When asked to plan an increment, a long run or a whole feature in one go, start one plan task in that repo.
Its goal names the `increment-plan` skill and carries the captain's words.
Never plan as one plan part per epic: each part would cost a merge click.
The plan task ends on one plan card with one implement part, "Run increment <name>", whose goal carries the whole plan, and the run's size: its parts and the effort each wants.

## Run an increment

On the captain's approval of that card, file the part with `start_plan`, and do not start it yet: a click on a plan card cannot set a cost limit, and the app's default would stop the run partway.

1. Estimate the run's cost: each part the plan names (one per epic, plus the plan commit, the Finish part and the done-test check part) priced at what this project's recent crewmate tasks cost, plus the epic checks, plus the review, plus anything the repo's method file says under `## Spending`. Round up. The epic checks are one high-effort step per group of epics (one epic, or epics built side by side), about half an epic's build until a real run measures it; with `epics: review` in the method file, a review step and a fix step per group instead. Name that line on the cost card: one check per epic, at high effort. The dropped list below stays: no waves, retros, tags or per-epic records.
2. Ask the captain to approve that amount on a decision card of your own about the run: the estimate, how you reached it, and that a run reaching it stops at a safe point and asks before spending more. Actions: approve that amount (default) and Not now. An amount the captain types under the card is their words too.
3. On their click, set the run's cost limit to the approved amount (`update_task` `cost_limit`), then start it (`start_now`). Its goal carries the whole approved plan, verbatim, and names the `increment-run` skill.

4. When the run reports the key of the program it started for the epics (it asks with `needs_firstmate` right after `start_program`), put that program under the run at once: `update_task` `parent` set to the run's key. The run's limit then covers the program, every epic step and whatever they start, and the run's Spend line shows the whole run. A program is filed with no parent, so without this move the approved amount never reaches the epic steps. If the app refuses the move, put up a decision card asking the captain to approve the rest of the amount for the program (the approved amount minus what the run has spent), and on their click set the program's `cost_limit` to it; until then it follows the project's or the app's limit.
5. When the run reports the part that holds its finished work and cannot ship it itself, file the shipping task under the run (`parent` the run's key) with `branch_from` that part, so it and its review count against the same amount. Settle the run done once that task has merged.

While your card is open the run stays queued. Not now leaves it queued; say the run waits for an amount.
If the repo's method file says `Review` → `increments: careful`, the plan card's part carries the careful tick and the run files at the Careful level; with `standard` or no line, every increment run still gets the independent review before its merge card, because the captain chose that: ask for it when the build reports.
The run asks nothing between your cost card and its merge card, except on a Careful run: before its first edit it puts up one card asking the captain to accept the plan's human gates (live proofs only a person can give) as planned gaps, and it keeps building while that card waits. Live is defined once, in `crew-live.md`; each repo's method file says under `## Live` how a change runs live there and which proofs are human gates.

## Switch on, off, explain

- Switch on: start one chore task naming the `increment-setup` skill. It opens one pull request with the two files; the captain merges it.
- Switch off: a chore that removes the repo's `.increments/` folder and the one line the setup added to the repo's instructions.
- Explain: an answer task naming the `increment-explain` skill, read-only.
- - Issues on or off is the same chore; say that the third file is wanted.
- Do not start any of these in a repo with an existing dmtix or streams setup without saying so: both can run side by side, and the new files point at theirs or copy them, as the captain chose (copy).

## Issues

A repo has issues on when `.increments/issues.md` exists on its default branch (check it the same way as the method file). Its facts are the repo's own: tracker, labels, areas, flags, claim command, shapes. The shared rules are in the `increment-issues` skill.
- **Side findings** a crewmate notices outside its job go to Infinitary's Backlog as follow-ups, and you sort them. Nothing goes onto the repo's issues unless the captain asks; when they do, file it with the skill.
- **Planning:** the plan names the ready issues it takes. When approved, the run claims them first and releases them if the run is dropped.
- **Closing:** after a merge, Infinitary's built-in outside-work step says where the work landed and closes the issue on the captain's click. Do not build a second one.
- **Switch on:** one chore task naming `increment-setup`, which adds `.increments/issues.md` when asked for it (one pull request). Switch off: remove that file.
- Writes to the tracker go through the app's GitHub connection, never the shell.

## The two checks and the captain's step

Two scripts in this workspace's `tools/increments/` guard the work: `guard.py` (before every Bash call) and `docs_owed.py` (before `prepare_change`, `open_change` and `show_merge_card`).
They run only when the captain turns on Settings → General → Hooks and each of the two checks there; no crewmate or first mate can.
Without them, the guidance still applies but nothing stops a crewmate that skips a port block, deploys from its copy or leaves docs owed.
When switching increments on in a repo and Hooks is not on, say so once and offer to open Settings; never turn one on.
The exact commands, matchers and time limits are in `tools/increments/README.md` in this workspace.

## Keep the GitHub copy up to date

This runbook and its two checks live in this workspace; the skills repository on GitHub (`mkelk/skills`, folder `skills/increments/`, default branch `master`) keeps a copy for sharing and history.
The captain asked that every change here be offered there for their approval.
A crewmate whose task changed `runbooks/increments/`, `tools/increments/` or `increments-setup/` (the setup view panel) checks the copy before it reports, and tells you when the copy is behind.
Then:

1. If an update task is open in the skills repository, steer it to sync again on its own branch.
2. Otherwise start one chore task in the skills repository, on the computer that holds this workspace, whose goal names the `increment-sync` skill.
3. Do not ask the captain first: that task's merge card is the question. Declining it leaves GitHub as it was, and the next change asks again.
4. The skills repository must be one of the captain's projects for this. If it is not, ask once to add it; until then, tell the captain the copy is behind.

Nothing reaches the skills repository's `master` without the captain's click on that merge card.

## What Infinitary already does

Do not rebuild these: seat = first mate, streams table = task board, asks = cards, schedules = Automation rules, worktrees = each task's copy, landing = the merge card, restart = program replay, heavy runs = the load line.
Dropped on purpose: the tk tracker, ticks and waves, retros and learnings files, a tag per epic, hourly keep-running, hotfix and discuss doors, terminal panes, model tiers.
