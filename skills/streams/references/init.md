## Purpose

Set a repository up for streams once: write the project file `.devmeta/streams.md` with the
facts the other doors read, and create `coord/` in git's common directory. A project with no
file still works (every fact has a detected default); this door is for writing down what
detection gets wrong or cannot know.

Arguments: `init [--force]`. Run it in the repository's main checkout, on the trunk.

The file is committed and read by the seat only. Every section is optional, and the door
writes only the sections that have content:

| Section | What goes in it | Read by |
|---|---|---|
| `## Project` | `trunk: <branch>`, `worktree root: <dir>` | every door, through `coord.py config` |
| `## Resources` | what one stream holds alone: a port block, a database schema, a queue, a host | `cut`, `status` |
| `## At cut` | the commands that make a fresh worktree runnable | `cut`, after the worktree exists |
| `## At landing` | the checks run on the merged tree | `land` |
| `## Heavy runs` | the runs too heavy for two at once (a browser test tier, say): how to see one running (a `pgrep` pattern), and the project's rules for them; `references/recipes/` has worked ones to point at | `status`, `land` |
| `## Standing rules`, `## Seams`, `## At hotfix` | prose: rules pasted into a brief, files two branches both edit and how each resolves, a hotfix's verify and hand-off | `cut`, `land`, `hotfix` |
| `## Scout` | prose: the project's own checks for the hourly scout (a job queue, a report box); seat-only, so never pasted into a brief | `keep-running`, through `references/scout.md` |

Only the first four are written by this door (`## Project`, `## Resources`, `## At cut`, `## At landing`); add the prose sections by hand when the project
has something to say in them.

`coord.py` below means `python3 <skill dir>/scripts/coord.py`. `coord.py config --get <fact>`
prints one bare value (`trunk`, `worktree --slug <s>`, `at-cut`, `heavy-runs`, …) for a command line:
`at-landing` prints commands only (nothing when the checks live in `.tick/config.md`), and `trunk`
fails when nothing names or detects one. `config` reads the main checkout's file from any worktree.
Section bodies are plain lines; a body that is one code fence is read as the lines inside it.

## Step 1 — Is there a file already?

`coord.py config`. It prints `project file:` with a path when one exists. If it does, stop and
show the human what it says: this door does not replace a file unless the human says
`--force`, and then it replaces the whole file (keep anything by hand that the flags below do
not cover, such as `## Standing rules` or `## Seams`).

## Step 2 — Detect

Read, do not ask, for these. Say what was found and from where.

- **Trunk.** `coord.py config` prints it with its source: origin's `HEAD`, else a local `main`
  or `master`, else the current branch. A source of "the current branch" is a guess; confirm
  it with the human. **When the main checkout is on a branch other than the detected trunk,
  ask which is the trunk** (a trial or workshop branch kept apart from `main`, say), and write
  the answer with `--trunk`: detection would name `main`, and every cut from the trunk, sync
  and landing would then go to the branch the human meant to leave alone.
- **Package manager**, from the lockfile at the top:

  | Lockfile | At cut |
  |---|---|
  | `pnpm-lock.yaml` | `pnpm install --frozen-lockfile` |
  | `package-lock.json` | `npm ci` |
  | `yarn.lock` | `yarn install --frozen-lockfile` |
  | `uv.lock` | `uv sync` |
  | `poetry.lock` | `poetry install` |
  | `Cargo.lock` | `cargo fetch` |
  | `go.sum` | `go mod download` |

  Several lockfiles (a web front and a Python back, say) give several lines. None gives none.
- **Env file.** A `.env.example` (or `.env.sample`) at the top means a fresh worktree needs
  `cp .env.example .env`, plus whatever per-stream values Step 3 decides.
- **Test runner**, for `## At landing`: `package.json` → `scripts.test` (and `typecheck`,
  `lint` when present) as `<manager> run <script>`; `pytest.ini`, `[tool.pytest]` in
  `pyproject.toml`, or a `tests/` directory with `conftest.py` → `pytest`; `Cargo.toml` →
  `cargo test`; `go.mod` → `go test ./...`; a `Makefile` with a `test:` target → `make test`.
  If `.tick/config.md` has a `## Testing` section, leave `## At landing` out: the default
  already points there, and one home is better than two copies.

## Step 3 — Ask the human

Two questions, in one message, each with what was detected as the proposed answer:

1. **Resources.** "What may two streams not share at once? Ports (which block per stream),
   a database or a schema, a queue, a deploy host?" Write each as a line a person can read,
   with `k` for the stream's number: `api port: 8000 + 10×k`, `redis db: k`, `staging: one at
   a time, held with a coord HOLD`. "Nothing" is a fine answer; then the section is left out.
2. **Worktree root.** The default puts a stream's worktree beside the main checkout
   (`<parent>/<repo>-<slug>`). Ask only when that is wrong: the repository is a submodule (its
   parent is another working tree), or the parent is a directory the human keeps clean. Then
   ask where, for instance `~/trees`.

## Step 4 — Write the file

One command, with only the flags that have a value; each `--at-cut`, `--at-landing` and
`--resources` is one line and may repeat:

```bash
coord.py init-file --trunk main --worktree-root '~/trees' \
  --at-cut "uv sync" --at-cut "cp .env.example .env" \
  --at-landing "pytest" \
  --resources "api port: 8000 + 10×k"
```

Quote `'~/trees'` so the file keeps `~` and stays the same for everyone; an expanded home path is
written back as `~/...` anyway.

Leave `--trunk` out when detection found it from origin's `HEAD` (the file then follows the
remote if it changes); give it when the human confirmed a guess or named another branch. It refuses an existing file
without `--force`.

## Step 5 — Create coord/ and check

```bash
coord.py init
coord.py config --slug demo
```

Then `coord.py seat --here`, in this pane: it records which terminal the seat is, so a
stream's `OWED`, `-> seat` and `ASK owner` lines are delivered here and not only written to a
log nobody is reading. **The seat's session runs with its cwd in the main checkout** (start it
with `cd <main checkout> && claude`): a stream finds the seat by that cwd in `term.py ls --json`,
and `seat --here` warns when it is elsewhere. (2026-12-10) a seat whose pane sat in the home
folder was invisible to its streams; one guessed at a peer named `seat` from another repository.
**A seat serves one repository.** Work in a second repository gets its own seat, in a pane
of its own in that repository's main checkout. One seat for several repositories exists
(`references/several-repos.md`) but is not rehearsed: only on the human's explicit word.

`init` creates `coord/` in git's common directory and its files, and writes nothing that is
already there. `config` must print the trunk, the worktree path for `demo` and the sections
just written, each with `file:` as its source, and no `warning:` line.

## Step 6 — Commit and report

Commit `.devmeta/streams.md` on the trunk (only that path). Then **explain what was set up
and why**, in plain sentences the human could repeat to a colleague. A human who cannot say
how their streams are set up cannot steer them.

1. What streams does here, in three lines: one seat, each piece of work in its own worktree
   and session, live state in `coord/` on this machine.
2. Each fact in the file: its value, whether it was detected or chosen, and why it is so
   (the trunk and what follows from it; where worktrees go; what a new worktree needs; what
   two streams may not share).
3. What was left empty, and what that means in practice.
4. What would make them change it, and how (`init --force` keeps the rest).
5. What to type next: `cut <slug>`.

End with one question: *"Is any of this not how you want it to work?"* An answer that
changes a fact is a change to the file, made on their word. Asked for again later
(`/streams explain`), say the same from the file as it now stands; it writes nothing.
