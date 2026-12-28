# increments: my method (streams/dmtix) in Infinitary

**How to use it: [GUIDE.md](GUIDE.md)**, step by step: [switching it on in a repository](GUIDE.md#a-switch-increments-on-in-a-repository) (new or existing), and [working in a repository that has it on](GUIDE.md#b-work-in-a-repository-that-has-increments-on) (plan, run, review, re-document, the two checks). This README explains why it is built this way and how its parts work.

**In pictures: [the explainer](https://mkelk.github.io/skills/skills/increments/explainer.html)**, the whole method on one page with diagrams and an annotated example of a repository's two files, in plain words. It is one file with no scripts and nothing loaded from the network, so it opens in any browser.

My way of delivering work is **dmtix** (plan an increment with me, run it autonomously, keep durable records) with **streams** (one seat watching several increments side by side, sharing ports and deploys safely). Both are skills I run in Claude Code, configured in each repo by two files.

**increments** is a rough equivalent that lives inside Infinitary instead, where the first mate, the task board, cards, merge cards and programs already do much of what streams and ticks do by hand. It keeps what mattered and drops the rest.

## The six things I wanted

1. **Plan the whole increment first** (dmtix `start`): goal, epics with a checkable definition of done and the test proving each, order, defaults for decisions, the run's size, which the first mate turns into a cost estimate you approve before the run starts. One plan card.
2. **Run it in one go** (dmtix `go`): one build task carries the whole approved plan and runs the epics as parts, in order, with no stops between the plan card and the merge card. After each epic (or group built side by side) one check step reads that epic, fixes what blocks and runs the epic test line once on everything built so far, so checking grows with the number of epics, not with the size of the whole increment. One pull request, one merge click.
3. **Use the repo's own test information**: the repo says which tests a part runs and which is the whole gate.
4. **Use the repo's own docs**: the repo says where its docs live and which paths are code.
5. **Re-document once, at the end of the increment** (a repo may choose per epic instead), from the list of stale docs each epic check keeps.
6. **Do not make a mess of shared resources**: ports, dev servers and deploys across parallel work.

## What lives where

| | Installed once | Each repo keeps | Switch on |
|---|---|---|---|
| dmtix | skill in `~/.claude` | `.tick/config.md` | `/dmtix bootstrap` |
| streams | skill in `~/.claude` | `.devmeta/streams.md` | `/streams init` |
| **increments** | a runbook and two checks in Infinitary | `.increments/method.md`, `.increments/shared.md` | ask the first mate to switch it on, then merge the pull request it opens |

Updating the shared part never rewrites a repo's own files. A repo is "on" exactly when `.increments/method.md` exists on its default branch.

## The shared part (this folder, kept in Infinitary; a synced copy lives in the skills repo)

- **Runbook** `runbooks/increments/`: a first-mate guide (plan as one plan task, run as one build task whose cost limit is the estimate the captain approved on the first mate's card and covers every step it starts, the epic steps, checks, shipping and review included, switch on/off/explain, keep the GitHub copy up to date), four short crew sections (plan, build, review, and one for workspace tasks that change increments itself), and five skills:
  - `increment-plan` ≈ dmtix `start`
  - `increment-run` ≈ dmtix `go` (a program: commit the plan, one part per epic, one check step after each epic or group, a Finish step with the slow gate steps and the re-document pass, check every done-test, one pull request)
  - `increment-setup` ≈ dmtix `bootstrap` + streams `init`
  - `increment-explain` ≈ dmtix `explain`
  - `increment-sync`: update this copy in the skills repo, as one pull request on a merge card
- **Explainer** `explainer.html`: the method on one page for someone new to it, drawn from this README and the guide. Keep it true to them when either changes. Its example `method.md` and `shared.md`, for a made-up shop, follow `increment-setup`'s formats; `test_increments.py` checks that the guard and the docs check read them as the page says.
- **Two checks** `tools/increments/`, plain Python 3, no dependencies:
  - `guard.py`: before every Bash call. Hands out a port block from one per-computer sheet, writes the copy's port settings (and writes them back when a later step replaced that file), stops commands the repo marks "never from a crewmate" (for example `myapp deploy`) and commands the repo says need a setting when their command line lacks it (for example `npx playwright test` with no `UI_PORT=…` in front), holds named single things for a time limit. A repo may let some "never" commands wait for the captain's yes instead of stopping (`## Ask the captain first`), let some go for every task (`## Crewmates may run`), and let the captain grant a named list to one task for up to 12 hours (`## A grant may cover`, `guard.py grant`); see "Asks and grants" below.
  - `docs_owed.py`: before `prepare_change`, `open_change`, `show_merge_card`. Stops a branch that moved code but committed no docs, unless a commit line says `Docs-none: <reason>` with the reason on that same line. Docs edited but not committed do not count, because the pull request carries only commits.
  Both read the repo's files from its **default branch**, not the crewmate's copy, so editing the copy cannot loosen them (the copy's own git refs are still the crewmate's), and both do nothing in a repo without the files.
  `test_increments.py` tests both against scratch git repositories. It passes both here and in the skills repo's copy (`python3 skills/increments/tools/test_increments.py`); run here, one of its tests builds that copy in a scratch folder and runs the whole file there, because the skills repo runs no checks of its own.

- **Setup view** `increments-setup/` (copied to `panel/` in the skills repo): a personal panel with one command in command search, "Show increments setup". For a project it shows, from the checkout's default branch, which of the 12 sections the repo set and which are left at the default, this computer's port blocks, and a box that tests a typed command against the repo's rules. It reads only: nothing is run, no block is taken (it asks `guard.py explain`), and a fetch happens only when its button is pressed.

### What Infinitary replaces

seat → first mate · streams table → task board · asks → cards · schedules → Automation rules · worktrees → each task's copy · landing → merge card · restart → program replay · heavy runs → the load line.
Dropped: the tk tracker, ticks and waves, retros and the learnings file, a tag per epic, hourly keep-running, the hotfix and discuss doors, terminal panes, model tiers.

## A third, optional file: issues

`.increments/issues.md` switches shared issue rules on in a repo (the `increment-issues` skill): its tracker, kinds and labels, areas, parked and owner flags, claim command, task-line shape, anything filed only through a command, old codes. The shared rules (two kinds, look first, the five report headings, claim before work, release, "Landed in" on close, no secrets) live once in the runbook. Side findings a crewmate notices go to Infinitary's Backlog for the first mate to sort and reach a repo's issues only when the captain asks. An approved plan names the ready issues it takes, the run claims them first (its claim comment ends with the line `<!-- infinitary-run: <run id> -->`, so a repo's own claim check can tell a run's claim), and Infinitary's own outside-work step closes them after the merge.

## A repo's two files

`.increments/method.md`: `## Plans`, `## Testing` (`Part tests:`, `Epic gate:`, `Whole gate:`), `## Docs` (`code:`, `ignore:`, `docs:`, `Rule:` lines the docs check reads), `## Re-document` (`when: epic|increment`, `At epic end:`, `At increment end:`), `## Review` (`increments: careful | standard`, `epics: check | review | none`), `## Live` (`how:`, `human gates:`: how the crew runs a change live and which live proofs only a person can give; the one definition of live is in the runbook's `crew-live.md`), `## Spending` (optional, prose).

`.increments/shared.md`: `## Fresh copy`, `## Ports` (`settings file:` and `` - `WEB_PORT` = base+1 `` lines), `## Needs a block`, `## Needs a setting` (`` - `regex` needs `UI_PORT`: the repo's words ``), `## Never from a crewmate` (`` - `regex`: the repo's words ``), `## Ask the captain first`, `## Crewmates may run` and `## A grant may cover` (all optional, the same line shape, see below), `## Other holds` (`` - `regex`: name, 30 min ``).

Any section may instead be one line, `see <file> → <heading>`, to point at text that already exists (for example the repo's instructions). The full formats are in `increment-setup`'s skill.

## Asks and grants

A repo that wants a crewmate to run a few of its "never" commands, with the captain's yes, adds sections to `.increments/shared.md`. The command stays under `## Never from a crewmate`, so a guard that does not read the new sections still stops it: the repo's file fails closed. Order of the checks for a command: a stop under Never (no match under Ask) wins over everything; a stop for a missing setting comes next; only then is the command held, let go, or let go under a grant.

- `## Ask the captain first`: a command that matches a Never pattern and a pattern here is held. The guard exits 0 and answers `permissionDecision: ask` with the repo's words (the line under Ask, else the line under Never) and the consent-card flow; Infinitary raises a card with the exact command, and the captain's yes lets that one call run. Where a grant could cover it, the words carry the exact `guard.py grant` line. A command with any one match under Never and none here is stopped, whatever else is in the call.
- `## Crewmates may run`: a held command that also matches a line here goes for every task, with no card. Use it for reads only.
- `## A grant may cover`: the held commands a grant may name. An entry is the line's pattern text exactly as written between the backticks. `python3 guard.py grant --host <alias> --hours <n> <entry>...` records a grant for this copy and this conversation (`CLAUDE_CODE_SESSION_ID`) in `~/.local/state/increments/grants.json`, under the sheet's lock, after checking each entry is on the default branch's list, the host is a plain alias and the end is no more than 12 hours away. A held command then goes while a live grant for its copy and conversation names an entry matching it and the command itself sets `DEPLOY_HOST=<the grant's host>` right in front of it, or after `env`; an `export` or an earlier `DEPLOY_HOST=…;` line, a value from a variable, `sudo` and an `env` option the guard does not read all leave the command held, because only a setting in front of the command reaches it for sure.
- The grant command is always held for the captain's yes, in every repo, and the guard stops any other command that names `grants.json`. A grant ends at its end time, when `guard.py release <copy>` runs (a crewmate's registered stop at task end), or when its copy's folder is gone; making another grant for the same copy and conversation replaces the first. If the hook's `session_id` is not the shell's `CLAUDE_CODE_SESSION_ID`, a grant binds to the copy alone and the words say so.
- `guard.py explain <folder> <command>` reports `ask`, `standing` (Crewmates may run) and `granted` (a live grant for that folder, and for `CLAUDE_CODE_SESSION_ID` when it is set) besides its other answers.
- A fence, not a lock, like the rest: a crewmate who copies `guard.py` under another name, runs code that writes the file without naming it, or builds the file's name out of pieces is not seen. The grant check is meant to stop mistakes and to keep the captain's click in the loop for ordinary work, not to contain a crewmate set on getting around it; a command held by an ask still gets its port block and holds before the card, so a command in two lists is stopped once for its block first. An internal error in the check lets a command go, as everywhere in this guard, except that a command already held for a yes stays held. The captain presses Turn on again in Settings, General, Hooks after this guard changes, because a changed hook keeps running its old kept copy until then.

## Turning the checks on (the captain's step, once)

Infinitary runs no hook until its person turns it on. In **Settings → General → Hooks**: turn Hooks on, press **Add a hook** twice, then **Turn on** for each.

| Check | Matcher | Command | Time limit |
|---|---|---|---|
| guard | `Bash` | `python3 <workspace>/tools/increments/guard.py` | 10 s |
| docs check | `mcp__infinitary__(prepare_change\|open_change\|show_merge_card)` | `python3 <workspace>/tools/increments/docs_owed.py` | 20 s |

`<workspace>` is the personal workspace folder (`~/.config/infinitary/fleet/personal`). Use Infinitary's own Hooks list, not `~/.claude/settings.json`: that list reaches crewmates only, so my own Claude Code sessions (the streams among them) are not gated and do not take blocks from crewmates' range.

Port sheet: `~/.local/state/increments/ports.json` per computer; optional `config.json` there sets `start`, `blocks`, `size`, `ttl_hours` (default 4400, 10, 10, 12).
The default range, 4400 to 4499, stays clear of what other runs on the computer listen on. A UI run on port P can also open helper servers on P+100, P+200 and P+300 (an analytics double, a second app server, a metrics server, say). Streams anywhere in 3900 to 4099 therefore reach at most 4399, and a block's own extra servers land on 4500 to 4799. A computer whose other work uses 4400 to 4799 sets its own `start`.
A block is free again when its copy folder is gone, its time passed, or its crewmate's registered stop ran `guard.py release <copy>`.

## Limits, said plainly

- The guard matches regular expressions against each simple command (split on `&&`, `;`, `|`, newline and subshell parentheses, with each command substitution read as a command of its own), with quoted text and heredoc bodies removed, so a pattern word inside a commit message does not match.
- It reads a command through what wraps it, so a pattern written for the plain command (`^pnpm myapp deploy`) also catches its wrapped forms: leading settings (`X=1`), the load line (`infinitary-load-axi run … --`), `env`, `timeout`, `nice`, `nohup`, `time`, `sudo`, `xargs`, `bash -c "…"`, `eval`, a heredoc fed to a shell, subshells and `$(…)`. A package script called another way (`pnpm run x`, `pnpm -s x`, `npm run x`, `yarn x`) is also read as `pnpm x`; a package binary (`npx x`, `pnpm exec x`, `node_modules/.bin/x`) as `x` and `pnpm exec x`; a script's own command line (`npx tsx scripts/myapp.ts deploy` for `"myapp": "tsx scripts/myapp.ts"`) as the script; and a script called by name, also through `--filter` or from its package folder, as its own command line. Scripts come from `package.json` on the default branch and in the copy; both only add readings.
- Each reading keeps the settings in force for it, which is what `## Needs a setting` checks: `X=1` in front of the command or of what wraps it, `env` and `cross-env X=1` (`env -i` and `-u` take them away), and `export X=1` earlier in the same call. A pattern sees one reading at a time, and the reading with the settings taken off never shows them, so a rule that needs a setting is written there, not as a lookahead under `## Never from a crewmate`. A setting counts only when it is non-empty and on the command line: neither the settings file nor an earlier call's `export` counts, and a bare `X=1;` counts only once exported. The check leans open: an `export` inside a subshell or a pipeline still counts for the commands after it.
- A command substitution stays inside its word, so `UI_PORT=$(cat port) cmd` is one command that sets `UI_PORT`.
- A command hidden inside a script file or a program (`python3 -c`), held in a shell variable, or piped into a shell as text can still slip past. It is a fence, not a lock; the reviewer still judges.
- A block's lines are checked, and written back if lost or changed, only when the copy runs another command that needs a block; a command not listed there runs with whatever the settings file holds.
- The stop that hands out a block opens by saying the same command is allowed next time, because Infinitary adds its own "do not work around it, or report that it is blocked" lines under every hook stop.
- A stale default branch in the copy (not yet fetched) hides a just-merged setup change.
- A block's release depends on the registered stop reaching the kept copy of `guard.py`; if it does not, the block frees itself after its time limit (12 hours) or when the copy's folder is gone.
- Both checks fail open: an internal error lets the call go and says so.
- Without Hooks on, the guidance still applies but nothing enforces it.
- Re-documenting rests on the reviewer judging whether the docs are right; the docs check only proves they moved.

## Keeping the skills-repo copy in sync

Infinitary's workspace is the working copy; `mkelk/skills` (`skills/increments/`) holds a copy for sharing and history. Every change to the runbook or checks is offered there, with no step to remember:

1. A crewmate whose task changed `runbooks/increments/`, `tools/increments/` or `increments-setup/` runs, before its report, the check below against GitHub (a throwaway shallow clone; it changes nothing).
2. If the copy is behind, it says so and tells the first mate, which starts one update task in the skills repo (or steers the open one) with the `increment-sync` skill.
3. That task copies the files, runs the repo's leak-check and size-check, opens one pull request and shows the merge card. Nothing reaches `master` without that click; declining leaves the copy as it was until the next change asks again.

The skills repo must be one of Infinitary's projects for step 3. By hand, with `<skills-clone>` standing for the folder of your local clone of the skills repo:

```
python3 tools/increments/sync_to_skills_repo.py --check --github                # compare with GitHub's master: exit 0 same, 1 behind, 2 could not check
python3 tools/increments/sync_to_skills_repo.py --repo <skills-clone>           # copy into a clone
python3 tools/increments/sync_to_skills_repo.py --repo <skills-clone> --check   # exit 1 if they differ
```

The script reads the workspace two folders above itself; `--workspace <folder>` names another one. It refuses (exit 2) a folder without `runbooks/increments/`, `tools/increments/` and `increments-setup/`, so the skills repo's own copy of the script, which has no workspace above it, cannot mistake the whole copy for stale files and delete it. Run there, the tests lay the copy out as a scratch workspace and name it with `--workspace`.

The script touches only `skills/increments/` and never commits or pushes. `README.md`, `GUIDE.md` and `explainer.html` go to the top of that folder. The panel's `manifest.json` is copied without its `origin` entry, the app's own note of which task last built the panel.
