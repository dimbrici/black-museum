# How to fill in a plan

`bm_open` writes `.planning/ledger/<ID>.plan.md`, you fill it in, and `bm_next` reads it. The form shows each part of this page above the section it is about. Whether you edit the file or write it again, keep the headings and these line shapes. Text in `<!-- -->` is not read. A whole filled plan is at the end, for a human who wrote: "count crashes on empty files. an empty file prints 0. only the count command".

## Goal

What the work is for, in one sentence. When it is only a part of what the human asked for, say which part.
Example: `Make count work on empty files.`

## Risk answers

One line for each question: `- <name>: no`, or `- <name>: yes "<words>"`. Answer about the work this task describes.
The words are one short piece of the human's own message, copied exactly. A code comment or a docstring does not count, also when the message points to it. Write nothing after the closing quote.
Example: `- exact_result: yes "an empty file prints 0"`

## Files

Every file or folder this work may change, tests included. One path per line after `-`, and no reason after it.
Example: `- src/count.py`

## What must be true

What you chose where the human's words leave it open, and what will show it. The worker and the reviewer read those words and the cited spec sections beside this plan, so do not repeat them here.
The first entry says that the request itself works, in a few words and without its details. Then read the code, and write one entry for each open case that changes it: what will be true, and why you chose it. What happens when a step fails or the work stops halfway is such a case. So is anything you proposed and the human only agreed to, because it is not in their words.
When you do not know how something behaves, and the answer would change your choice, do not guess. Try it first, in one bash command that makes a new temporary folder, copies the code you need there and runs a few lines; your write tool is only for the plan. Never use a real service or real data. The reason is then what it printed.
Below each entry goes what will show it: a test, a command or an output. Every entry needs that second line.
Example:

- count works on empty files as asked.
  shown by: tests/test_count.py::test_empty
- A last line without a newline counts too, because count does that today: a file made with `printf a` gave 1 in a try.
  shown by: tests/test_count.py::test_no_last_newline
For a bug fix, the first entry gets a third line `fails today: <command>`, with a command that fails now and passes once it is fixed.

## Design

How to build it, for the worker who writes the code: which functions and modules, the order of steps, what is kept where. Give the reason for each decision. Free text of any length. What a user or a test can see goes under What must be true.
Fill it in when the change crosses several modules, touches data, security or an outside service, or needs a choice made before the code. Else leave it empty. A design that must outlive this work belongs in `.planning/specs/`, named under Specs.
Example: `Write the result to a new file and rename it at the end, so that a crash halfway leaves the old file whole.`

## Shared parts

Fill this in after the Design. Look for each thing that two parts of your solution both use or change, such as a file, a record, a value or a flag. For each one write what it is, the two parts, and what happens when one of them runs between the steps of the other, or fails there. Say what your design does about it, not only that it can happen. Keep it short, one entry per shared thing. Leave it empty when nothing is shared.
Example:

- the cache file
  used by: `count` writes it, `clear` deletes it
  in between or failing: `clear` runs after `count` has read the cache and before it writes it, so `count` writes to a new file and renames it, and never brings back a half-cleared cache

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

- count works on empty files as asked.
  shown by: tests/test_count.py::test_empty
  fails today: python -m src.count /dev/null
- An empty file also exits with 0, because scripts that call count take any other code for a failure.
  shown by: tests/test_count.py::test_empty_exit
- A last line without a newline counts too, because count does that today: a file made with `printf a` gave 1 in a try.
  shown by: tests/test_count.py::test_no_last_newline

## Design

`count_lines` returns 0 when the first read gives nothing. The caller does not check the size first, because the file can change in between.

## Checks

- python -m pytest -q
```
