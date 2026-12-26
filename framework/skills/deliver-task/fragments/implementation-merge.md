## Your branch did not go together with {{base}}

The package was done, but merging it failed: either files conflict, or a check that passed before fails on the two together. {{base}} has already been merged into your worktree and is not committed yet, with conflict markers where files clash. `git status` shows it.

- Make the two work together. Keep what both sides meant, and never drop one of them to make the conflict go away.
- Run the package's checks on the result, then finish with `git add` and `git commit`. That commit completes the merge, so you never need `git merge`.
- The report from before is still there and still counts. Leave it as it is, whatever "Your report" below asks for, and add at its end what you changed and why. Answer a contract row or spec section again only when this changes how it is shown.
