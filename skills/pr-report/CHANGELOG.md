# Changelog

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
