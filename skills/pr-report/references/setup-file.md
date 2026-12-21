# Every field of a setup file

One JSON object, committed in the repository as `.config/pr-report/config.json`. It holds data only. An unknown
field, a missing needed field or a broken pattern stops the run with a message that names it. Patterns are Python
regular expressions; path patterns are searched, so anchor them with `^` where that matters.

| Field | Needed | What it holds |
|---|---|---|
| `format` | yes | `1` |
| `name` | yes | Short repository name. It names the work folder and the saved answers |
| `host` | yes | `gitlab`, `github` or `git` (no numbers and no web links) |
| `web_url` | with a host | The repository's web address |
| `add_ons` | yes | Languages whose function names are recognised: `csharp`, `typescript`; `dotnet` also follows project references and reads database migrations |
| `path_groups` | yes | Pairs of group and path pattern. The first that matches wins |
| `sensitive` | yes | Up to three areas where a mistake costs most |
| `database` | | Path pattern of database changes |
| `settings` | | Path pattern of settings, secrets and pipeline files |
| `user_types` | | Kinds of users who see different things; the columns of the proof table |
| `programs` | | `{"folder": "name"}`: deployed programs, for repositories without the `dotnet` add-on |
| `checklist` | yes | Questions asked when a change matches |
| `pipeline_notes` | | `{"when_group", "path", "text"}`: a note shown when a file matches |
| `fix_words` | | Pattern of commit titles that are corrections, to find files fixed often |
| `limits` | | `small_logic_lines` (30; `0` means that no whole change is ever called fine to approve unread), `behaviour_high_lines` (200), `history_days` (365), `history_max_files` (25) |
| `translation_source` | | The language code of the source translation file (`en`) |
| `report_may_leave` | | Whether a report may be uploaded or sent (`false`) |
| `notes` | | Up to twelve texts of at most 500 characters: what a reader of this repository should know that the code does not show, such as where its mistakes tend to hide. Both readers get them first in `candidates.md`. They change no rule |
| `confirmed` | yes | `true` only after a person was shown how one or two finished changes are sorted and said that nothing looks wrong |
| `samples` | | The changes they were shown |

## Path groups

`instructions`, `generated`, `translations`, `assets`, `docs`, `tests`, `styles`, `build`, `migration`, `frontend`,
`backend`, `other`.

The group decides how a line may be judged: a proof rule, a close look or a skim. A file that matches no group is
listed in the report, and the whole change is then not called fine to approve unread.

## A sensitive area

    {"id": "money", "name": "payments and prices", "paths": "(checkout|invoice|price)",
     "content": "(refund|currency)", "measure": "lines", "high_from": 20, "lasting": true,
     "tip": "Changed code that decides what someone pays."}

- `id`: the word the report shows for the area, as the label on the risk chart and in sentences such as "13 changed
  lines in access code", so take the one short word a reader knows `name` by. Two to sixteen small letters or dashes,
  not one of `reach`, `behaviour`, `undo`, `proof`, `newness`, `database`, `settings`.
- `paths` marks files; `content` also marks a code file whose changed lines match.
- `measure`: `lines` raises the level with the number of changed lines, `high` from `high_from`. `checks` is for areas
  such as access: `high` when a condition in the area was removed or changed.
- `lasting`: what goes wrong here remains after the change is rolled back.

## A checklist item

    {"id": "stock", "title": "Stock counts", "question": "Can an item be sold that is not there?",
     "paths": "(stock|inventory)"}

`id`, `title` and `question` are needed. What makes it apply:

- `content`: changed lines that match. With `paths` too, only in files that match, unless `content_anywhere` is true.
- `paths` with `path_is_enough`: a matching file counts even when no line matches `content`.
- `removed`: lines taken out that match. The first item with `removed` also defines what counts as a removed
  condition, so give it the words that guard things in this repository's languages.
- `stale_docs`: set to `true`, the item is raised by a fixed rule, not by `content` or `paths`: when a name the change
  removed or renamed is gone from every code file and a docs file still uses it. `candidates.md` lists the names and
  the docs lines.
- `groups`: only files of these path groups.
- `tests`: the item looks at test files too, and a hit keeps a small change from being approved unread. `added` is the
  pattern for added lines when it differs from `content`.
