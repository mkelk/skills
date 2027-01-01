# Changelog

## 1.10.0

- Make the third reader stricter. It also follows each stated harm to its end, reading the tests and the change's commit titles, and has a new verdict, `harmless`: the code does it, but no stated harm can happen or the change means it. Like `wrong`, it leaves the point for a person, with the reason, and never drops it or lowers a line's reading. Run it on the model for normal work.

## 1.9.0

- Choose at the start whether the report includes the separate bug search: in words or `--bug-search yes|no`. Without a choice, ask once with a rough price for each for the change; an unattended run must name it. `bug_review.py choose` records it with the report.
- Add the bug search to a finished report later, on the same readings.
- Say on the page that the bug search was left out by choice. “Not completed” stays for a wanted search that did not finish. The verdict rules are unchanged.
- Always write the page when a third reader's reason is long: the prompt states the 400-character limit, and a longer reason is shortened at a word and marked.
- Give the batch reader and the disproof reader their own sections in `references/bug-review.md`, and tell each to start no helpers.
- Search for all changed names with one joined pattern, and for all possibly stale names with one search: the same results, much faster on a large change.
- Keep a place that only a large new file or a flagged checklist item requires above the reading line only while all non-cleared changed web and server lines above it, counted together, number at most 3,000, for a large new file also at most 60% of all non-cleared changed web and server lines in the change. Lines a fixed rule requires always stay.

## 1.8.0

- Take the reading line from 24% of the non-cleared changed web and server lines (at least 40), no longer all changed lines; documentation and test lines do not raise it.
- Give each bug batch reader the changed functions of its files with a margin, plus their direct callers and callees from the uses list of changed names, instead of whole files. A file counts as opened when every changed function in it was read.
- Plan no batch for a file whose changed lines the rules clear entirely, and name the riskiest batch.
- Record the model of each batch reader (`bug_review.py model`); the review cannot finish without one. The reader instructions give every batch to the strongest model the host offers.
- Refuse a missing or invalid `bug-disproof.json` (`bug_review.py disproof-check`: one check per finding, matching stamps), allow one retry, and say on the page when the disproof pass is still missing.

## 1.7.0

- Split the separate bug review into bounded batches, track each batch's opened files, and retry missed files once.
- Keep warnings the disproof reader found wrong in a folded list, with its reason.
- Keep plain properties in request, response, DTO, model and filter classes, and in Models and Dtos folders, in the reading count.
- Rank places, record a reading line and fold the remaining places without hiding rule-required lines.
- Use a fresh judgement reader, plan the check before judgement and record stage token counts when the host supplies them.
- List whole-word uses of each changed name outside the change, with source links when the name is not short or common.
- Leave the proposed cross-check out: its prototype missed the agreed hit bar. Untested refinements need a separate evaluation on new changes.

## 1.6.0

- Add a separate bug review and independent disproof pass, with likely bugs and unopened files on the report page.
- Account for changed web and server functions in every area, and name function ranges for places.
- Clear comment-only and punctuation-only lines, C# attribute lines and plain C# properties.

## 1.5.0 and earlier

The existing report keeps its reading guide, fixed verdict and ten-place cap.
