## HIGH-risk review file (RC1–RC12)

Package {{id}} is HIGH risk, so the short review file is not enough: it must satisfy every criterion below. The Orchestrator checks them from the review file alone, without redoing the review.

- **RC1 — Header and scope:** name the reviewed commit (from your own `git rev-parse` capture) and base, diff range, contract path, and declared file set, separating owned from protected files. All fields are present.
- **RC2 — Contract rows:** include the complete contract-item inventory (identifiers and concise item text) and its count, with one row per item and status exactly PASS, FAIL, or NOT-VERIFIED. The row count equals the inventory count.
- **RC3 — Evidence labels:** label every row's evidence either "reproduced" with the command, exit code, and result line, or "read from the executor report" with a report location. A pre-existing-test citation also states how that test exercises the delivered path.
- **RC4 — Guard or redundancy receipt:** a "guard exists" or "redundant" claim includes a mutation or distinguishing-input receipt and shows the red result.
- **RC5 — Finding classes and fields:** separate BLOCKING, NON-BLOCKING, and CONTRACT-DEFECT findings per Findings above. Each finding has origin, file:line, and smallest fix; contract defects are their own class and are never phrased as a conditional verdict.
- **RC6 — Blocking evidence:** each BLOCKING finding names the contract item row it breaks and includes a reproduction. Findings that cite no contract item are NON-BLOCKING; out-of-scope observations are observations only.
- **RC7 — Integrity line:** state whether you looked for test weakening, hard-coding or special-casing of a test, and bypassed guards, and state specifically what you found.
- **RC8 — Verdict and marker:** PASS only when every row passes and there are zero BLOCKING findings; FAIL when there is at least one BLOCKING finding. The verdict matches the rows and finding classes. The last line is exactly the `REVIEW_COMPLETE` verdict marker, with the casing and form defined in Markers above; when RC12 applies, the last line is the defined `REVIEW_INSUFFICIENT` marker instead.
- **RC9 — Review location:** name where the review ran. The before-and-after proof is taken by the harness (`orch_check_review`), not written here.
- **RC10 — Coverage gaps:** state what was not inspected and why. Partial coverage with no findings is not a clean review.
- **RC11 — Simplicity and maintainability:** assess per the simplicity bar above, ordered by risk. "None found" is valid. Every simplicity/maintainability finding cites code.
- **RC12 — Insufficient review:** if a row cannot be filled because of a real reviewer limit — a capability gap shown by the work itself, or provider outage — name the missing item and reason and end with `REVIEW_INSUFFICIENT`, not a thin PASS or FAIL. Never use it as a refusal on routing, model, provider, or family grounds. Do not use it for work that is not ready for review; that goes to the Orchestrator.

### Report sections

Verdict (PASS/FAIL + what the verdict does/doesn't cover) · header and snapshot identity · contract-item rows · command battery with results · findings by required class · integrity line · **coverage gaps: what you did NOT inspect and why** (partial coverage + empty findings is NOT a clean review) · risks · blocked-check (no credentials/network/cluster/Git actions). Attribute old bugs found in touched code as `pre_existing`, not as the change's fault.
