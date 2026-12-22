# Handoff: gates across the risk routes, and how a package gets its risk

Updated 2026-12-21. Branch `feat/correctness-floor-gates` (PR 95).

## What we want to achieve

1. Every route (low, medium, high risk) gets the gates that buy **correctness**, enforced in
   code, fast track included. Shape metrics (crapper CRAP, dryer duplication) never gate.
2. The route a package runs on is chosen from evidence-backed risk signals, not from
   crapper and dryer. Domenico (2026-12-21): "they are not good tools for assessing risk.
   We can let the llm make the call, but let's research how experts, research and evidence
   suggest to make the choice."
3. Prove both with the 20-task, 3-arm eval (plain pi / harness / harness with the new
   gates), recording what each gate and signal caught. A rerun of the harness-vs-pi trial
   is waiting on the routing choice.

## What we did

### Gate rethink (approved 2026-12-15, "Adopt as proposed")

- Proposal doc: <https://claude.ai/artifact/FvD6LFQWpf8JhxSZu3G2nZ>
- Decided: one correctness floor on all routes (battery passes, no test weakened,
  `regression_test` fails before and passes after, owned paths only, no secret added).
  CRAP/dup recorded only, and given to Medium/High reviewers as evidence. High adds a held-out
  acceptance test and mutation testing on changed functions as reviewer evidence.

### PR 95, step 1 (open, CI green, not merged): <https://github.com/dimbrici/black-museum/pull/95>

- Head `a79a644`, one commit on `39f8f7b` (PR 92). Body: project files
  `correctness-floor-gates/pr-body-v2.md` (pr-authoring format).
- `orch_check_gates(id)` runs `framework/helpers/check_report.py <repo> <ID> --staged`: the
  floor on the staged tree, refuses non-low-risk packages, records `gate` PASS/FAIL at the tree
  sha in `.planning/ledger/fast-track.checks.json`. Guard: `pi-extensions/lib/guard.mjs`.
- `framework/helpers/check_metrics.py` only records `metrics` (MEASURED/UNMEASURED), always
  exits 0. Handoff check records metrics before the pass record.
- `framework/helpers/choose_route.py`: `choose(pkg)` routes on the risk tier only; old
  `gate_raised` records ignored. `checks_record.record_gate` removed.
- Timeouts for `orch_check_handoff`/`orch_check_gates`: 60 min (`pi-extensions/orch-dispatch.ts`).
- 392 helper tests pass; `make checks` green except zizmor in the cloud.

### Risk-routing research (2026-12-21, proposal only, no code)

- Doc: <https://claude.ai/artifact/FUSDNfyEGi1jgZnwWs9tTE> ("How to choose a change's risk route").
- Findings:
  - Studies and production systems split risk into **impact** and **likelihood**.
  - Impact (criticality of what is touched) is a fact, and a path map can set it.
  - Likelihood is hard even for trained models: Meta catches 28-42% of incident-causing
    diffs when gating the top 10%. A prompted LLM got F1 0.26 against 0.85 for a trained
    model (Prime Video).
  - Size and spread (files touched, lines per file) are the one cheap signal that holds up
    across studies.
  - LLM judges favour their own output.
- Recommended:
  - (1) A path map in code sets a minimum tier.
  - (2) The Orchestrator sets the tier before any code exists, names the house-rules
    trigger in the package file, and can only raise it.
  - (3) A post-diff check raises Low to Medium when the diff leaves the declared paths.
  - (4) Record tier, trigger, files, lines, CRAP/dup, reviewer findings, hidden-test result
    and revert per package, and calibrate after 2-3 evals. A learned scorer comes later.
- Main sources: Kamei 2013 (TSE), Meta arXiv 2410.06351, DRS-OSS arXiv 2511.21964,
  Prime Video arXiv 2607.06766, ReDef arXiv 2509.09192, Wataoka arXiv 2410.21819,
  DORA dora.dev/capabilities/streamlining-change-approval.

## What is still missing

1. Domenico's decision on the risk-routing doc, including which paths count as
   high-consequence for the floor (open question in the doc). The doc's options section
   (as-is/to-be graphs) may still be unfilled if the thread ran out.
2. Merge PR 95 (Domenico). Until then, main (PR 92) still escalates Low to Medium when
   crapper/dryer fail or are missing, which breaks runs on machines without them.
3. If he approves the routing proposal:
   - a path-floor file plus its check in `choose_route.py`;
   - a `risk_trigger` field in the package file (`package_file.py`, validated);
   - a post-diff path check in `check_report.py`;
   - per-package outcome recording for the eval.
4. Put the CRAP/dup deltas in the Medium/High reviewer brief (`framework/helpers/build_brief.py`
   reading `.planning/ledger/<ID>.checks.json` "metrics"). This is a known gap against the
   design.
5. Step 2 PR (High route):
   - a held-out acceptance test in `protected_paths`, run by the handoff check;
   - mutator on changed functions only, given to the reviewer as evidence.
6. Decide whether about 75 s of metrics per handoff is acceptable outside evals.
7. Run the 20-task eval and cut the gates and signals that catch nothing.

## Rules to keep

- Commit as Domenico <43417646+dimbrici@users.noreply.github.com>, no AI trailers.
- Branches `feat/`, `fix/`... never `claude/`. Never push to main or force-push.
- Failing test first (code-factory), pytest, `make checks` before each commit.
- PR bodies with the pr-authoring skill, opened or edited with gh on the Mac.
- Check the implementation against the design doc before the PR and report gaps.
- Answer questions without changing code unless asked.
