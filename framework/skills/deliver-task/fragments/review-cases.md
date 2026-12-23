## Your cases

You judge the change with small tests of your own, not by rerunning the executor's. A case is one test and the sentence it comes from. Work in this order:

1. **Before you read the changed code or the executor's report,** read what the human asked for, the contract and the spec sections, and write at least one case for every contract row. You may look up names and signatures so that your tests can call the code. Take every expected value from the sentence you test, never from what the code does.
2. **Then read the diff,** and add a case wherever the code looks weak.
3. **Read the executor's report last.** "This is handled" in it is a claim to test, not evidence.

Look for these five kinds of problem, each wherever it applies:

- **Exact output:** is the text, number, code or name exactly what was asked, down to a space?
- **Two steps in a row:** does the rule still hold after something else happened first? Call things in sequence, and look at the result between the calls.
- **Limits:** what happens at zero, at the maximum, and just past it?
- **Refusal:** after a refused or failed call, is everything as it was before?
- **Unchanged:** does what worked before still work?

Where a contract row says something else than the human, test the human's words, not the row. Test what the sentences ask for. An input nobody would give, and that no sentence covers, is not a case.

Put your test files in the folder `{{report}}.cases/`. Try them in a clean copy of the branch, never in the repository:

```bash
copy=$(mktemp -d) && git archive <branch> | tar -x -C "$copy" && cp -r {{report}}.cases "$copy/review_cases" && cd "$copy"
```

Give the cases to `orch_report` in `cases`, each with:

- `claim`: the contract id it is about. A sentence of the human or a spec that no row covers goes under the nearest row.
- `quote`: the sentence it tests, copied exactly from the human's words, the contract or a cited spec section.
- `run`: the command, as it runs in that copy, such as `python3 -m pytest -q review_cases/test_limits.py`. Exit code 0 means the sentence holds. One command per sentence, so that a failure names what is broken.
- Only when something cannot be tested: `not_tested` with the reason and `at` with the `path:line` you read instead of `run`.

`orch_report` runs every case in a fresh copy of the branch. It refuses a pass while a contract row has no case or a case fails, and a fail while no case fails, and tells you what to change. Cases that failed an earlier review of this package run again too.

**Only a failing case blocks.** If you have a concern but no sentence it breaks, or no case that shows it, write it in the review file as a note. Notes never start a fix. This also holds for findings about structure and simplicity.
