# Local deltas

Where this repository's coordination framework overrides the upstream body of `SKILL.md`. The body
assumes one agent owns the whole loop; here authority is split between roles, and the framework wins.

| `SKILL.md` says | This framework does |
| --- | --- |
| Commit and Push: "Push to the main line at the end." | The Executor never pushes or merges. Merge-back is a separate, authorized step (`auto` or `pending`) that the Orchestrator runs after acceptance. |
| Commit and Push: "Commit often." | The Executor commits only the paths its brief contracts, in small ordered commits. |
| Worktree Cleanup: "reclaim the disk." | Only an assigned, authorized worker creates or disposes a worktree. The Orchestrator never does. Uncommitted work still waits for a decision. |
| Keep a Log | The ledger under `.planning/` is the log for coordination work; a worker's report is its log. |
| Crapper, Dryer, Mutator: "Use the … tool." | These tools run the project's tests. Run them only where the brief authorizes it, and only if they are installed; report a missing tool instead of installing it. |

Everything else in the body applies unchanged.
