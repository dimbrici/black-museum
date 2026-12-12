# Redesign from First Principles

A change bolted onto an old shape leaves two explanations in the repository. The new requirement is the
starting point — ask what the design would have been if this had always been true, and move toward that.

## Method

1. **Read what exists.** Understand the current shape before proposing a new one; the existing structure encodes
   decisions you would otherwise re-litigate.
2. **Ask the counterfactual.** If this requirement had always been present, what would the design look like?
   The difference between that answer and today's shape is the real scope of the change.
3. **Separate foundational from accidental.** Foundational decisions deserve redesign. Accidental ones — layout
   choices, historical workarounds, naming drift — do not deserve preservation just because they are there.
4. **Propagate through everything that describes the design.** Types, interfaces, documentation, examples,
   rationale, tests, and continuations. A design is what the repository states, not what one file implements.
5. **Delete what the change makes false.** Propagating means removing statements that are no longer true, not
   only adding new ones. A false sentence is worse than a missing one; it will be read and trusted.
6. **Preserve option value.** Integrate in reviewable increments rather than one discontinuous rewrite, so the
   design can still change as understanding improves.

## Boundary

This is a way of deciding **shape**, not a licence to rewrite. Mechanical execution of the resulting change
belongs to a refactoring flow with verification after each step, and the added complexity must survive a
complexity gate. Redesign is not permission to touch files outside the authorized scope.

## Signals you are bolting on

A special case placed beside the general path; a flag threading through unrelated layers; documentation that now
explains why the code behaves differently in one situation; a new file whose only job is to reconcile the old
shape with the new requirement.
