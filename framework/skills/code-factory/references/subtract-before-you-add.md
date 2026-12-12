# Subtract Before You Add

Removal is the cheapest form of improvement and the easiest to verify. Make it the first move, not the cleanup
you do if time allows.

## Sequence

1. **Delete dead code and redundant code.** Anything unreachable, superseded, or duplicating another path goes
   before anything new arrives.
2. **Cut redundant validators and speculative guards.** Keep validation at the boundary. Guards for conditions
   that cannot occur are noise that reads as documentation of risks that do not exist.
3. **Prefer fewer, sharper files and sections.** A new section is justified by content that has nowhere else to
   live, not by tidiness.
4. **No reference without novel content.** If a reference file adds nothing beyond the entry point, delete it
   rather than leaving a stub — a stub still costs reading and still implies content.
5. **Consolidate restated rules.** A rule repeated in four places flattens the salience of the few rules that
   carry weight; state it once where it will actually be read.
6. **Measure the result.** The diff of a well-sequenced change is smaller than the diff of the same change built
   additively. If it is not, subtraction was skipped.

## Boundary

Subtraction is a **sequence**, not a veto. This principle orders work; it does not approve or reject designs, and it
does not authorize deleting files you do not own. Where a change genuinely adds complexity, the decision belongs
to the complexity gate (`anti-overengineering.md`) — this principle only insists the removal happens first, and the two must not restate each
other's rules.

## Signals subtraction was skipped

The new abstraction is justified by code that would have been deleted; the added flag exists to preserve a path
nothing uses; the new file restates an existing one; the change is larger than the requirement implies.
