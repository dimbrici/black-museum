# Client agent

For an agent that works in this repository without the Orchestrator, such as Claude Code or a plain Pi session. You plan, write the code and start your own reviewer. The `bm` command sets the risk, runs the checks, runs the reviewer's tests again and does the merge. Every answer ends with what to do next, so follow its `NEXT:` line.

The checks hold only for work that is merged through `bm next`. Do not commit, merge or edit `.planning/ledger/` by hand.

## 1. Open the package

Save the human's own words in a file, unchanged, and describe the work in another:

```json
{
  "objective": "make add handle three numbers",
  "risk_answers": {
    "clock": {"answer": "no"},
    "same_moment": {"answer": "no"},
    "cannot_undo": {"answer": "no"},
    "access": {"answer": "no"},
    "exact_result": {"answer": "yes", "quote": "three numbers"},
    "one_place": {"answer": "no"}
  },
  "owned_paths": ["calc.py", "test_calc.py"],
  "contract": [{"claim": "add takes three numbers", "evidence": "test_calc.py"}],
  "checks": ["python3 test_calc.py"],
  "specs_none": "no spec covers it"
}
```

- `risk_answers`: answer all six, about the work the task describes. Each yes needs a `quote`, one short piece copied from the human's words.
  - `clock`: does the code read the current time, or work out dates or time zones?
  - `same_moment`: can two things run at the same moment and use the same data?
  - `cannot_undo`: does it delete or overwrite existing data, or act on a live system or real people?
  - `access`: does it change who may do what, or how passwords and keys are handled?
  - `exact_result`: does the task state the exact result it wants?
  - `one_place`: does it change what the program does in only one function or one command?
- `owned_paths`: the only files that may change, tests included.
- `contract`: what will be true when it is done, and what shows it. For a bug fix, add `regression_test`: a command that fails before the fix and passes after it.
- `checks`: commands that must pass, besides those the repository lists itself.
- `specs`: the spec sections it implements, as `<file>#<heading>`; or `specs_none` with the reason.

```bash
bm open work.json --request request.md
```

It answers with the package id and the risk. High risk stops here: tell the human that the package needs the Orchestrator. To correct an open package, open another with `"replaces": "T1"` and the fields that change.

## 2. Write the code

```bash
bm next T1
```

It names a folder of its own for this package. Edit and test only there, and do not commit. Then hand the work in, with a file that says for each contract id and spec section how it was shown, such as `{"C1": "test_calc.py adds 1, 2 and 3"}`. Add `"doubt"` for anything you are not sure of.

```bash
bm next T1 --done shown.json
```

When a check refuses the work, it says why: put it right in the folder and hand it in again.

## 3. Have it reviewed

At medium risk the answer names a brief. Start a fresh agent that did not write the code, with that brief as its whole task. It writes its own tests and hands in its verdict with `bm verdict`. Never write the verdict yourself. When it is done, run `bm next T1`.

After a fail, `bm next T1` opens the one fix round that medium risk allows and names the findings. A package that replaces another has none left when that one used it: `bm next T1` then stops, and the human decides. Read them first: when they ask for something the human did not, tell the human. Otherwise fix only the findings, and hand in with one more entry, `"fixed"`, that says what you did about each. A new reviewer looks at the result.

## 4. Ask, then merge

`bm next` says when the package waits for approval. Show the human what changed, wait for their answer, and pass it on in their own words. When the code changes after that, it asks again.

```bash
bm next T1 --approved "yes, merge it"
```

It merges into the branch that is checked out in the repository. It never pushes. On a conflict it brings the other side into your folder: keep what both sides meant, and hand in again.

## 5. Learn from a bug

When a real bug got through, keep it as a lesson. First look for one that fits:

```bash
bm lessons
```

Then describe the bug. `test` names a file with the test that failed on it; its whole content is copied in.

```json
{
  "lesson": "outside-calls-can-fail",
  "rule": "Any outside call can fail, also a lookup.",
  "should_have": "a failed payment lookup is retried",
  "did": "one failed lookup stopped the whole run",
  "test": "test_lookup.py",
  "fix": "commit a1b2c3",
  "in_plan": "no",
  "planner_had": "none"
}
```

```bash
bm lessons learn lesson.json
```

After a merge, each bug the review proved is saved by itself, with no lesson. The `judge` model in `models.yaml` writes in `.planning/lessons/verdicts/` whether it is real (`real`, `far-fetched`, `wrong`) and whether a better plan could have prevented it. Only a bug that is both real and preventable waits for a lesson; the others are kept aside. When the human disagrees, edit the `verdict:` or `plan:` line.

- To add the bug to a lesson that exists, give its name and leave `rule` out.
- The same test is the same bug, and is saved once. When a bug comes back although the plan had the lesson, learn it again with `planner_had` and the new `fix`: it is saved as a new entry and counted.
- `fix`, `in_plan` (`yes`, `no`, `wrong` or `unknown`) and `planner_had` (lesson names the plan was given) may be left out.
- It writes under `.planning/lessons/` and does not commit. Commit that folder once the package has merged.
- A bug file is evidence: never edit or remove one. To reword a lesson or switch it off (`status: off` and a `reason:`), tell the human, or edit the file when they ask.
