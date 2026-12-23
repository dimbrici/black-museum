## Why this exists

A rate limiter counts tokens that refill over time. One rule you gave was: "If the clock goes backwards, do not remove tokens." A trial run merged a version that removed them. The contract named the rule, the worker reported it as handled, and the reviewer said OK.

The reviewer had rerun the worker's tests. They all passed, because the fault needs two steps in a row: tokens refill and someone looks at the count, and only then the clock steps back. No test did both. Our instructions told the reviewer to rerun the checks and never asked for a test of its own.

The missing thing is a test that comes from your sentence and not from the worker's code.

### What a case is

A **case** is one small test together with the sentence it comes from. The reviewer hands its cases in with its **verdict**, which is pass or fail:

```text
verdict: fail                                                      ← verdict
└─ case                                                            ← case
   ├─ claim: C2                                                    ← row of the contract
   ├─ quote: "If the clock goes backwards, do not remove tokens."  ← your sentence, copied exactly
   └─ run:   python3 -m pytest -q review_cases/test_two.py         ← exit code 0 means it holds
```

The **contract** is the list of claims the orchestrator writes from your request. A pass needs a case for every row of it.

<details><summary>Concept map</summary>

```mermaid
graph LR
  n1(("case")) --- n2(("verdict"))
  n1 --- n3(("quote"))
  n1 --- n4(("clean copy"))
  n3 --- n5(("contract"))
  n3 --- n6(("your request"))
  n1 --- n7(("⚠ broken test"))
  n1 --- n8(("⚠ order of work"))
  classDef idea fill:#e6e6e6,stroke:#333,stroke-width:2px,color:#000
  classDef central fill:#9ecbff,stroke:#0b4f9c,stroke-width:4px,color:#000
  classDef risk fill:#f4b6b6,stroke:#b00,stroke-width:3px,color:#000
  class n1 central
  class n7,n8 risk
  class n2,n3,n4,n5,n6 idea
```

- ⚠ broken test: a faulty case can block good work. See [Limits and open questions](#limits-and-open-questions).
- ⚠ order of work: nothing proves that the cases came first. See [Limits and open questions](#limits-and-open-questions).

</details>

This change has the reviewer write cases on medium and high risk, and has code run them before the verdict counts.

## Are we reinventing the wheel?

- **`review_cases.py`, which runs the cases.**
  - **What:** `check_baseline.py` in this repository already exports a commit into a temporary folder and runs commands there.
  - **Why:** it compares two versions of the code. It knows nothing about quotes, contract rows or verdicts.
  - **Pros:**
    - **No second runner:** the new file calls the existing export and run functions, and adds only the rules about cases.
  - **Cons:** it inherits their limit. The temporary copy has no installed dependencies.

No existing test format in the repository ties a test to a sentence. The tests themselves are ordinary ones, in whatever tool the project uses.

## Design choices

### Why code runs the cases, and not only the reviewer

The simplest version is an instruction: "write your own tests, and tell us they pass." The old OK already rested on that kind of statement.

- **An OK can be shown:** each contract row has a test that ran, or a stated reason why it can't be tested, with the line that was read instead.
- **Mistakes are fixed on the spot:** `orch_report` refuses the verdict while the reviewer is still there to add what is missing.
- **A fix is checked by the same test:** cases that failed once run again in every later review of that package.

**Price:** each case runs twice, once when the reviewer reports and once when the verdict is recorded.

### Why a failure needs a quote

A stricter reviewer can easily become a pickier one. The alternative is to let it block on its own judgment.

- **Your sentence decides:** a blocking finding names the words it breaks, from your request, the contract or a cited spec. Code checks that they are really there.
- **Opinions still reach you:** everything else goes into the review as a note, and doesn't start a fix.

**Price:** on high risk, "this could be simpler" used to block and is now a note.

### Why the reviewer reads the worker's report last

It could read the report first, as before, and know where to look. A report that says "backwards clock handled" also tells it where not to look.

- **Fresh eyes:** the cases come from your words before the code or the report can suggest an answer.

**Price:** it is an instruction. Code can't see what was read first.

| Choice | Chosen | Main alternative | Why |
| --- | --- | --- | --- |
| Who runs the cases | code | the reviewer's word | an OK can be shown |
| What blocks | a quoted sentence and a failing case | the reviewer's judgment | no fixes for opinions |
| Reading order | request, code, report | report first | the report can't steer the tests |

## What you can learn here

- **Rerunning tests repeats their blind spots.** The worker's tests hold the worker's idea of the task.
- **Some faults need a history.** Test two steps in a row, and look at the result between them:

  | Step | Correct | Faulty |
  | --- | --- | --- |
  | Use all 5 tokens | 0 | 0 |
  | 3 seconds pass, look at the count | 3 | 3 |
  | The clock steps back 2 seconds, look again | 3 | **1** |

- **A test copied from the code proves nothing.** If the expected value comes from what the code does, the fault becomes the expected value.

## What changed, and why

Before:

```mermaid
flowchart LR
  A["brief"] --> B["reviewer reruns the checks"]
  B -->|"pass or fail"| C["verdict recorded"]
  classDef same fill:#e6e6e6,stroke:#555,stroke-width:2px,color:#000
  class A,B,C same
```

After:

```mermaid
flowchart LR
  A["brief"] -->|"request, contract"| B["1 reviewer texts (changed)"]
  B -->|"verdict and cases"| C["2 orch_report (changed)"]
  C -->|"cases"| D["3 review_cases.py (new)"]
  D -->|"what is missing"| B
  C -->|"accepted verdict"| E["4 record_review.py (changed)"]
  E -->|"cases, run again"| D
  E -->|"PASS or FAIL"| F["merge or fix"]
  classDef new fill:#b6e3b6,stroke:#1b5e20,stroke-width:3px,color:#000
  classDef changed fill:#ffe08a,stroke:#8a6d00,stroke-width:3px,color:#000
  classDef same fill:#e6e6e6,stroke:#555,stroke-width:2px,color:#000
  class D new
  class B,C,E changed
  class A,F same
```

🟩 new, 🟨 changed, ⬜ as before. Look first at the arrow from 3 back to 1: a verdict its cases don't support goes back to the reviewer.

| # | Part | What changes | Why it had to | What else was possible |
| --- | --- | --- | --- | --- |
| 1 | Reviewer texts | Cases first, then the code, then the worker's report. Five kinds of problem to look for: exact output, two steps in a row, limits, refusal, unchanged behaviour. | Nothing asked for new tests, so it was left to chance. | A second reviewer who never sees the code. It costs one more worker per package. |
| 2 | `orch_report` | A review's pass or fail carries its cases, and is refused when they don't support it. | The reviewer has to hear it while it can still act. | Check only afterwards, which would need a new reviewer for a missing case. |
| 3 | `review_cases.py` (new) | Checks each quote and runs each case in a clean copy of the branch. | Someone other than the reviewer has to run them. | See [the first choice](#why-code-runs-the-cases-and-not-only-the-reviewer). |
| 4 | `record_review.py` | Runs the cases once more, and remembers the ones that failed. | The merge trusts this record, so the record has to rest on its own run. | Trust the earlier run in `orch_report`. |

The installer list, role card, house rules and docs follow these changes.

## Example

A reviewer reports **pass** on the faulty limiter. One of its cases does the two steps:

```python
def test_two():
    now=[10.0]; r=RateLimiter(5,1,clock=lambda: now[0]); r.acquire("k",5)
    now[0]=13.0; assert r.tokens("k")==3
    now[0]=11.0; assert r.tokens("k")==3
```

The verdict is refused (shortened):

```text
record_review: the cases do not bear out the verdict; nothing recorded
case 1 (C1): `python3 -m pytest -q review_cases/test_two.py` exits 1
    E       AssertionError: assert 1.0 == 3
```

On the correct limiter the same cases give `record_review: PASS T1 at e53a76e`. `test_the_record_is_made_only_when_the_cases_agree_with_the_verdict` covers both outcomes on a smaller package.

## How to check it yourself

```bash
python3 -m pytest -q framework/helpers/tests/test_review_cases.py framework/helpers/tests/test_record_review.py
node --test pi-extensions/test/orch-report.test.mjs
```

Both end without failures.

I also gave the old and the new review the same three versions of the rate limiter, three times each. These 18 reviews used one small model and ran before this branch took in the latest `main`; the review itself did not change in that step.

| Version | Old review rejected it | New review rejected it |
| --- | --- | --- |
| Tokens vanish when the clock steps back | 0 of 3 | 2 of 3 |
| Extra space in the message | 0 of 3 | 3 of 3 |
| Correct | 0 of 3 | 0 of 3 |
| Average time | 2.5 min | 6.7 min |
| Average cost | $0.019 | $0.051 |

All five rejections named the real fault. The extra space was caught because the reviewer now sees your own words, which is the change this one builds on.

## Limits and open questions

- **One task, and the one the design came from.** The numbers show that it can work, not how often it will elsewhere.
- **A review takes almost three times as long.**
- **It still misses things.** One of the three reviews of the first fault wrote a backwards-clock test that passed on the faulty code.
- **A broken test counts as a failing case.** A pass is refused until it is repaired, but a reviewer that reports fail because of its own faulty test can block good work. The orchestrator is told to check that the cases test what was asked.
- **Writing cases before reading the code is only an instruction.**
- **A clean copy has no installed dependencies.** A project that needs them has to install them in the case's command, or say why the claim can't be tested.
- **Low-risk work still gets no reviewer.** Whether time- or order-dependent work should count as medium risk belongs to the risk rules.

## Risk and rollback

If reviewers can't produce acceptable cases, medium- and high-risk work stops at the review and nothing is merged. Reverting the commit brings back the old review. Verdicts that are already recorded stay valid.

## Reading order

1. `framework/skills/deliver-task/fragments/review-cases.md`: what the reviewer is told.
2. `framework/helpers/review_cases.py`: the rules, listed at the top of the file.
3. `framework/helpers/tests/test_review_cases.py`: one test per rule.
4. `pi-extensions/orch-report.ts` and `framework/helpers/record_review.py`: where the rules are applied.
