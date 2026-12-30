## How you hand in your verdict

You have no `orch_report` tool. Where this brief names it, use a command instead. Write your verdict to `{{report}}.verdict.json`, with the same fields:

```json
{"outcome": "pass", "cases": [{"claim": "C1", "quote": "the sentence it tests", "run": "python3 -m pytest -q review_cases/test_limits.py"}]}
```

A case that fails also says what the contract did about it:

```json
{"outcome": "fail", "cases": [{"claim": "C1", "quote": "the sentence it breaks", "run": "python3 -m pytest -q review_cases/test_limits.py", "plan": "missing"}]}
```

Then run this as your last action:

```bash
cd {{repo}} && bm verdict {{id}} {{report}}.verdict.json
```

It runs your cases the same way. When it refuses the verdict it says what to change: correct the file and run it again. The outcome is `pass`, `fail`, or `insufficient` with a `reason`. There is no `question`: ask the agent that started you.
