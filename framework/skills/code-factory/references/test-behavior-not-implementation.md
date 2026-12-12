# Test Behavior, Not Implementation

A test that asserts what the code does today is a transcript, not a check. A test asserts what callers rely on.

## The two imagined edits

Apply both to every check before accepting it:

1. **Break the behavior.** Change the thing the test claims to protect. The test must fail. If it still passes,
   it is not testing that behavior.
2. **Change only the internals.** Rename, extract, reorder, or replace an implementation detail while keeping
   behavior identical. The test must still pass. If it fails, it is pinned to implementation and will obstruct
   every future improvement.

## Rules

- **Assert contracts, not structure.** Test the public behavior a caller depends on; reaching into internals to
  assert the shape of the implementation makes the check hostile to refactoring.
- **Never-observed checks are broken checks.** A test written to pass, whose failure has never been seen, is
  unverified. Watch it fail once — deliberately — before trusting it.
- **Pair "this never happens" with a case where it does happen.** A negative check with no positive counterpart
  cannot distinguish correct refusal from inert code that never runs.
- **Assert the error type callers branch on, not the message.** Message text is presentation; the type is the
  contract. Asserting text makes the test fail on wording edits that broke nothing.
- **A check that has only ever passed proves nothing.** Silence is not evidence of correctness.

## In this framework

Most "tests" here are acceptance conditions stated in a brief or report rather than executable suites. The
standard is identical: an acceptance check is valid only if you can say what would make it fail, and whether
that failure was ever observed. Prefer checks that fail loudly and specifically over checks that read as
confirmation that the work is done.
