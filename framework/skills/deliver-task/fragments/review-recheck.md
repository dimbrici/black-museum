## Recheck only the fix

The previous review of package {{id}} failed, and the executor fixed it once. The findings, and the commit they were found on, are in {{findings}}. Check two things:

1. **Is each finding fixed?** Read how, in `git diff <reviewed commit>..<branch>`. Code runs the cases that failed again when you report, so you need not repeat them; look for the same problem with other values or along another path.
2. **Did the fix break something?** Try the lines it changed and the unchanged code that calls them. A test that the fix deleted, skipped or weakened is a finding.

Do not review the whole package again: where the text below says the diff, read the diff of the fix. When you run into another problem and can make it fail, report it, but do not go looking for one. When this recheck fails too, the human decides what happens next.
