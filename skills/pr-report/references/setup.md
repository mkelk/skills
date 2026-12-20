# The setup talk

Run it when a repository has no setup file, or when the person asks for `/pr-report setup`. It ends with a setup file
that a person has corrected on real changes. Say at the start that no report is made until it is saved.

## 1. Look first, ask later

Read, do not ask. Say what you found and where.

- `python3 <skill>/scripts/scan.py <repo>`: kinds of files, host address, how changes were merged, tests, generated
  files, database changes, build units, the folders fixed most, and paths with words that may mark costly code.
- `AGENTS.md`, `CLAUDE.md`, the README, contribution and review notes, pipeline files and the pull request template.
- Running the talk again: read the saved setup first (`setupfile.py where` says where it can be). Keep what the person
  wrote or corrected, and ask only about what changed in the repository.

## 2. Ask what the repository cannot show

Ask a few at a time, each with what you found and a proposal. Follow the answers.

| Question | Proposal to offer |
|---|---|
| What hurts most if it goes wrong here? | At most three areas, from the folders and words found |
| Which kinds of users see different things? | The kinds named in the code, or none |
| What may be skipped without reading? | Generated files |
| May a small change away from the sensitive areas be called fine to approve unread? | No, until three sample changes are checked |
| Is this setup yours alone or the team's? | Yours, outside the shared files |
| May a report leave this computer? | No |

## 3. Write a draft

Start from `scripts/starter.json` and change it with what you learned. `references/setup-file.md` describes every
field. Keep `"confirmed": false`. Put no person's name in it: it holds rules about the repository and nothing else.
Save the draft outside the working copy, and check it:

    python3 <skill>/scripts/setupfile.py check <draft>

## 4. Try it on three finished changes

Pick three recent finished changes, at least one of which touches a sensitive area. For each:

    python3 <skill>/scripts/facts.py --repo <repo> <number> --config <draft> --sorting --out <a temporary folder>

Show the person how each file was sorted and whether the whole change could be approved unread. Say which files were
placed in no group. Let them correct the sorting, change the draft, and run the three again until they agree.

## 5. Save it

Ask the person to confirm that the three now sort as they would. Only then set `"confirmed": true` and name the three
under `samples`. Save where they chose (`setupfile.py where <repo>` prints both places):

- **Yours alone:** `pr-report/config.json` in the git common directory. It is never committed, and every worktree of
  the repository sees it. To keep the file elsewhere, write `{"use": "<path>"}` there.
- **The team's:** `.pr-report/config.json`, committed like any other change. It takes effect for changes that start
  after it is merged.

End by telling the person, in plain words, what the report now treats as sensitive, what it may call fine to approve
unread, and how to change both.
