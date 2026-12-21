---
name: increment-issues
description: File, look up, claim, release and close issues in a repo that has .increments/issues.md on its default branch. Use when an increment plan names issues, when an increment run claims or closes them, or when the captain asks for something to go onto the repo's issues.
---

# Increment issues

The third increments file, `.increments/issues.md`, holds one repo's facts about its issue list; this skill holds the rules every repo shares.
A repo has issues on when that file exists on its default branch (`git show origin/<default>:.increments/issues.md`). Without it, do none of this.
Write to the tracker only through the app's GitHub connection, never the shell, so each write is recorded and follows the captain's consent rules. Without that connection, say so and stop.

## Where a side finding goes

A crewmate that notices a problem outside its own job files it as a follow-up in Infinitary's Backlog (`file_followup`); the first mate sorts it. It never writes the repo's issues on its own.
A finding goes onto the repo's issues only when the captain asks, in their own words or on a card. The first mate then files it with this skill.
A repo's `## When to file` section may add what to do when the captain has asked; it never turns unasked filing on.

## The shared rules

1. **Two kinds.** A report is something seen; a task is something decided. Use the repo's labels for each (`## Kinds`).
2. **Look first.** Search open and closed issues for the same thing. Add new evidence to an existing issue instead of filing twice.
3. **A report follows the repo's own shape.** If `## Shapes` has a `report body:` line, use exactly what it says. Without one, use five headings: What I saw, Where, How to see it again, What I expected, Not checked.
4. **A task's title starts with a short code in brackets** (`[abc]` when the repo uses codes) and its body ends with one line: `Added: <date> · Source: <who, quoted> · Target: <increment or unscheduled>` (the repo's `## Shapes` may change the line with `task line:`, and the report's body with `report body:`).
5. **An optional task names the trigger** that would make it real work, and carries the repo's optional label.
6. **Areas.** If `## Areas` says `required: yes`, give one or more of its labels.
7. **Claim before work.** Add the repo's taken label and a comment naming the increment. A claim that fails because the issue is already taken stops that issue, not the run. If `## Claims` gives a command, use it through the repo's own instructions instead of by hand; an increment run claims as "An increment run's claim" below says.
8. **Release** a claim when the work is dropped: remove the taken label and comment why.
9. **Close with where it landed:** `Landed in <increment> at <merge>`, then close. Infinitary's built-in outside-work step does this after the merge on the captain's click; do not close an issue yourself before then.
10. **No secrets and no personal details.** One thing per issue.
11. **Parked and owner flags.** `## Flags` names the repo's parked label (never planned while set) and its needs-the-owner label. Never plan or claim a parked issue.
12. **Only through.** A kind listed under `## Only through` is filed with the command named there, never by hand.

A section missing from the file takes the default: report label `bug`, task label `task`, no areas, a report of the five headings in rule 3, a `[abc]` title, claim by label plus comment.

## An increment run's claim

A repo's own check may read claims and fail one it does not know. It recognises a run by a marker, so a run's claim comment is this, and nothing after it:

```
**Taken** by `<increment>`, <YYYY-MM-DD>, Infinitary increment run.

<!-- infinitary-run: <run id> -->
```

- **The marker is the comment's last line**, on a line of its own, typed with the real `<!--` and `-->` characters. Text after it, a signature included, makes the check miss it.
- **Run id:** the part of the run task's branch name after its last `/`; the same id on every issue the run claims. Never a task key.
- **Increment and run id** hold only letters, digits, dots, underscores and dashes. A name with a space in it cannot be read, and the issue then looks like the owner's own.
- **Claim by hand, also where `## Claims` gives a `take:` command**, unless that command can end its comment with the marker. Then do the command's other work yourself: read the issue first and skip it if it is taken, add the taken label, and set the milestone if `## Claims` names one.
- If `## Claims` words the claim line differently, keep the repo's words; the marker still comes last.

## Find ready issues

Ready means open, a task, not taken, not parked and not waiting on the owner. List them for the areas an increment touches, newest target first, and name the numbers.

## In an increment

- **Plan:** read the ready list for the areas the increment touches; the plan names the issues it takes, each with its number, and what is left out.
- **Run:** the run's first step claims the named issues, each with the run's claim comment above. Anything the run cannot do stays claimed only until the run ends: a dropped run releases its claims.
- **Leftovers:** a finding or a put-off choice from the run goes in the pull request story and, as a follow-up, to the Backlog. It becomes an issue only when the captain asks.
