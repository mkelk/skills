---
name: increment-run
description: Run an approved increment plan in one go, in a repo with increments switched on. Use when your goal carries an approved increment plan. Builds each epic in order, tests with the repo's own gate, re-documents once at the end, checks every done-test, ships one pull request.
---

# Increment run

The counterpart of dmtix's `go`. Your goal carries the approved plan; it outranks any later idea of yours. You stop for nothing between the plan card and the merge card: take the plan's default for every decision and record it.

## Before the first edit

1. Read `.increments/method.md` and `.increments/shared.md` from the default branch, the repo's instructions and the docs the method file names.
2. Run the shared file's `## Fresh copy` commands once if the copy has not had them.
3. Note the part tests, the whole gate, `Re-document` `when:` and its increment-end steps. Captain's choice for this setup: re-document once, at the end of the increment (`when: increment`); a repo may set `epic` in its own file, and then each epic part also re-documents.

## Shape (a program)

If `start_program` is available, run the epics as a program; otherwise do the same steps yourself, one after another, in your own task. A part starts at the default branch plus what `from` names, so the plan is committed by the first part and every later part builds on it. The script template:

```js
// args: {name, planText, planPath, groups:[[epic,...],...], partTests, gate, redocWhen}
// epic: {id, title, done, test}; each group's epics run side by side, groups run in order.
await phase("plan");
await task("Commit this plan as " + args.planPath + " with the commit message 'docs: plan " + args.name +
  "', changing nothing else:\n\n" + args.planText, { label: "Commit the plan", intelligence: "low" });
let prev = ["Commit the plan"];
const results = [];
for (const group of args.groups) {
  await phase("epics " + group.map(e => e.id).join(", "));
  const from = prev.length === 1 ? prev[0] : prev;
  const done = await Promise.all(group.map(e => task(
    "Build epic: " + e.title + "\nDone when: " + e.done + "\nProve with: " + e.test +
    "\nRun the part tests (" + args.partTests + "), not the whole suite." +
    (args.redocWhen === "epic" ? "\nRe-document this epic per the method file." : "\nDo not re-document yet.") +
    "\nTake the plan's default for any decision and record each.",
    { label: "Epic " + e.id + ": " + e.title, from, intelligence: "medium",
      schema: { type: "object", required: ["done", "tests", "decisions"],
        properties: { done: { type: "boolean" }, tests: { type: "string" }, docs: { type: "string" }, decisions: { type: "string" } } } })));
  const labels = group.filter((e, i) => done[i]).map(e => "Epic " + e.id + ": " + e.title);
  results.push(...done);
  prev = labels.length ? labels : prev;   // a dropped epic leaves the chain where it was
}
const combine = await task(
  "Combine: run the whole gate (" + args.gate + ") once and fix what it finds. " +
  (args.redocWhen === "increment" ? "Re-document the increment once per the method file (docs map, increment-end steps). " : "") +
  "Run the method file's increment-end steps and mark the plan done.",
  { label: "Combine and re-document", from: prev.length === 1 ? prev[0] : prev, intelligence: "high" });
const check = await task(
  "Challenge the result against every done-test: " + JSON.stringify(args.groups.flat().map(e => e.done)) +
  ". Show each passing with output; fix or report what does not. Report the decisions taken.",
  { label: "Check against the done-tests", from: "Combine and re-document", intelligence: "high",
    schema: { type: "object", required: ["allDone", "failures"], properties: { allDone: { type: "boolean" }, failures: { type: "string" } } } });
return { branch: "Check against the done-tests", results, check };
```

Size `bound` as epics plus three. Ask the captain on a card first only when the bound is large.
Parts open no pull request. If an epic is not done, the combine part says so and the check part decides whether the increment can still ship; never hide it.

## Ship

When the program ends you hear its result: report the check part's key as the branch, with the pull request story below, so the first mate ships one pull request from it (ship it yourself only if your tools let you). The story lists each epic, its done-test and how it was shown, the decisions taken with their defaults, the docs changed, and the cost. It names no task keys.
Before the pull request: the docs check (`docs_owed.py`) must pass or a commit carries `Docs-none: <reason>`, the reason on that same line. The check counts only committed docs, so commit the re-document pass first.
Every increment run gets the independent review before the merge card; do not skip it. Careful when method.md `increments: careful`.
Never merge; the merge card is the captain's.

## Rules

- A command listed under `## Never from a crewmate` is not run; say so instead.
- A command listed under `## Needs a setting` runs only with that setting in front of it; when the guard stops it for that, run it again with the setting, as its words say.
- A command that needs a port block is stopped once by the guard check and handed a block; that stop is not a refusal, so run the same command again. Register its release with the `infinitary-stops-axi add` line it prints.
- Never touch other increments' or streams' files, ports or docs beyond what the plan names.
