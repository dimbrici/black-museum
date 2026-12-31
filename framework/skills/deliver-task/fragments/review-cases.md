## Your cases

You judge the change with small tests of your own, not by rerunning the executor's. A case is one test and the sentence it comes from. Work in this order:

1. **Before you read the changed code or the executor's report,** read what the human asked for, the contract and the spec sections, and write at least one case for every contract row and for each thing the human asked for in this package. The contract settles what their words leave open and does not repeat them. You may look up names and signatures so that your tests can call the code. Take every expected value from the sentence you test, never from what the code does.
2. **Then read the diff,** and add a case wherever the code looks weak.
3. **Follow the calls out of the diff,** when the brief lists rules that must keep holding. For each function the diff adds, changes or calls differently, read the unchanged code it calls and the unchanged code that calls it, as far as a rule can depend on it. Then ask of each rule: does it still hold, with the new code and the old code together? Add a case for a rule you think is broken.
4. **Read the executor's report last.** "This is handled" in it is a claim to test, not evidence.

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

A case for a broken rule has the rule's id, such as `R3`, as its `claim`, quotes the rule, and needs `at` besides `run`: the `path:line` that breaks it, also when that line is not in the diff. A rule about how the code is built can be tested too, for example with a search that must find nothing.

`orch_report` runs every case in a fresh copy of the branch. It refuses a pass while a contract row has no case or a case fails, and a fail while no case fails, and tells you what to change. Cases that failed an earlier review of this package run again too.

**For each case that fails, say what the contract did about it, in `plan`.** The contract rows are the plan the developer worked from. Decide this only after the test fails:

- `missing`: neither the human's words nor a row mention this case, so the developer had to think of it alone.
- `wrong`: a row does, and code that follows it has this bug.
- `right`: the human's words or a row say what should happen, and the code does not do it.

This changes nothing about your verdict or this package. It is kept, so that the next plans get better.

**Rules in your review file.** When the brief lists rules, add a `Spec rules` section with one line for each rule the change can reach, through the diff or through the code it calls:

- `R5 holds: <path:line you read>, <why, in a few words>`
- `R3 BROKEN: <path:line that breaks it>, <what happens there>, <the failing case>`

Name the rules you did not check, and why. A rule that was broken before this change too is a note, and so is one you cannot show with a failing case; give the rule and the line there as well. When the human asked for the change that breaks a rule, the rule itself is out of date: say so in a note, unless this package had to update it.

**Only a failing case blocks.** If you have a concern but no sentence it breaks, or no case that shows it, write it in the review file as a note. Notes never start a fix. This also holds for findings about structure and simplicity.
