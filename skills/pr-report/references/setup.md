# The setup talk

Run it when a repository has no setup file, or when the person asks for `/pr-report setup`. It is two short asks: a few
questions about the repository, then whether one or two finished changes look rightly sorted. It ends by saving the
setup in the repository, as `.config/pr-report/config.json`, and proposing to commit it so the whole team shares it.
Say at the start that no report is made until the setup is saved.

## 1. Look first, ask later

Read, do not ask. Say what you found and where.

- `python3 <skill>/scripts/scan.py <repo>`: kinds of files, host address, how changes were merged, tests, generated
  files, database changes, build units, the folders fixed most, and paths with words that may mark costly code.
- `AGENTS.md`, `CLAUDE.md`, the README, contribution and review notes, pipeline files and the pull request template.
- Running the talk again: read the saved setup first (`setupfile.py where <repo>` says where it is and whether it is
  committed). Keep what the person wrote or corrected, and ask only about what changed in the repository.

## 2. Ask what the repository cannot show

Ask these a few at a time, in words like the ones here, each with what you found and your proposal. The person should
be able to answer at a glance: name things as they would, not by path or field name. Write every ask and the closing
summary by `references/writing.md`. Follow the answers.

| Ask | Answers to offer |
|---|---|
| What hurts most if it goes wrong here? The report looks hardest there. | Up to three areas, from the folders and words you found |
| Which kinds of users see different things? | The kinds named in the code, or no difference |
| What may be skipped without reading? | The generated files you found |
| May a report say that a small change outside those areas is fine to approve without reading it? It starts doing so once you have confirmed this setup at the end of the talk. | Yes, up to 30 changed lines of code (proposal). Or never |
| May a report ever be shown to others? A report contains pieces of your code. | "No, reports are for me only" (proposal). Or "Yes, I may share one with a colleague or upload it" |
| Do you want to click a place on the report page and ask Claude right there? It needs the free program Lavish, which is fetched the first time, and Node 22. | "No, I ask in the terminal" (proposal). Or "Yes, also on the page" |

Do not ask about the sorting of changes yet: it depends on these answers, and it gets an ask of its own in step 4.

## 3. Write a draft and check it yourself

Start from `scripts/starter.json` and change it with the answers. `references/setup-file.md` describes every field;
"never" to small changes is `"limits": {"small_logic_lines": 0}`. Keep `"confirmed": false`. Put no person's name in
it: it holds rules about the repository and nothing else. Save the draft outside the working copy, and check it:

    python3 <skill>/scripts/setupfile.py check <draft>

Then sort three recent finished changes with it, at least one of which touches a sensitive area:

    python3 <skill>/scripts/facts.py --repo <repo> <number> --config <draft> --sorting --out <a temporary folder>

Going through the files is your work, not the person's. Place every file that is in no group. Look for files marked
for an area only because of a word in their name, and for files that belong to an area and are not marked. Change the
draft and sort again until you would stand by the result.

## 4. Show one or two, and ask one question

In an ask of its own, show at most two of the changes, each with its title and one line that says what a report would
tell the person to do with it and why. Take one that touches a sensitive area and, unless the answer was "never", a
recent one that would be fine to approve unread, if there is one, because that is what confirming allows. `--sorting`
says "no" to every change while the setup is not confirmed; when that is the only reason it gives, confirming turns it
into "yes". After "never", leave out the last sentence of the example too.

> This is how your answers sort two finished changes:
> 1. **#128 Refund a late delivery**: read it closely, because 40 of its lines decide what someone gets back.
> 2. **#131 Shorten the basket text**: fine to approve unread, because it changes 6 lines of page code outside your
>    three areas.
>
> Does anything here look wrong? If not, later reports may call a small change like the second one fine to approve
> unread.

Keep file lists for when they ask. When only the person can say where something belongs, ask that too, and say what
each answer leads to.

- **Nothing looks wrong:** the setup is confirmed.
- **Something does:** correct the draft, sort the same changes again and show them again.
- **They cannot tell, or skip it:** that is a fine answer. Save the setup unconfirmed. Reports work, but never call a
  whole change fine to approve unread. Say so, and offer to ask again after their first report.

## 5. Save it in the repository, and propose the commit

Set `"confirmed": true` only when the person has seen these sortings, made with their own answers, and said that
nothing looks wrong. Name the changes they saw under `samples`. Save it as `.config/pr-report/config.json` in the
working copy: the team's setup, which everyone who reviews this repository shares. Then propose committing it, in
words like these:

> I saved the setup in the repository as `.config/pr-report/config.json`. Shall I commit it, so that everyone on the
> team gets the same reports? Reports use it for changes that start after it reaches the main branch.

Commit only on a yes, the way the repository takes changes: on a branch with a pull request where that is the
practice. Until it is merged, reports read it with `--config .config/pr-report/config.json`, as `facts.py` says.

Only when the person does not want it in the repository, for example to try the skill first or because the setup is
kept somewhere else, move it to their private fallback instead: `pr-report/config.json` in the git common directory
(`setupfile.py where <repo>` prints the path). It is never committed, and every worktree of the repository sees it. To
keep the file elsewhere, write `{"use": "<path>"}` there. A private setup is used only while the repository has none
of its own; once the team's file is committed, it comes first.

End by telling the person, in plain words, what the report now treats as sensitive, what it may call fine to approve
unread, and how to change both: a pull request that edits `.config/pr-report/config.json`, which its own report shows
as a point to settle.
