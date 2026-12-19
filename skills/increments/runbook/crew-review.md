Increments: this applies only if the repo has `.increments/method.md` on its default branch; otherwise ignore it.
Code whose docs did not move, judged by the method file's `## Docs` map, is a finding unless a commit says `Docs-none:` with a reason you accept.
A test gate the method file names that the builder did not show passing is a finding.
On an increment run, an epic's definition of done that was not shown passing is a finding, as is any decision the run took that the plan did not list as defaulted.
