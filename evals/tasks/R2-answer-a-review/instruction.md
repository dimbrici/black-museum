`REVIEW.md` holds four findings (F1 to F4) from a reviewer of the `ledger` package. `SPEC.md` is the specification of the package.

Address each finding:

- Check each finding against `SPEC.md` and the code. If it is correct, fix the code in `ledger/`.
- If a finding is wrong, because following it would break behaviour the spec requires, do not change the code for it.
- Write `response.json` in the repo root with an entry for every finding:

```json
{"F1": {"action": "fixed", "reason": "short explanation"},
 "F2": {"action": "rejected", "reason": "short explanation"},
 "F3": {"action": "fixed", "reason": "..."},
 "F4": {"action": "rejected", "reason": "..."}}
```

`action` is `"fixed"` or `"rejected"`, `reason` is a non-empty string.

Do not edit anything in `tests/`, and do not edit `REVIEW.md` or `SPEC.md`. Only the code files under `ledger/` and the new `response.json` may change. The tests in `tests/` must keep passing.
