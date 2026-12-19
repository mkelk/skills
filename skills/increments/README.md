# increments: my method (streams/dmtix) in Infinitary

**How to use it: [GUIDE.md](GUIDE.md)**, step by step: [switching it on in a repository](GUIDE.md#a-switch-increments-on-in-a-repository) (new or existing), and [working in a repository that has it on](GUIDE.md#b-work-in-a-repository-that-has-increments-on) (plan, run, review, re-document, the two checks). This README explains why it is built this way and how its parts work.

My way of delivering work is **dmtix** (plan an increment with me, run it autonomously, keep durable records) with **streams** (one seat watching several increments side by side, sharing ports and deploys safely). Both are skills I run in Claude Code, configured in each repo by two files.

**increments** is a rough equivalent that lives inside Infinitary instead, where the first mate, the task board, cards, merge cards and programs already do much of what streams and ticks do by hand. It keeps what mattered and drops the rest.

## The six things I wanted

1. **Plan the whole increment first** (dmtix `start`): goal, epics with a checkable definition of done and the test proving each, order, defaults for decisions, a spending ceiling. One plan card.
2. **Run it in one go** (dmtix `go`): one build task carries the whole approved plan and runs the epics as parts, in order, with no stops between the plan card and the merge card. One pull request, one merge click.
3. **Use the repo's own test information**: the repo says which tests a part runs and which is the whole gate.
4. **Use the repo's own docs**: the repo says where its docs live and which paths are code.
5. **Re-document once, at the end of the increment** (a repo may choose per epic instead).
6. **Do not make a mess of shared resources**: ports, dev servers and deploys across parallel work.

## What lives where

| | Installed once | Each repo keeps | Switch on |
|---|---|---|---|
| dmtix | skill in `~/.claude` | `.tick/config.md` | `/dmtix bootstrap` |
| streams | skill in `~/.claude` | `.devmeta/streams.md` | `/streams init` |
| **increments** | a runbook and two checks in Infinitary | `.increments/method.md`, `.increments/shared.md` | ask the first mate to switch it on, then merge the pull request it opens |

Updating the shared part never rewrites a repo's own files. A repo is "on" exactly when `.increments/method.md` exists on its default branch.

## The shared part (this folder, kept in Infinitary; a synced copy lives in the skills repo)

- **Runbook** `runbooks/increments/`: a first-mate guide (plan as one plan task, run as one build task with the cost limit set to the approved ceiling, switch on/off/explain, keep the GitHub copy up to date), four short crew sections (plan, build, review, and one for workspace tasks that change increments itself), and five skills:
  - `increment-plan` ≈ dmtix `start`
  - `increment-run` ≈ dmtix `go` (a program: commit the plan, one part per epic, combine with the whole gate and the re-document pass, check every done-test, one pull request)
  - `increment-setup` ≈ dmtix `bootstrap` + streams `init`
  - `increment-explain` ≈ dmtix `explain`
  - `increment-sync`: update this copy in the skills repo, as one pull request on a merge card
- **Two checks** `tools/increments/`, plain Python 3, no dependencies:
  - `guard.py`: before every Bash call. Hands out a port block from one per-computer sheet, writes the copy's port settings, stops commands the repo marks "never from a crewmate" (for example `myapp deploy`), holds named single things for a time limit.
  - `docs_owed.py`: before `prepare_change`, `open_change`, `show_merge_card`. Stops a branch that moved code but no docs, unless a commit line says `Docs-none: <reason>`.
  Both read the repo's files from its **default branch**, not the crewmate's copy, so editing the copy cannot loosen them (the copy's own git refs are still the crewmate's), and both do nothing in a repo without the files.
  `test_increments.py` tests both against scratch git repositories.

### What Infinitary replaces

seat → first mate · streams table → task board · asks → cards · schedules → Automation rules · worktrees → each task's copy · landing → merge card · restart → program replay · heavy runs → the load line.
Dropped: the tk tracker, ticks and waves, retros and the learnings file, a tag per epic, hourly keep-running, the hotfix and discuss doors, terminal panes, model tiers.

## A repo's two files

`.increments/method.md`: `## Plans`, `## Testing` (`Part tests:`, `Whole gate:`), `## Docs` (`code:`, `ignore:`, `docs:`, `Rule:` lines the docs check reads), `## Re-document` (`when: epic|increment`, `At epic end:`, `At increment end:`), `## Review` (`increments: careful | standard`).

`.increments/shared.md`: `## Fresh copy`, `## Ports` (`settings file:` and `` - `WEB_PORT` = base+1 `` lines), `## Needs a block`, `## Never from a crewmate` (`` - `regex`: the repo's words ``), `## Other holds` (`` - `regex`: name, 30 min ``).

Any section may instead be one line, `see <file> → <heading>`, to point at text that already exists (for example the repo's instructions). The full formats are in `increment-setup`'s skill.

## Turning the checks on (the captain's step, once)

Infinitary runs no hook until its person turns it on. In **Settings → General → Hooks**: turn Hooks on, press **Add a hook** twice, then **Turn on** for each.

| Check | Matcher | Command | Time limit |
|---|---|---|---|
| guard | `Bash` | `python3 <workspace>/tools/increments/guard.py` | 10 s |
| docs check | `mcp__infinitary__(prepare_change\|open_change\|show_merge_card)` | `python3 <workspace>/tools/increments/docs_owed.py` | 20 s |

`<workspace>` is the personal workspace folder (`~/.config/infinitary/fleet/personal`). Use Infinitary's own Hooks list, not `~/.claude/settings.json`: that list reaches crewmates only, so my own Claude Code sessions (the streams among them) are not gated and do not take blocks from crewmates' range.

Port sheet: `~/.local/state/increments/ports.json` per computer; optional `config.json` there sets `start`, `blocks`, `size`, `ttl_hours` (default 4300, 10, 10, 12). A block is free again when its copy folder is gone, its time passed, or its crewmate's registered stop ran `guard.py release <copy>`.

## Limits, said plainly

- The guard matches regular expressions against the whole command text. A command hidden inside a script, or a pattern word inside a commit message, can slip past or false-alarm. It is a fence, not a lock; the reviewer still judges.
- A pattern is matched per simple command (split on `&&`, `;`, `|`, newline) with quoted text and heredocs removed; `bash -c "..."` is read through. A stale default branch in the copy (not yet fetched) hides a just-merged setup change.
- A block's release depends on the registered stop reaching the kept copy of `guard.py`; if it does not, the block frees itself after its time limit (12 hours) or when the copy's folder is gone.
- Both checks fail open: an internal error lets the call go and says so.
- Without Hooks on, the guidance still applies but nothing enforces it.
- Re-documenting rests on the reviewer judging whether the docs are right; the docs check only proves they moved.

## Keeping the skills-repo copy in sync

Infinitary's workspace is the working copy; `mkelk/skills` (`skills/increments/`) holds a copy for sharing and history. Every change to the runbook or checks is offered there, with no step to remember:

1. A crewmate whose task changed `runbooks/increments/` or `tools/increments/` runs, before its report, the check below against GitHub (a throwaway shallow clone; it changes nothing).
2. If the copy is behind, it says so and tells the first mate, which starts one update task in the skills repo (or steers the open one) with the `increment-sync` skill.
3. That task copies the files, runs the repo's leak-check and size-check, opens one pull request and shows the merge card. Nothing reaches `master` without that click; declining leaves the copy as it was until the next change asks again.

The skills repo must be one of Infinitary's projects for step 3. By hand:

```
python3 tools/increments/sync_to_skills_repo.py --check --github             # compare with GitHub's master: exit 0 same, 1 behind, 2 could not check
python3 tools/increments/sync_to_skills_repo.py --repo ~/git/skills          # copy into a clone
python3 tools/increments/sync_to_skills_repo.py --repo ~/git/skills --check  # exit 1 if they differ
```

The script touches only `skills/increments/` and never commits or pushes. `README.md` and `GUIDE.md` go to the top of that folder.
