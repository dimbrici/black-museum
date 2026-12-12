---
name: measure-code
description: Measure code with crapper (CRAP score per function), dryer (structural duplication), and mutator (mutation testing), keep their snapshots in .metrics/, and compare a change against a baseline. Use before and after a refactor, when a review needs numbers rather than opinions, or when code-factory's Crapper, Dryer, or Mutator steps are in play. These tools run the project's tests; run them only where that is authorized.
metadata:
  scope: portable
  read-only: false
  runs-tests: true
---

# Measure Code

Numbers settle arguments that taste cannot. This skill says how to get them, what the thresholds are, and how to compare before and after. It is the measuring half of `code-factory`'s Then Make it Right (Crapper, Dryer, Mutator).

## Boundaries

- crapper and mutator run the project's test suite, and crapper may install coverage tools; dryer only parses. Run any of them only where the task authorizes running tests, and only if the tool is already installed. Report a missing tool; do not install it unasked.
- The tools write under `.metrics/` and regenerate coverage reports (`coverage/`, `target/`). Do not commit those unless the project already does.
- Measuring is not fixing. A bad number is a finding to report, not a licence to edit.

## The tools

All three run from the project root, cover Clojure, Java, Go, TypeScript, Rust and Python, and skip `test`, `spec`, `vendor`, `node_modules` and `target`. Each takes paths or a path fragment, and `--changed` limits it to files with git additions and edits. Check `--help` of the installed version before relying on a flag.

| tool | measures | snapshot | useful flags |
| --- | --- | --- | --- |
| `crapper` | CRAP = complexity² × (1 − coverage)³ + complexity, per function | `.metrics/crap.edn` | `--threshold N` (exit 2 if the worst is above N), `--use-existing-coverage`, `--no-coverage`, `--coverage-command CMD` |
| `dryer` | structural duplication: Jaccard similarity of normalised fingerprints, 1.0 = same shape | `.metrics/dry.edn` | `--threshold N` (default 0.82), `--min-lines`, `--min-nodes`, `--format text\|edn` |
| `mutator` | mutants killed, survived, and uncovered per function | `.metrics/mutate/<namespace>.edn` | `--scan` (list sites, run nothing), `--use-existing-coverage`, `--test-command CMD`, `--max-workers N` |

## Thresholds

| measure | target | from |
| --- | --- | --- |
| CRAP per function | under 10: split the function, test it, or both | `code-factory` Crapper |
| duplication score | eliminate pairs at 0.8 or above, unless the two concepts may evolve separately | `code-factory` Dryer |
| mutation | no uncovered lines, no survivors; delete dead code a survivor reveals | `code-factory` Mutator |

A project may set its own numbers (a Makefile target, CI, or a note beside `.metrics/`); those win. uml-viewer colours follow uml-viewer's own cutoffs (CRAP μ+σ ≤ 8 green, ≥ 20 red; killed ratio ≤ 80% red, 100% green).

## Method

1. **Baseline.** On the untouched revision, run what the task needs, scoped to the area (paths or `--changed` against the base). Copy the snapshots aside (for example `.metrics/baseline/`) so the next run does not replace them.
2. **Change.** Let the work happen (a refactor, or the implementation under review).
3. **Measure again** with the same scope and flags.
4. **Compare** per function: CRAP up or down, duplicate pairs added or removed, mutants newly surviving or uncovered. A function that got worse needs a reason in the report.

Mutation runs are slow: scope them to the changed files, use `--use-existing-coverage` after a crapper run, and use `--scan` first to see how many sites a run will try.

## Report

```text
Scope and revision:   <paths, --changed base, commit>
Commands:             <exact commands, with exit codes>
CRAP:                 <worst functions, before → after; count above threshold>
Duplication:          <pairs at or above threshold, file:range ↔ file:range, score>
Mutation:             <killed / survived / uncovered, before → after; survivors listed>
Not measured:         <tool missing, not authorized, language not covered, and why>
```

Never report a tool that did not run as passing.
