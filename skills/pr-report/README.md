# pr-report

One HTML report on a finished pull request, merge request or branch, so that a person spends less attention on it and
can still trust that it got the attention it needed.

    /pr-report 128
    /pr-report my-branch
    /pr-report setup

The report sorts every changed line into three groups: read closely, skim, and can probably be approved unread. It
asks a few questions with the answer already drafted and proven, and a fixed rule turns the answers into a verdict.
It reads git history only and writes nothing to the code host.

**In pictures, with a real example: [the guide](https://mkelk.github.io/skills/skills/pr-report/guide.html)**: why it helps when
reviewing is the bottleneck, how to try it with `npx skills add mkelk/skills --skill pr-report`, and a finished
report on a real Ghost change. It is one file that opens in any browser.

## Asking from the page

With `"lavish": true` in the setup file, the report can also be opened in
[Lavish](https://github.com/kunchenguid/lavish-axi): mark a place, ask Claude, and the open page updates with your
answers kept. It is off unless the setup file switches it on. It runs one pinned version on this computer only, with
usage counts off and publishing blocked, and needs Node 22 or newer.

## Three layers

- **The skill**: measuring, two independent readings, a check that refuses anything that does not hold, and the page.
- **Add-ons**: GitLab and GitHub for finding and linking a change; .NET and TypeScript for naming functions. Any other
  language still works, without function names.
- **One setup file per repository**, data only, committed as `.config/pr-report/config.json` so that the whole team
  gets the same reports. Without one there is no report: a short talk makes it, looking at the repository first and
  asking only what the code cannot show, and ends by proposing to commit it. A setup given with `--config` is used
  instead, and a private one kept on one computer is used only where the repository has none.

## Install

    npx skills add mkelk/skills --skill pr-report

Or copy or link this folder to `.claude/skills/pr-report` in a repository, or to `~/.claude/skills/pr-report`. It needs
Python 3.9 or newer and git.

## Example

`example/` holds a finished report on a Ghost pull request and the setup file it was made with (Ghost's license
notice is beside them). Keep the guide true to this README when either changes.

## What to know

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
- A setup that no person has confirmed on sample changes never calls a whole change fine to approve unread.
- The team's setup file is read as it was before the change it judges, so a pull request cannot loosen its own
  rules.
- The page holds code excerpts. Keep it on the computer unless the setup says it may leave.

## Credits

pr-report is clearly inspired by [Infinitary](https://github.com/infinitary-labs/infinitary-apps) and the
[lavish-axi](https://github.com/kunchenguid/lavish-axi) skill.

## Tests

    python3 -m unittest discover -s skills/pr-report/tests

The tests that open the page need a Chromium browser and are skipped without one. The test that tries to publish
needs Lavish's pinned version in npm's cache (run `ask.py` once) and is skipped without it.
