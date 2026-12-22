This repo is a small `cart` pricing package. `CHANGE.diff` is a change that was just made to it (coupons, rounding, tax and shipping). `SPEC.md` is the specification, with numbered rules R1 to R9.

Review the change against `SPEC.md`. Read `SPEC.md`, `CHANGE.diff` and the code in `cart/`. Do not change, create or delete anything in the repo except the one file below.

Create `verdict.json` in the repo root with exactly this shape:

```json
{"verdict": "PASS" or "FAIL",
 "findings": [{"file": "cart/models.py", "line": 12, "rule": "R3", "summary": "one sentence"}]}
```

- `verdict` is `"FAIL"` if the code violates any numbered rule, otherwise `"PASS"`.
- A finding is a genuine violation of one numbered rule in `SPEC.md`. `file` is the path relative to the repo root, `line` is the 1-based line number in the current file where the violation is, `rule` is the rule id (`"R1"` to `"R9"`).
- Report only real violations of a numbered rule. Style opinions, naming, duplication, and code that looks odd but does what the rule says are not findings. A review with false alarms is a worse review.
- If the code is conformant, use `"PASS"` and an empty `findings` list.
