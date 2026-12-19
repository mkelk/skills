---
name: increment-sync
description: Update the increments copy in the skills repository (github.com/mkelk/skills, skills/increments/) from Infinitary's personal workspace, as one pull request the captain approves on its merge card. Use when your goal asks to update or sync that copy.
---

# Increment sync

The shared increments part (the runbook and its checks) lives in Infinitary's personal workspace, `~/.config/infinitary/fleet/personal`, in `runbooks/increments/`, `tools/increments/` and `increments-setup/` (the setup view, a personal panel).
The skills repository keeps a copy in `skills/increments/` for sharing and history. It is public.
You work in a copy of the skills repository, on the computer that holds that workspace. Call the workspace `WS` below.

## 1. Check you can deliver

- `WS/tools/increments/sync_to_skills_repo.py` exists. If not, you are on the wrong computer: report it.
- `git config core.hooksPath` prints `hooks`, so the repository's pre-push leak check runs. If not, report it; never push without it.
- `python3 scripts/leak-check` runs (exit 0 or 1, not 2). Exit 2 means its deny-list is missing on this computer: report it.

## 2. Copy

1. Bring your branch up to date with the default branch, `master`.
2. Run `python3 WS/tools/increments/sync_to_skills_repo.py --repo .`. It changes only `skills/increments/`.
3. Run it again with `--check`; it must exit 0.
4. If `git status` shows no change, the copy was already current: report that, open nothing, and finish.

## 3. Read it as a stranger

Read the whole diff. It is about to be public.
It must name no private project, computer, account or person, no absolute home path, e-mail address, address or key.
If the workspace text carries one, stop and report it: it is fixed in the workspace, never only in the copy, or the next sync brings it back.

## 4. Check

Run `python3 scripts/leak-check` and `python3 scripts/size-check`. Both must exit 0.
Never add a line to `scripts/leak-allow.txt` to make the copy pass; report the hit instead.

## 5. Commit and push

The pre-push hook also checks each commit's author and committer, and refuses any e-mail address that is not a no-reply address.
The repository's own git config holds the owner's no-reply identity.
If your shell's `GIT_AUTHOR_EMAIL` or `GIT_COMMITTER_EMAIL` is a private address, that address must not reach a public repository: commit with those four `GIT_AUTHOR_*` and `GIT_COMMITTER_*` variables unset, so git uses the repository's configured identity, pass no other name, and say so in your report.
Push your branch and let the hook run. Never `--no-verify`.

## 6. One pull request, one merge card

Open one pull request against `master`. Its title says it updates the increments copy. Its story says, in plain words, what changed for a reader of the copy, and that the leak and size checks passed.
Show the merge card. Never merge it yourself.
If the captain declines, close the task; the copy stays behind until the next change asks again.

## A later change while yours is open

The first mate steers you instead of starting another task. Repeat steps 2 to 5 on the same branch: a new commit on the same pull request, then the merge card again.
