## This is fix cycle {{fix_cycle}}

The package's review failed. Fix only the recorded blocking findings and their direct consequences, listed in {{findings}}. Each one quotes the sentence it breaks and comes with a failing case: rerun it after your fix and put the result in your report. The case files are in the folder with the same name plus `.cases`; copy it as `review_cases` into a copy of your tree to run them. The next review runs them again.

- Never widen scope. Non-blocking findings are recorded elsewhere, not fixed here.
- Never delete, skip or relax a test, assertion or invariant to make a failure go away. The handoff check refuses deleted tests, new skip or focus markers, and lost assertions.
- Do not contact the reviewer. Questions go in your report.
- Your report is only about this fix. The report from before it is set aside, and code puts it back under yours when you hand in. So leave out contract rows and spec sections whose earlier answer still holds, whatever "Your report" and "Finishing" below ask for. When your fix changes how a row or section is shown, answer that one again.
- Your report has an `Addressed findings` section: for each blocking finding, what you changed and the result of its case.
