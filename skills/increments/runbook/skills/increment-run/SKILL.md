---
name: increment-run
description: Run an approved increment plan in one go, in a repo with increments switched on. Use when your goal carries an approved increment plan. Builds each epic in order, tests with the repo's own gate, checks each epic as it lands, re-documents once at the end, checks every done-test, ships one pull request.
---

# Increment run

The counterpart of dmtix's `go`. Your goal carries the approved plan; it outranks any later idea of yours. You stop for nothing between the plan card and the merge card: take the plan's default for every decision and record it. A Careful run's one card about its human gates (step 4 below) does not stop it either.

## Before the first edit

1. Read `.increments/method.md` and `.increments/shared.md` from the default branch, the repo's instructions and the docs the method file names.
2. Run the shared file's `## Fresh copy` commands once if the copy has not had them.
2b. If the plan names issues taken, claim each first through the `increment-issues` skill before any epic starts, with the claim comment it gives for a run (its last line is the run marker); one already taken is skipped and said in the story. If the run is dropped, release the claims.
3. Note the part tests, the epic gate, the whole gate, the `## Review` → `epics:` line (default `check`), `Re-document` `when:` and its increment-end steps. Captain's choice for this setup: re-document once, at the end of the increment (`when: increment`); a repo may set `epic` in its own file, and then each epic part also re-documents.
4. On a Careful run (method file `increments: careful`, or your task is Careful): before the first edit, record the validation plan from the plan's live proofs as your increments crew guidance on live says. Each live proof the crew can run is a required check; each human gate gets a planned gap, and one card asks the captain about them all. Start the epics without waiting for that card: the captain's answer counts at whatever version the run has reached. A file read, text search or a unit test verifies a done item; it is never a live pass.

## Shape (a program)

If `start_program` is available, run the epics as a program; otherwise do the same steps yourself, one after another, in your own task. A part starts at the default branch plus what `from` names, so the plan is committed by the first part and every later part builds on it.
Right after `start_program` answers, report once with `needs_firstmate`: put program `<key>` under this run task, as the increments guide says, so the approved amount covers it. Then end the turn; the program's result wakes you.

After each group of epics (one epic, or epics built side by side), and before the next group starts, the run adds one check step. Which one comes from the method file's `## Review` → `epics:` line: `check` (the default: one step, described here), `review` (two steps, below) or `none` (no step: all checking stays at the end, as before this change).

The script template with `epics: check`:

```js
// args: {name, planText, planPath, groups:[[epic,...],...], partTests, epicGate, gate, redocWhen}
// epic: {id, title, done, test, focus}; each group's epics run side by side, groups run in order.
await phase("plan");
await task("Commit this plan as " + args.planPath + " with the commit message 'docs: plan " + args.name +
  "', changing nothing else:\n\n" + args.planText, { label: "Commit the plan", intelligence: "low" });
let prev = ["Commit the plan"];
const results = [], checks = [], handForward = [];
for (const group of args.groups) {
  const ids = group.map(e => e.id).join(", ");
  await phase("epics " + ids);
  const from = prev.length === 1 ? prev[0] : prev;
  const done = await Promise.all(group.map(e => task(
    "Build epic: " + e.title + "\nDone when: " + e.done + "\nProve with: " + e.test +
    "\nRun the part tests (" + args.partTests + "), not the whole suite." +
    (args.redocWhen === "epic" ? "\nRe-document this epic per the method file." : "\nDo not re-document yet.") +
    (handForward.length ? "\nHand-forward notes from the earlier checks (keep them):\n- " + handForward.join("\n- ") : "") +
    "\nTake the plan's default for any decision and record each.",
    { label: "Epic " + e.id + ": " + e.title, from, intelligence: "medium",
      schema: { type: "object", required: ["done", "tests", "decisions"],
        properties: { done: { type: "boolean" }, tests: { type: "string" }, docs: { type: "string" }, decisions: { type: "string" } } } })));
  const labels = group.filter((e, i) => done[i]).map(e => "Epic " + e.id + ": " + e.title);
  results.push(...done);
  if (!labels.length) continue;            // nothing built: no check, the chain stays where it was
  const label = "Check after epics " + ids;
  const c = await task(
    "Check this group of epics. Read only this group's change since the previous check, against each epic's done-test, the plan and the epic's check focus (" +
    JSON.stringify(group.map(e => ({ id: e.id, done: e.done, focus: e.focus || "light" }))) +
    "); read hardest where it meets the earlier epics. An epic whose focus is 'light' is words, looks or docs only: read it for its done-test and its docs alone." +
    "\nFix what blocks (a done-test not met, a seam defect, a failing test) with small fixes. Record bigger problems as open; do not fix them." +
    "\nThen run the epic test line once on everything built so far (" + args.epicGate + ") and fix what fails. Read first, fix, then run the tests once: never run them twice." +
    "\nList under docsOwed the docs this group made out of date; do not update them unless the method file says when: epic." +
    "\nList under handForward what later epics must keep (workarounds, renamed seams, decisions).",
    { label, from: labels.length === 1 ? labels[0] : labels, intelligence: "high",
      schema: { type: "object", required: ["verdict", "fixed", "open", "tests", "docsOwed", "handForward"],
        properties: { verdict: { enum: ["clear", "fixed", "open"] }, fixed: { type: "string" }, open: { type: "string" },
          tests: { type: "string" }, docsOwed: { type: "string" }, handForward: { type: "string" } } } });
  checks.push({ group: ids, ...c });
  if (c.handForward) handForward.push(c.handForward);
  prev = [label];                           // the next group starts from the last check step
}
const fin = await task(
  "Finish: run the slow part of the whole gate once (" + args.gate + "): screens, pictures, devices; the epic test line already ran after each epic. " +
  (args.redocWhen === "increment"
    ? "Re-document the increment once per the method file (docs map, increment-end steps), from the docsOwed lists of the checks: " + JSON.stringify(checks.map(c => c.docsOwed)) + ". "
    : "Check each epic's own docs against the method file. ") +
  "Run the method file's increment-end steps and mark the plan done. Fix what the gate finds.",
  { label: "Finish", from: prev.length === 1 ? prev[0] : prev, intelligence: "high" });
const check = await task(
  "Challenge the result against every done-test: " + JSON.stringify(args.groups.flat().map(e => e.done)) +
  ". Also read every epic check's result: " + JSON.stringify(checks) + ". Show each done-test passing with output; fix or report what does not, and name every open finding. Report the decisions taken.",
  { label: "Check against the done-tests", from: "Finish", intelligence: "high",
    schema: { type: "object", required: ["allDone", "failures"], properties: { allDone: { type: "boolean" }, failures: { type: "string" } } } });
return { branch: "Check against the done-tests", results, checks, check };
```

With `epics: review` each group gets two steps instead of one `check` step, both labelled after the group: first a read-only review step (`intelligence: "high"`, `from` the group's labels, so a group of two or more brings their work together first; its only commits are that bringing together) with result `verdict`, `findings` (each with severity, file and line), `docsOwed`, `handForward`; then a fix step `from` the review, that fixes every blocking finding, runs the epic test line once and fixes what fails, with the same result shape as the check above. The next group starts `from` the fix step.
With `epics: none`, drop the check step, the `docsOwed` and `handForward` parts and run the old shape: one combine step runs the whole gate once, re-documents (unless `when: epic`) and runs the increment-end steps, then the done-test check.

The epic test line is the method file's `Epic gate:` under `## Testing`. If it has none, use the whole gate without its slow screen, picture or device steps and say so in the story.

Size `bound` as epics plus groups plus three (`check`), or epics plus twice the groups plus three (`review`); epics plus three with `none`. Ask the captain on a card first only when the bound is large.
Parts open no pull request. A check never stops the run: what it cannot fix is `open`, and the done-test check and the pull request story name it. If an epic is not done, the Finish step says so and the check part decides whether the increment can still ship; never hide it.
The dropped list stays dropped: no waves, retros, tags or per-epic records.

## Ship

When the program ends you hear its result: report the check part's key as the branch, with the pull request story below, so the first mate ships one pull request from it (ship it yourself only if your tools let you). The shipping task the first mate files goes under this run, so it and its review count against the approved amount. The story lists each epic, its done-test and how it was verified, each live proof and how it ran, each human gate still owed, one line per epic check (its verdict, what it fixed, what it left open), the decisions taken with their defaults, the docs changed, and the cost. It names no task keys.
Before the pull request: the docs check (`docs_owed.py`) must pass or a commit carries `Docs-none: <reason>`, the reason on that same line. The check counts only committed docs, so commit the re-document pass first.
Every increment run gets the independent review before the merge card; do not skip it. Careful when method.md `increments: careful`.
Open findings and put-off choices stay in the story and go to Infinitary's Backlog as follow-ups; they become issues only if the captain asks. Closing the named issues after the merge is Infinitary's own step, not yours.
Never merge; the merge card is the captain's.

## Rules

- A command listed under `## Never from a crewmate` is not run; say so instead. If the repo also lists it under `## Ask the captain first`, the guard holds it and Infinitary raises a consent card with the exact command: wait for the captain's click, and never retry it another way if they say no.
- A command listed under `## Needs a setting` runs only with that setting in front of it; when the guard stops it for that, run it again with the setting, as its words say.
- A command that needs a port block is stopped once by the guard check and handed a block; that stop is not a refusal, so run the same command again. Register its release with the `infinitary-stops-axi add` line it prints.
- Never touch other increments' or streams' files, ports or docs beyond what the plan names.
