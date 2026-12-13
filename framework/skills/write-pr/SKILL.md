---
name: write-pr
description: Write the pull request that delivers a finished package — a body the reviewer learns from, in plain language, with the reason behind every change and no statement anywhere that a tool wrote it. Use when a package, fix, or change is ready for a PR, or when an existing PR body must be rewritten.
metadata:
  scope: portable
---

# Write PR

This skill governs the pull request as a document: its title, body, and commit
message. It does not govern what the change does. The work is already accepted;
this is how it is handed over.

A brief that needs this skill names its path explicitly:

`.planning/orch/skills/write-pr/SKILL.md`

No skill is ever assumed auto-loaded.

## What a PR is for

A PR has two readers, and they are not equally served by a diff.

The first reader is checking that the change is correct. They can read the code.

The second reader is trying to understand the change: why it exists, what
problem it removes, and what they should carry away for their own work. The
diff cannot answer any of that. This reader is the one the PR is written for.

So the body answers, in this order: what was broken, what is worth learning
here, what changed and why, the diagram of the structure, how to check it, and
what is still uncertain. A change log is the by-product, not the goal.

## Voice

Write to one person who is competent and new to this particular problem.
Assume they can read code. Do not assume they have heard of the fault being
fixed.

- Active voice, second person, present tense.
- One idea per sentence. If a sentence needs a comma clause to carry a second
  idea, make it two sentences.
- Say the concrete thing. "grep treated every non-zero exit as a match" beats
  "the exit semantics were handled incorrectly".
- Never condescend. Do not explain what a loop is. Explain the one decision
  that was not obvious.
- Length follows the change, not the effort. A four-line fix gets a six-line
  body. A package touching eight files gets sixty lines, not four hundred.

## Jargon

A term is allowed if the reader of this repository would already know it, or if
you gloss it in the same sentence. Every other term gets replaced.

Gloss by saying what it does, not by naming another term:

| Instead of | Write |
|---|---|
| fail-closed | on any doubt it refuses, rather than guessing |
| idempotent | running it twice leaves the same result as running it once |
| debounce | wait until things stop changing, then act once |
| regression | something that used to work and now does not |
| race condition | two steps changing the same data at the same time |
| substrate | the base layers everything else depends on |
| gate | a check that must pass before the next step runs |
| hermetic / sandboxed | it cannot reach the network, the clock, or the disk outside one directory |

Acronyms: expand on first use in the body, then short form. An acronym that
appears once is spelled out and never abbreviated.

Framework vocabulary is the exception, because it is this repository's own
language: package ids (`T270-P1A`), marker names, `.planning/` paths. Use them
as-is, without gloss.

## Body structure

Use these sections, in this order. Drop a section only when it would be empty,
and say in one line why it is empty.

### `## Why this exists`

The problem in plain words, in one or two short opening sentences that a
newcomer understands. Only after that give the cost and the fix. Lead with what
a person would have seen: the error message, the wrong number, the wasted hour.
Then what it cost. Then, in one sentence, what the change does about it.

If the change implements a decision that was made elsewhere, link the record
(`.planning/decisions/...`) and summarize the choice in a sentence. Do not
re-argue it.

### `## What you can learn here`

This section follows `## Why this exists`, so the reader already knows the
problem. Three to five bullets. Each names a mechanism the change uses and the
general lesson it carries, so the reader leaves with something reusable.

Write each bullet in simple words: one plain sentence for the mechanism and one
plain sentence for the lesson. Do not use a term the Jargon section would have
to gloss.

The lesson must be true of this change. "grep exits 1 when nothing matches and
2 when it fails; a scan that treated every non-zero exit alike could never
report a clean image" teaches. "Learned about shell semantics" does not.

This section is a summary of the value, not a promise of a tutorial. If there
is genuinely nothing to learn, write one bullet saying the change is mechanical
and point at the diff.

### `## What changed, and why`

One block per file or coherent area. Every block answers three questions:

- **What** — the observable before and after.
- **Why** — the reason this shape, not just any fix.
- **What else was possible** — the alternative that was considered and the
  reason it lost.

The third question is what makes a PR worth reading, and it is the one that is
usually missing. If the alternative was obvious, one line is enough: "the
alternative was to swallow the error and report clean, which would have hidden
the failure the scan exists to find."

If you do not know why a choice was made, write that you do not know and who
to ask. Never invent a reason. An honest gap costs the reader a minute; a
fabricated rationale costs them their trust in the whole body.

### `## Structure`

A Mermaid diagram of the modules this change touches, so the reader sees where
they sit in the structure. Draw it with `sketch-design`: scan the head revision
with uml-viewer (or `md_uml.py` for this framework's Markdown), then run
`ir_to_mermaid.py` with `--focus` set to the files in the diff. When the
structure changed, scan the base revision too and pass it as `--base-ir`, so
new and removed dependencies show. Paste the output as a fenced `mermaid`
block.

Under the diagram, one or two sentences say what to look at: the new
dependencies, and any red `violates` edge with why it is acceptable or what
removes it. If the full interactive page was published, link it.

If the repository has no scanner that fits (uml-viewer covers TypeScript,
Python, Rust and Zig; `md_uml.py` covers this framework's Markdown, YAML,
shell and pi extensions), say so in one line instead of drawing by hand. A change that touches no
module boundary, such as a typo or one function body, skips the diagram; say so
in one line and give the reason.

### `## How to check it yourself`

Exact commands, in order, that the reader can paste. For each one: what a
correct run prints. Include the failure case where it is cheap, because a
check that only ever passes proves nothing.

Point at the evidence that already exists (test names, CI job names, report
paths) instead of claiming results. "229 of 229 pass under `make test`" is a
claim the reader can re-run; "tests pass" is not.

### `## Limits and open questions`

What this does not do, what was deliberately left out, and what is still
unproven. Name the risk you know about rather than letting the reviewer find
it.

An open question is stated as a question with the decision it blocks. If it
needs a human decision, say so and what the default will be if nobody answers.

### `## Risk and rollback`

What breaks if this is wrong, and how to undo it. One short paragraph. If the
change is additive and inert, say that instead of padding.

### `## Reading order` (large diffs only)

When the diff exceeds roughly 400 changed lines, order the files so the reader
meets the idea before the plumbing. One line per file saying what to look for.

## Title

`area: what is now possible or fixed, in the reader's words`

Plain, specific, no ticket-first prefix. Keep it under about 70 characters.
Under a squash merge the title becomes the commit subject, so it is permanent
history, not a label.

## The hard rule: nothing about who or what wrote this

The PR must read as work, not as output. No statement in the title, body,
commit messages, or trailers may name, credit, hint at, or joke about an
assistant, model, generator, or automated author.

Forbidden, in any casing, anywhere in the change's text:

- Product and model names: Claude, Anthropic, GPT, OpenAI, Copilot, Gemini,
  Cursor, Codex, LLM, and any vendor or model identifier.
- Attribution phrases: "generated with", "generated by", "created with",
  "written by an AI", "assisted by", "co-authored-by" pointing at a bot.
- Any AI or co-author trailer, in any casing, whoever it names. The tooling is not
  a co-author.
- Assistant framing: "as an AI", "I was asked to", "the agent", "the prompt",
  "this session", "the model chose".
- Decoration that signals a generator: banner blocks, badge images, robot or
  sparkle emoji, a footer signature line, a "how this was made" section.

Say "I" or use impersonal voice; both are fine. What is not fine is a sentence
that makes the reader wonder what wrote it.

Equally forbidden: the stock phrasings that invite the question even when they
mention nothing. No "delve", "robust", "comprehensive", "seamless", "leverage",
"it's worth noting". No "not only X but Y". No closing line that restates the
body. No three-item list invented to sound thorough. Plain words do not raise
the question; padded ones do.

## Sending the body

Some cloud environments route GitHub writes through a proxy that appends a
`---` line and a "Generated by/with ..." footer to PR bodies and comments. That
footer breaks the hard rule above, and you never wrote it, so a sweep of your
draft cannot catch it. Send every PR write from the owner's own machine, with
their own `gh` login, and check what GitHub actually stored.

1. Run `gh` on the owner's machine. When the work happens in a cloud container,
   do the PR write through the owner's Remote Control session or connected
   device, not from the container. Confirm with `gh auth status` that the
   active account is the owner's. If no such route exists, stop and say so
   rather than writing through the proxy.
1. Write the body to a file first. Never pass it inline.
1. Strip any footer from the file before sending. This removes a trailing
   `---` followed by a "Generated by/with" line, and any line that credits a
   tool:

   ```bash
   python3 -I - body.md <<'EOF'
   import re, sys
   p = sys.argv[1]
   s = open(p).read()
   s = re.sub(r'\s*\n-{3,}\s*\n[^\n]*generated (by|with)[^\n]*\s*$', '\n', s, flags=re.I)
   s = re.sub(r'(?im)^.*(generated (by|with)|co-authored-by:|claude\.ai/code).*\n?', '', s)
   open(p, 'w').write(s.rstrip() + '\n')
   EOF
   ```

1. Create or edit from the file, and assign the owner on a new PR:

   ```bash
   gh pr create -R <owner/repo> --base <base> --head <branch> \
     --title "<title>" --body-file body.md --assignee @me
   gh pr edit <n> -R <owner/repo> --body-file body.md
   ```

1. Re-read what GitHub stored, once right away and once at least a minute
   later, because a proxy can rewrite the body after the call returns:

   ```bash
   gh pr view <n> -R <owner/repo> --json title,body -q '.title, .body' \
     | grep -inE 'generated (by|with)|co-authored-by|claude|anthropic'
   ```

   Both reads must print nothing. If a footer reappears, strip it, edit again
   from the owner's machine, and re-read. The PR is not ready until a read at
   least a minute after the last edit is clean.

PR and issue comments follow the same rule: never post them through the proxy.

## Self-check before submitting

Run these and fix what fails. Report the results in the delivery report.

1. Attribution sweep over the body and every commit message:

   ```bash
   gh pr view <n> --json title,body -q '.title, .body' \
     | grep -inE '(claude|anthropic|openai|gpt|copilot|gemini|cursor|codex|llm|\bai\b)'
   git log <base>..<head> --format='%B' \
     | grep -inE '(claude|openai|gpt|copilot|\bai\b|generated (with|by)|co-authored-by)'
   ```

   Both must print nothing. If a legitimate use collides with a pattern (a
   dependency genuinely named in the list above), rewrite the sentence so the
   sweep stays clean rather than loosening the sweep.

1. Every "What changed, and why" block carries a **Why** and a
   **What else was possible**. If you cannot name a real alternative you
   rejected, you have not explained the decision.

1. The Mermaid block in `## Structure` renders: paste it at
   <https://mermaid.live> or preview the PR, and fix any parse error before
   sending.

1. The PR was written from the owner's machine, and the re-read from
   "Sending the body", run at least a minute after the last edit, printed
   nothing.
1. Every section can be pasted into a terminal; the commands run as written.
1. Every acronym and domain term is either expanded, glossed, or removed.
1. No sentence claims a result the reader cannot re-run.
1. Read the opening paragraph aloud. If it sounds like a changelog, rewrite it.

## Report

In the delivery report, record: PR number and URL, head commit, the sections
written, the attribution sweep output (empty), and any question left open.

Marker: `<PR_READY: ID PR=<n> ...>` exactly as the brief defines it, with
`BODY_CHECK=clean` when both sweeps and the delayed re-read printed nothing.
