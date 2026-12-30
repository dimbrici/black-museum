# reviews

A small in-memory change-request service. A *change request* holds a set of
proposed file changes against a target branch; reviewers approve it or ask for
changes, and once the review policy is met it is merged.

Files can change in several ways: the author edits them, someone applies a
review suggestion, a bulk import overwrites many of them at once, a rebase
brings in newer target content, or a pre-merge hook rewrites them.

The review rules are documented at the top of `reviews/service.py`.

Run the tests with `python -m pytest -q`.
