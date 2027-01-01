# pr-report

One HTML report on a finished pull request, merge request or branch, so that a person spends less attention on it and
can still trust that it got the attention it needed.

    /pr-report 128
    /pr-report my-branch --bug-search no
    /pr-report setup
    /pr-report setup view

The report sorts every changed line into three groups: read closely, skim, and can probably be approved unread. It
asks a few questions with the answer already drafted and proven, and a fixed rule turns the answers into a verdict. Beside the verdict it shows about how many minutes the close reading takes (25 read-closely lines and 200 words of the points a minute); it is a time, not a risk score.
A separate bug search is your choice at the start: say with or without it, or pass `--bug-search yes|no`. Without a choice the report asks once and gives a rough price for each for your change; an unattended run must name it. A report made without it says so on the page, and you can add the search later on the same readings. The search is most of the price.

With it, a separate bug review gives bounded batches of changed server and web files to readers on the strongest model the host offers, each batch recording its model. A reader gets each changed function with a margin and its direct callers and callees, in parts of at most 300 lines, not whole files; a file whose changed lines the rules clear entirely gets no batch. Another reader tries to disprove its
findings, and a missing or invalid disproof file is refused and retried once; the report lists likely bugs, folds warnings it found wrong with their reasons, says when the disproof pass is still missing, and names files the reading
records did not open. The report reads git history and writes nothing to the code host.

**In pictures, with a real example: [the guide](https://mkelk.github.io/skills/skills/pr-report/guide.html)**: why it helps when
reviewing is the bottleneck, how to try it with `npx skills add mkelk/skills --skill pr-report`, and a finished
report on a real Ghost change. It is one file that opens in any browser.

## Three layers

- **The skill**: measuring, two independent guide readings, a third that checks their probable faults, a separate bug
  review and disproof pass, and the checked report page.
  The second reader seals its list (`scripts/readers.py seal`), and only handing in the first list opens it
  (`readers.py open`), so the page can say that the first list was written without seeing the second.
- **Add-ons**: GitLab and GitHub for finding and linking a change; .NET and TypeScript for naming functions. Any other
  language still works, without function names. With .NET, a new migration's generated model and the model snapshot
  can be approved unread when they described the same database in the commit that made the migration. Changed
  functions in any area are listed for web page code as well as server code; each needs a point or its own reason to skim. Places name function ranges and list uses of their changed names elsewhere. Comment-only and punctuation-only lines, C# attributes and plain C# properties are cleared, except properties in request, response, DTO, model and filter classes or Models and Dtos folders. A new code file of 200 or more added lines needs at least one point, and the report says
  when one sensitive area takes in more than half of the change's code, because a word in its pattern may be the
  product's or company's name.
- **One setup file per repository**, data only, committed as `.config/pr-report/config.json` so that the whole team
  gets the same reports. Without one there is no report: a short talk makes it, looking at the repository first and
  asking only what the code cannot show, and ends by proposing to commit it. A setup given with `--config` is used
  instead, and a private one kept on one computer is used only where the repository has none. Its `notes`, up to
  twelve short texts on what a reader of the repository should know, reach both readers before they read; they change
  no rule.

## See the setup

Ask for `/pr-report setup view` to open a read-only local explanation of the active setup. It groups the
rules into six sections, identifies the source and defaults, and shows a different working-copy setup separately.
Use `--repo <path>` for another checkout or `--config <path>` for an explicit setup. The page makes no changes and
does not offer a conversation. A report on a specific change still uses the rules from before that change unless
an override is supplied.

## Install

    npx skills add mkelk/skills --skill pr-report

Or copy or link this folder to `.claude/skills/pr-report` in a repository, or to `~/.claude/skills/pr-report`. It needs
Python 3.9 or newer and git.

## Example

`example/` holds an earlier-version report on a Ghost pull request; it does not show the separate bug review. It also holds the setup file it was made with (Ghost's license
notice is beside them). Keep the guide true to this README when either changes.

## What to know

- The report ranks places and draws a reading line at 24% of the non-cleared changed web and server lines, at least 40.
  Places past it fold under “If you have more time”; places holding lines a fixed rule requires stay above it. A place
  needed only for a large new file or a flagged checklist item stays above it while all the non-cleared changed web and
  server lines above the line, counted together, number at most 3,000 (for a large new file, also at most 60% of all
  non-cleared changed web and server lines in the change). Questions in
  the fold still need answers for the verdict, and an answer to fix something still stops approval. The check records
  the line in `judgement.json`.
- Each place lists whole-word uses of its changed names outside changed lines. Names under four characters or with more
  than 30 uses show a count only; other names link up to five uses.
- A fresh agent writes the judgement and page after `check.py plan` lists the functions and lines the check needs.
  It starts after bug disproof when the search was chosen, writes the page itself when there are no faults, and otherwise returns after the third
  reader; a new agent takes over if the host cannot resume it. Per-stage token counts are kept when available.
- For a GitLab merge request it can also read the description, review comments, approvals, pipeline result and closed
  issues, read-only, with a `read_api` key kept in Secrets (`PR_REPORT_GITLAB_KEY`), or from a saved file. Without
  either the report is made from code history alone and says so. See `references/gitlab.md`.
- Claude writes the report in plain words for someone who has not read the change: whole sentences that start with
  who does what, and each claim exactly as strong as its evidence. `references/writing.md` holds the rules, and the
  page follows them too.
- The page can show one group at a time. Click lines in points, to skim or unread under the bar, and each part shows
  only its lines in that group. Each count in the table, and each file's count, opens those lines in that part; a part
  lists its points as buttons, and one click opens a point with its code. At most 200 rows per group show in a part,
  and the page names the files that hold the rest.
- A fixed scan warns when an added line holds a key or password: common key formats, password assignments, private
  key blocks and committed `.env` files. The value is masked in `facts.json` and on the page, each hit must be in a
  point that a person decides (never `settled`), and its file is never approved unread. It is a list of patterns, not
  a replacement for a secrets scanner.
- The checklist can ask whether the change leaves docs out of date. An item with `"stale_docs": true` (the starter
  setup has one) is raised when a name the change removed or renamed, of a recognisable shape such as `snake_case` or
  `camelCase`, is still used by a docs file after the change.
- When the report has a probable fault, a third reader gets only that finding and the code and tries to prove it
  wrong (`scripts/third.py` prepares its input, it writes `third.json`; a reason over 400 characters is shortened and
  marked). It runs on the model for normal work. It asks whether the code does what the finding says and whether the
  stated harm can happen, reading the tests and the change's commit titles, and never says how serious a harm is. The
  page shows its verdict and reason beside the point. A fault it calls wrong, or harmless (no stated harm can happen,
  or the change means it), stays a point, now one only a person decides; it never drops a point or lowers a line's
  reading. Without `third.json` the page says no third reader looked. It can clear a real fault, which is why the
  question stays.
- When the page is refused, the refusal says what to write: each missing reason to skim by its exact key and what it
  is about. A reader's range that takes in no changed line costs one sentence on the page, not the page.
- A setup that no person has confirmed on sample changes never calls a whole change fine to approve unread.
- The team's setup file is read as it was before the change it judges, so a pull request cannot loosen its own
  rules.
- The page holds code excerpts. Keep it on the computer unless the setup says it may leave.

## Credits

pr-report is clearly inspired by [Infinitary](https://github.com/infinitary-labs/infinitary-apps).

## Tests

    python3 -m unittest discover -s skills/pr-report/tests

The tests that open the page need a Chromium browser and are skipped without one.

## Changes

See [CHANGELOG.md](CHANGELOG.md) for the version history.
