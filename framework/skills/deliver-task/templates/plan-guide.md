# How to fill in a plan

`bm_open` writes `.planning/ledger/<ID>.plan.md`, you fill it in, and `bm_next` reads it. The form shows each part of this page above the section it is about. Whether you edit the file or write it again, keep the headings and these line shapes. Text in `<!-- -->` is not read. A whole filled plan is at the end.

## Goal

What the work is for, in one sentence.
Example: `Make count work on empty files.`

## Risk answers

One line for each question: `- <name>: no`, or `- <name>: yes "<words>"`. Answer about the work this task describes.
The words are one short piece of the human's own message, copied exactly. A code comment or a docstring does not count, also when the message points to it. Write nothing after the closing quote.
Example: `- exact_result: yes "an empty file prints 0"`

## Files

Every file or folder this work may change, tests included. One path per line after `-`, and no reason after it.
Example: `- src/count.py`

## What must be true

One entry for each thing that will be true when the work is done. Below it goes what will show it: a test, a command or an output. Every entry needs that second line. How the code should be built goes under Design.
Example:

- An empty file prints 0.
  shown by: tests/test_count.py::test_empty
For a bug fix, add a third line `fails today: <command>`, with a command that fails now and passes once it is fixed.

## Design

What you decided about how to build it, for the worker who writes the code: names, formats, the order of steps, what happens when a step fails. Give the reason for each decision. Free text of any length.
Fill it in when the change crosses several modules, touches data, security or an outside service, or needs a choice made before the code. Else leave it empty. A design that must outlive this work belongs in `.planning/specs/`, named under Specs.
Example: `Write the result to a new file and rename it at the end, because a crash halfway must leave the old file whole.`

## Specs

The spec sections this work implements, one per line, or one line that says why there are none.
Example: `- .planning/specs/count.md#Empty files` or `none: only a typo`

## Checks

The commands that must pass on the result, one per line after `-`. They are tried on the code as it is now, so do not name a test file or folder that this work has yet to create: run the whole suite instead.
Example: `- python -m pytest -q`

## Refactor

What gets better, and a command that prints that number. Add `better is: higher` when more is better, and one `same output: <command>` for each command that must print the same as before. Tests go under Checks.
Example:
gets better: lines in src/count.py
measured by: wc -l < src/count.py

## Must not change

Files this work must leave alone. One path per line after `-`, and no reason after it.
Example: `- src/api.py`

## Tests that may change

Test files that exist already and may lose or change an assertion. One path per line after `-`, and no reason after it.
Example: `- tests/test_count.py`

## Route

Leave this heading out: the risk answers set the route. Add it only to ask for a stricter one. One of `low-risk`, `medium-risk` or `high-risk`, and nothing else.
Example: `high-risk`

## Skills

Leave this heading out, unless the worker should get only some of its skills. One name per line after `-`.
Example: `- code-factory`

## Notes

Anything the worker or the reviewer should know that fits under no other heading. Free text. They read it, but bm acts on none of it: a file goes under Files, a command under Checks. A heading of your own is fine too, and is read as a note.
Example: `The human uses this on Windows too, so look at line endings.`

## A filled plan

```markdown
# T1: task

## Goal

Make `count` work on empty files.

## Risk answers

- clock: no
- same_moment: no
- cannot_undo: no
- access: no
- exact_result: yes "an empty file prints 0"
- one_place: yes "only the count command"

## Files

- src/count.py
- tests/test_count.py

## What must be true

- An empty file prints 0 and exits with 0.
  shown by: tests/test_count.py::test_empty
- A file that is not there still exits with 2.
  shown by: tests/test_count.py::test_missing

## Design

`count_lines` returns 0 when the first read gives nothing. The caller does not check the size first, because the file can change in between.

## Checks

- python -m pytest -q
```
