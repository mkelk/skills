# Using increments: a step-by-step guide

Increments is a way of working in Infinitary, a desktop app where an assistant (the *first mate*) runs a crew of coding agents for you.
You plan a whole piece of work with the first mate first. The crew then builds it in one go, and you approve one pull request at the end.
Each repository decides its own details (how it tests, where its docs live, what must never run from an agent) in two small files.

This guide is the how-to. The [README](README.md) explains why it is built this way and how its parts work.
For the whole method on one page with diagrams, open [the explainer](https://mkelk.github.io/skills/skills/increments/explainer.html) in any browser.

- [Words used here](#words-used-here)
- [Before you start: once](#before-you-start-once)
- [A. Switch increments on in a repository](#a-switch-increments-on-in-a-repository) (a brand-new one, or one that never used it)
- [B. Work in a repository that has increments on](#b-work-in-a-repository-that-has-increments-on)
- [C. Change increments itself](#c-change-increments-itself)
- [What to say to the first mate](#what-to-say-to-the-first-mate)

## Words used here

- **First mate**: Infinitary's assistant. You talk to it; it starts work and brings you questions.
- **Crewmate**: an agent doing one task in its own copy of the repository.
- **Card**: a question or a result Infinitary shows you. You answer with a click or a reply.
- **Merge card**: the card that asks you to merge a pull request. Nothing merges without your click.
- **Increment**: one coherent piece of work: a goal and a few *epics*, each with a definition of done you can check.
- **Default branch**: the repository's main line (`main` or `master`). Increments reads a repository's two files only from there.
- **Live**: the change runs for real: in the real runtime, talking to the real services it uses (the model, mail, the tracker, the task runner, the host), on this machine or a host. Mocked tests, recorded answers, stand-in services, fixtures, a file read and a text search are not live.
- **Verified**: a done item shown met by evidence named beside it: a test, a screenshot someone looked at, a read of the words, a review pass. A test or a read verifies; it is never a *live proof*.

## Before you start: once

Do this on the computer where Infinitary's first mate lives; Infinitary sends the checks to its other computers itself.

1. **Put the runbook in Infinitary.**
   Infinitary keeps your own runbooks and scripts in its personal workspace, `~/.config/infinitary/fleet/personal`.
   This folder on GitHub is a copy of what goes there. If the workspace does not have it yet, copy it in:

   ```sh
   WS=~/.config/infinitary/fleet/personal
   git clone --depth 1 https://github.com/mkelk/skills.git /tmp/skills
   mkdir -p "$WS/runbooks/increments" "$WS/tools/increments" "$WS/increments-setup"
   cp -R /tmp/skills/skills/increments/runbook/. "$WS/runbooks/increments/"
   cp -R /tmp/skills/skills/increments/tools/. "$WS/tools/increments/"
   cp /tmp/skills/skills/increments/README.md /tmp/skills/skills/increments/GUIDE.md /tmp/skills/skills/increments/explainer.html "$WS/tools/increments/"
   cp -R /tmp/skills/skills/increments/panel/. "$WS/increments-setup/"
   ```

   Infinitary turns a new personal runbook on the next time it reads the workspace.
   Check it under **Settings → Runbooks → Yours**: "Increments" should be there and on.
   The last copy line adds the setup view, a personal panel called "Increments setup". It stays off the side rail: open command search and type "Show increments setup". It reads each project from the folder Infinitary keeps it in, as listed in the personal workspace's `records/project-folders.json`; a project not listed is read from the most recently fetched clone of its repository (under `~/git` and a few other usual folders). It names the folder it read, reads the port sheet, and tests a typed command with `guard.py`.

2. **Turn on the two checks** (recommended).
   In **Settings → General → Hooks**: turn Hooks on, press **Add a hook** twice, fill in each line of the table in the README's "Turning the checks on", then press **Turn on** for each.
   Without them the crew still follows the method, but nothing stops a crewmate that skips a port block, deploys from its copy or leaves docs behind.

## A. Switch increments on in a repository

This is the same for a brand-new repository and for an older one that never used increments.

1. **Make it a project in Infinitary**, if it is not one yet.
   It needs a default branch on its host, because increments reads its two files from there.
   A brand-new repository needs at least one commit. A test command and a README or docs folder help, but are not required.
2. **Ask the first mate:** "Switch increments on in *project*."
   It starts one small setup task.
3. **The setup looks at the repository and writes down what it finds:**
   - how tests run: a quick command each part of the work runs, and the whole gate that runs once at the end;
   - where docs live, which paths are code, and what every notable change must update;
   - ports and dev servers, what a fresh copy needs once, and commands that must never run from a crewmate's copy (a deploy, say);
   - live: how the crew can run a change live here, and which live proofs only a person can give.

   If the repository already uses dmtix or streams, the setup copies their test, docs, port and deploy rules into the new files, so the two methods can run side by side.
   In a brand-new repository there is little to find, so most sections are left out. A section left out means the default (see the table in step 6).
4. **It opens one pull request** with two files in a `.increments/` folder and one line in the repository's instructions file:
   - `.increments/method.md`: how this repository plans, tests, documents, re-documents and reviews, and how a change runs live there.
   - `.increments/shared.md`: what a fresh copy needs, which ports it uses, what needs its own ports, what a crewmate must never run, other things only one may use at a time.

   The pull request explains every line: what it is, whether it was found or chosen, and why. It ends by asking whether anything is not how you want it.
5. **Answer on the merge card.** Reply with anything to change, or merge it.
   Increments is on in the repository from the moment `.increments/method.md` is on its default branch.
6. **Check what it chose** (optional): ask the first mate to "explain increments in *project*".
   You get a read-only summary of what the repository chose and what is still the default:

   | When a section is left out | The default |
   |---|---|
   | Plans | plans go where the repository's instructions keep them |
   | Testing | the crew uses the repository's instructions to pick tests |
   | Docs | the docs check stays quiet |
   | Re-document | once, at the end of the increment |
   | Review | `standard`: one independent review before every merge card |
   | Review → `epics:` | `check`: one check step after each epic or group of epics |
   | Testing → `Epic gate:` | the whole gate without its slow screen, picture or device steps |
   | Live | the crew works out from the repository's instructions how to run a change live and which proofs only a person can give |
   | Spending | the first mate estimates each run and asks you to approve the amount before it starts |
   | the whole `shared.md` | the guard stays quiet: no port blocks, nothing blocked |

Running the setup again is safe. It offers only what is missing or differs from what it finds, and never overwrites a line a person wrote.

To switch increments off, ask the first mate. One pull request removes the `.increments/` folder and the instructions line.

## B. Work in a repository that has increments on

### 1. Ask for a plan

Tell the first mate: "Plan an increment in *project*: *what you want*." "A long run" or "build this in one go" work too.
A crewmate reads the repository's instructions, its two files, the code and earlier plans.
It asks you at most a few questions, on one card, each with a recommended answer.
Then it shows you **one plan card** with:

- the goal in your words, and what is left out;
- the epics in order, each with a definition of done you can check, the test that proves it and a one-line check focus (what its check reads hardest);
- which epics can be built side by side;
- the quick tests each epic runs, the epic test line that runs after each epic's check, and the slow steps that run once at the end;
- the docs each epic owes;
- the decisions the run may meet, each with the answer it will take, because the run never stops to ask;
- the run's size: its parts and the review;
- the risks to shared things: ports, deploys, data.

Nothing is written to the repository yet.

### 2. Approve the plan

Reply on the plan card to change anything. Approve it when it is right.
Approving files one task, "Run increment *name*", that carries the whole plan.
The first mate then estimates the run's cost and asks you to approve that amount on a card of its own. Your click sets the run's spending limit and starts the run; until then it waits. The approved amount covers every step of the run: the epic steps, the checks, shipping and the review included, because the first mate moves them under the run.

### 3. The run: nothing for you to do

The run builds the whole increment without stopping between the plan card and the merge card:

1. It commits the plan to the repository's plans folder.
2. It builds the epics in order, side by side where the plan allows, running each epic's quick tests.
3. After each epic (or each group built side by side), before the next starts, one check step runs. A fresh crewmate at high effort reads that epic's change against its definition of done, the plan and the epic's check focus, fixes what blocks, then runs the epic test line once on everything built so far. It passes notes forward to later epics and lists the docs its epic made out of date. A check never stops the run: what it cannot fix is named in the pull request.
4. It finishes: the slow screen, picture or device steps run once, and the docs are brought up to date once, from the checks' lists.
5. It checks the result against every definition of done and reads every epic check's result.

When it meets a decision, it takes the plan's answer and records it. An epic that is not done is reported, never hidden.

### 4. The review

Before you see the result, a second crewmate reviews it on every increment run. It looks for:

- code whose docs did not move, judged by the repository's docs map;
- a test gate the builder did not show passing;
- a definition of done not shown passing;
- a decision the run took that the plan did not list;
- an open finding from an epic check that the pull request does not name.

Each epic was already read by its own check, so this review reads everything but spends its depth where epics meet and on what the checks left open.

If the repository's method file says `increments: careful`, the build also gets the careful review. The plan card shows it as the part's careful tick.
Every plan names the live proofs it needs, and which of them are human gates: proofs only you can give, such as a production run or a sign-in. On a careful run, before its first edit, the run asks you once, on one card, to accept the human gates as known gaps, and keeps building while you decide. A test, a screenshot or a read can verify a done item; it is never a live proof.

### 5. Merge

You get one pull request and one merge card.
Its description lists each epic, how its definition of done was shown, what each epic's check fixed and left open, the decisions taken, the docs changed and the cost.
Merge it, or reply with what to fix.

### 6. Re-documenting

By default the docs are brought up to date once, at the end of the increment (the finish step of the run), following the repository's docs map: which paths are code, which are docs, and the rule for what a change must update.
A repository that wants each epic to update its own docs sets `when: epic` in its method file; the checks then also check each epic's docs. Otherwise each check only keeps a list of the docs its epic made out of date, and the one docs pass uses those lists.
A repository that wants no per-epic step sets `epics: none` under `## Review`; `epics: review` makes each check two steps, a read-only review and then a fix step.

### 7. The two checks

When Hooks is on, two small scripts watch the crew in every repository with increments on:

- **The port and deploy guard** runs before every shell command a crewmate runs.
  It gives each copy its own block of ports, so work running side by side does not collide, and writes them into the copy's settings file.
  If a later step replaces that file (a fresh copy copying the main checkout's settings, say), the guard writes the block's lines back before the next command that needs them.
  Blocks come from 4400 to 4499 on each computer, clear of the extra test servers a UI run in the 3900s or 4000s opens 100, 200 and 300 ports higher.
  It stops a command the repository marks "never from a crewmate", such as a deploy.
  A repository may let a few of those wait for your yes instead: the guard holds the command, Infinitary shows its exact text on a card, and your click lets that one call run.
  It may also let read-only ones go for every task, and let you allow one task to run a named list, against one server, for up to 12 hours; making that grant is itself a command held for your click, and it ends on its own or when the task closes.
  It stops a command the repository says "needs a setting" when the command line does not set it, such as a test run with no `UI_PORT=…` in front, whose test server would otherwise take the main checkout's port; the same run with the setting in front goes on to get its port block.
  It sees through what wraps a command: a deploy run through the load line, `timeout`, `env`, `bash -c "…"`, a subshell or another spelling of the same package script is stopped as well.
  It holds a named single thing, such as a shared test database, for one copy at a time, for a time limit.
  A crewmate stopped for a port block runs the command again and gets its block; the stop says so in its first words, so the crewmate retries instead of reporting itself blocked.
- **The docs check** runs before a change is prepared for a pull request.
  It stops a branch that changed code but committed no docs, unless a commit line says `Docs-none:` with a reason on that same line.
  Docs edited but not yet committed do not count, because the pull request carries only commits.

Both read the repository's files from its default branch, so a crewmate cannot loosen them in its own copy.
Both stay quiet in a repository without increments, and both let work go if they fail themselves.
They are a fence, not a lock: the reviewer still judges.

### 8. Change what the repository chose

Change `.increments/method.md` or `.increments/shared.md` through an ordinary pull request, or ask the first mate to.
A change applies once it is merged into the default branch.
The formats are in the [increment-setup skill](runbook/skills/increment-setup/SKILL.md).

### 9. Issues (optional third file)

Ask the first mate to switch issues on with increments in *project*. The setup adds `.increments/issues.md` (the tracker, labels, areas, flags and claim rules of that repository) in one pull request.
Once it is merged, a plan names the ready issues it takes and the run claims them first.
Side findings a crewmate notices outside its job go to Infinitary's Backlog, not onto the repository's issues, unless you ask.
After a merge, Infinitary's own step says where the work landed and closes the issue on your click.

## C. Change increments itself

The runbook, the two checks and the setup view panel live in Infinitary's personal workspace; this folder is a copy of them.
To change them, ask the first mate. A crewmate makes the change in the workspace.
When a change there leaves this copy behind, the crewmate says so and the first mate starts one update task in this repository.
That task copies the files over, runs this repository's leak and size checks, opens one pull request, and asks you on a merge card.
Nothing reaches this repository's default branch without that click. If you decline, the copy stays as it was until the next change asks again.

Changing one repository's own two files never needs this.

## What to say to the first mate

| You want | Say |
|---|---|
| increments in a repository | "Switch increments on in *project*." |
| to know what a repository chose | "Explain increments in *project*." |
| a new piece of work | "Plan an increment in *project*: *what you want*." |
| to start the approved plan | approve the plan card |
| to stop using it in a repository | "Switch increments off in *project*." |
| to change the method itself | "Change the increments runbook: *what*." |
