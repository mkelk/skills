Increments: this applies only if the repo has `.increments/method.md` on its default branch (`git show origin/<default>:.increments/method.md`); otherwise ignore it.
Before your first edit read its `## Testing` and `## Docs` sections, and `.increments/shared.md`.
Run the method file's part tests, not the whole suite, until a check step or the Finish step calls for the epic gate or the whole gate; re-document as its `## Re-document` section says.
A command that needs a port block (the shared file's `## Needs a block`) is stopped by the guard check once and handed a block; that stop is the hook's one-time pause, not a refusal, so run the same command again and register the block's release with the `infinitary-stops-axi add` line the guard prints.
Never run a command the shared file lists under `## Never from a crewmate`; say so in your report instead.
A command the shared file lists under `## Needs a setting` runs only with that setting on its own command line; when the guard stops it for that, run it again with the setting in front (`UI_PORT=<value> command`), as its words say.
A task whose goal names `increment-run` follows that skill.
Fresh copy: run the shared file's `## Fresh copy` commands once if the copy has not had them.
