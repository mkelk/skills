Increments: this applies only if the repo has `.increments/method.md` on its default branch (`git show origin/<default>:.increments/method.md`); otherwise ignore it.
Before your first edit read its `## Testing` and `## Docs` sections, and `.increments/shared.md`.
Run the method file's part tests, not the whole suite, until the whole gate is called for; re-document as its `## Re-document` section says.
A command that needs a port block (the shared file's `## Needs a block`) is stopped by the guard check once and handed a block; run it again, and register the block's release with the `infinitary-stops-axi add` line the guard prints.
Never run a command the shared file lists under `## Never from a crewmate`; say so in your report instead.
A task whose goal names `increment-run` follows that skill.
Fresh copy: run the shared file's `## Fresh copy` commands once if the copy has not had them.
