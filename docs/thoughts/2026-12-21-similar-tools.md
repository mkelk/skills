# Skills and tools that resemble pr-report

A comparison made on 21 December 2026 from public sources: the instruction files of 11 skills on GitHub (the longest
read in part), the listing of one more, search summaries of one plugin, and the documents of 10 products. Nothing was
installed or run. A company's own description of its tool is its own claim, and "not found" below means not found in
what was read, not that the tool lacks it.

The result: many tools do parts of what pr-report does. None lets the person answer a few questions and then gives the
verdict by a fixed rule.

## The closest tools

| Tool | What it does | How it differs |
|---|---|---|
| Reflektor (skill) | One local page per branch: files sorted into must read, skim and skip, with a reason; request flows; fixed checks for keys and risky database changes. Each hit of those checks must appear in the report. | Made mainly for the author. The AI sets every level, and nothing turns the person's answers into a verdict. |
| Cursor review canvas (skill) | HTML walk-through of a pull request: core files open, routine ones folded, moved code in its own colour, long code outlined in plain words. | No verdict. |
| html-pr-review, html-code-review (skills) | A reviewer's map of where the risk is and what to read first. | Describe; no answers, no rule. |
| Paperclip's pr-report (skill) | A maintainer's deep review of a large contribution, ending in merge, redesign, keep pieces or research. | Same name and install folder, so the two replace each other if both are installed. |
| Warp pr-walkthrough, review-order (skills) | Maps and a reading order. | Say themselves that they give no findings or verdict. |
| github-review-pr (skill) | Seven agents in parallel, then a fresh agent that tries to disprove each finding and scores "is it real" and "does it matter" separately. A rule the pull request itself adds does not count. | Posts comments on GitHub. |
| Anthropic code-review (plugin) | Several agents; posts findings scored 80 of 100 or higher. | Posts to GitHub. |
| pr-human-guide (skill) | A checklist of seven areas in the pull request description, one of them out-of-date docs. A ticked box survives a re-run only while its lines are unchanged. | A checklist, no verdict. |
| Miro PR Radar, Claude Approvals, Unblocked, CodeRabbit, Devin Review, gitStream, PR-Agent, Meta RADAR, Vercel | Risk rules, review scores, effort estimates, auto-approval behind fixed gates. | Hosted or in-house; they decide or score, they do not ask the person. |

## What others confirm in pr-report's design

- Rules read from before the change, so a change cannot loosen the rules that judge it: Unblocked, Claude Approvals,
  github-review-pr.
- The AI may raise attention but never lower it: Miro, Vercel.
- An old reading does not count for a new version: Miro.
- Answers kept only while their lines are unchanged: pr-human-guide.
- Moved code shown as moved: Cursor, Devin Review.

## Four ideas that were new

| Idea | From | Decision |
|---|---|---|
| Warn when changed lines hold a key or password, with the value masked | Reflektor | Built: `scripts/keys.py` and the checks in `facts.py` and `check.py`. |
| Ask whether the change leaves docs out of date | pr-human-guide | Built: the `stale_docs` checklist item and `stale_docs` in the facts. |
| A third reader that tries to prove each probable fault wrong. It may mark a fault but never hide it or lower a line's reading; a fault it calls wrong becomes a decision place with its reason. | github-review-pr | Built: `scripts/third.py`, the `third.json` check in `check.py` and the note on the page. The ten-request test did not count false alarms, so its rate is still unknown; the third reader is built so that it can only mark a fault, never hide it. |
| A reading time for the close reading, shown beside the verdict. A time, not a risk score. | Reflektor, gitStream | Later, after the same test. |

Left out: Cursor's plain-words outlines of long code, because an earlier choice left out code shown as a summary.

## What was built

**Key warning.** `keys.py` holds fixed patterns: common key formats (AWS, GitHub, GitLab, Slack, Stripe, Google),
password and secret assignments with a literal value, a password inside an address, private key blocks and every value
in a committed `.env` file (not its example or template). References such as `os.environ[...]` and stand-ins such as
`changeme` are not hits. Only added lines are warned about. `facts.json` keeps the kind and a mask, never the value;
a key format with a public prefix shows that prefix, a password shows nothing but its length. The same masking
applies to every code line the page shows, including removed lines and context. A hit's lines must be in a point
(`check.py` refuses the page otherwise), the point cannot be `settled`, and the file is never approved unread. The
scan is a pattern list: it can miss a secret in an unusual shape and flag a harmless one.

**Out-of-date docs.** `facts.py` collects names in removed lines of code files that have a recognisable shape
(snake_case, kebab-case, camelCase, PascalCase or a `--flag`), keeps those no code file has after the change, and
lists the docs files that still use them. A checklist item with `"stale_docs": true`, which the starter setup now has,
raises that list as a question. Plain words are not searched for, so the check is a prompt to look and does not prove
the docs right.

## Not changed

The example report in `skills/pr-report/example/` was made from a real change before these two ideas and is kept as it
was; neither idea fires on it.
