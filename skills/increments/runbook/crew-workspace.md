Increments copy on GitHub: this applies only if your task changed a file under `runbooks/increments/`, `tools/increments/` or `increments-setup/` in this workspace; otherwise ignore it.
The skills repository on GitHub keeps a copy of those three folders, and the captain asked to be offered an update there whenever they change.
Before your final report, run `python3 tools/increments/sync_to_skills_repo.py --check --github`. It compares this workspace with the copy on GitHub's default branch and changes nothing.
- Exit 0: the copy matches. Nothing more to do.
- Exit 1: the copy is behind. Say so in one plain sentence on your outcome note: the copy on GitHub is now behind, and the first mate will open an update for the captain to approve. Put in your report's needs_firstmate: "The increments runbook or checks changed in the personal workspace and the GitHub copy is behind: start or steer the GitHub copy update, as the increments guide says."
- Exit 2: the check could not run (no network, GitHub unreachable). Say so in your report; the first mate decides.
Never push to the skills repository or open its pull request yourself: the update is its own task, so the captain approves it on a merge card.
