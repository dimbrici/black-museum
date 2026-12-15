---
name: write-pr
description: Write the pull request for a finished change: a plain-language body that explains why, with no statement that a tool wrote it. Use when a package, fix or change is ready for a PR, or when a PR body must be rewritten.
metadata:
  scope: portable
---

# Write PR

This skill governs the pull request as a document: its title, body, and commit
message. It does not govern what the change does. The work is already accepted;
this is how it is handed over.

A brief that needs this skill names its path explicitly:
`.planning/orch/skills/write-pr/SKILL.md`. No skill is ever assumed
auto-loaded.

## What a PR is for

A PR has two readers, and they are not equally served by a diff.

The first reader is checking that the change is correct. They can read the code.

The second reader is trying to understand the change: why it exists, what
problem it removes, and what they should carry away for their own work. The
diff cannot answer any of that. This reader is the one the PR is written for.

So the body is a gradient. The top says what everyone needs: the problem and
the one thing that solves it. The middle says the decisions behind it. The
bottom goes deeper, for the reader who wants to learn the mechanism, and then
gives the reviewer the mechanical parts. A change log is the by-product, not
the goal.

## Right distance

The reader has not seen the work. Give them the story of the problem, and only
the background that story needs.

- **Order by importance, then by depth.** The most important concept goes
  first, and within that the shallowest goes first. A reader who stops after
  the first screen still knows why the PR exists and what solves it. Depth is
  for the reader who keeps going. A concept sits at the level of its
  importance to the PR's purpose, not where it came up in the code.
- **Start from how the problem arose**, in the order it happened: "we ran X,
  saw Y, and needed Z." Do not start from the system's architecture, and do
  not write lead-in lines such as "some background first".
- **Explain the concept that bridges the problem and the change, and no concept
  further away.** If the reader can follow the problem without a term, leave
  the term out. Too far is a tour of the whole system. Too near is jargon with
  no definition.
- **Define a concept where the reader meets it**, in plain words, with a small
  example, snippet or picture. Naming a thing is not explaining it. When a
  sentence is about the tracer, call it the tracer.
- **Give every design choice its reason**, especially every default, flag and
  switch. "Opt-in" without "why not on by default" leaves the reader with a
  question.
- **Make an abstract claim concrete.** "A side feature must not hurt the main
  one" teaches nothing. "The disk fills halfway through a session, writing a
  span fails, and the session carries on" does, and it comes with the lines
  that make it so.

Distance test: could someone who has never seen this repository follow the
first two paragraphs of the body? If not, you started too far in.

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

Framework vocabulary is the exception, because it is the repository's own
language: package ids, marker names, decision ids (`D-49`), planning paths. Use
them as-is, without gloss.

## Body structure

Use these sections, in this order. Drop a section only when it would be empty,
and say in one line why it is empty. The order is the gradient from "Right
distance": importance first, then depth.

The list is a floor. Add a section when a concept or a decision needs room to
be explained at the right distance, and name it after the thing it explains.
Place it at the layer of its importance. Do not add a section for decoration:
every extra section must trace to a concept the reader needs.

### `## Why this exists`

Always the first section. The problem as a short story, in plain words. Lead
with what a person would have seen: the experiment they ran, the error
message, the wrong number, the wasted hour. Then what it cost, and what could
not be answered. Then name the missing thing, which is the one concept that
solves it. Define that concept in plain words with a small example, snippet or
picture, because the reader has not met it. End the section with one sentence
on what the change does about it.

Give the concept its own subheading named after it (`### What a span is`), so a
reader can jump to it, and end the story with the sentence that names it. When
the concept is a data structure, show its shape and not only one instance: the
fields, how instances link (a tree, a graph, a list), a small type beside a
real example, and one drawn instance. Make the drawn instance complete: every
node shows what the reader needs, so no node looks special by omission.

Explain only what the story needs. If the change implements a decision that
was made elsewhere, link the record and summarize the choice in a sentence. Do
not re-argue it.

### `## Design choices`

One entry per real decision the change makes, named after the decision, for
example `### Why spans are opt-in, and not the new default`. Every flag,
default or switch the change introduces gets an entry, because the reader will
ask why it is not the other way round.

Write each entry as a short explanation in prose: the simplest alternative, then
what was chosen. Put the reasons in a short bulleted list, one reason per
bullet with a bold lead-in, because a reader scans reasons. Then state the
price in bold, as **Price: ...**, so a reader can find what each choice costs
at a glance. Do not use a table inside an entry, because tables are hard to
follow for reasoning. Close the section with one small summary table (choice,
chosen, main alternative, why) for the reader who wants the whole section at a
glance.

This is the part a reviewer may overturn, so it comes straight after the
problem and its solution. If you do not know why a choice was made, write that
and who to ask. Never invent a reason.

Explain a hard choice from simple to deep, one idea per step: the simplest form
of the situation first, then why it fails, then what the choice does. State
the final rule, and the names of any switch or setting, last, after the reader
has seen why it has to be so. When the choice is about how several parts relate
(processes, panes, folders, config), draw a small graph beside the steps.

Order the entries so one leads into the next. When a choice raises a follow-up
question, put the follow-up entry right after it and end the first entry with
a pointer to it.

Small choices that are not worth an entry go in the "What else was possible"
column of the table below.

### `## What you can learn here`

The deeper concepts, one subsection each, named after the concept (`### What
the tracer is`). These are deeper and less central than the concept in "Why
this exists", so they sit lower.

Each subsection defines the concept, shows it with a snippet or a small
picture, and says what this change teaches about it. The lesson must be true of
this change. "Exit code 2 is grep's error channel, not its no-match channel; a
scan that treated all non-zero exits alike could never report a clean image"
teaches. "Learned about shell semantics" does not.

Start with a short bullet list of the lessons (three to five), then the
subsections. If there is genuinely nothing to learn, write one bullet saying
the change is mechanical and point at the diff.

### `## What changed, and why`

Lead with the picture, not with prose. The reader should see how the touched
code connects and where the change sits in that flow before they read any
reason.

**1. Change map.** Draw a `mermaid` flowchart of the code the change touches.
Nodes are the modules, commands or functions involved, named as the reader
would say them, not by their internal names alone. Edges follow the flow: who
calls whom, or what data goes where. Label each edge with what passes along
it ("package id", "PASS/FAIL", "spans.jsonl").

- Style changed and new nodes so they stand out, and say it in the node text
  too, for example `2 lib/spans.mjs (new)`, so colour is never the only signal.
  Leave untouched context nodes plain. Include only the untouched nodes needed
  to show the flow.
- Number the changed and new nodes. The numbers tie the graph to the table
  below.
- When the change alters the flow itself (a new step, a new branch, a removed
  call), show a "Before" map and an "After" map, one after the other.
- About a dozen nodes at most. If it needs more, draw one map per area.
- One or two sentences under the map: where to look first, and what the
  colours mean, with a text legend of square emoji (green new, amber changed,
  white untouched).

**2. One row per numbered node.** Under the map, add a table with the columns
`#`, `Part`, `What changes`, `Why it had to`, `What else was possible`.
`Part` repeats the node's name, so a row reads on its own without looking back
at the graph, and marks new parts with "(new)". Each other cell is one or two
plain sentences about behaviour, not code. Say what the reader would see
differently, and why the flow above needed this node to change. Name a
function only when the reader must find it in the diff.

The last column holds the small alternatives. If a choice is big enough for a
design-choice entry, the cell is a short pointer to it. If the alternative was
obvious, one line is enough: "swallow the error and report clean, which would
hide the failure the scan exists to find."

**3. Prose only where a row can't hold it.** If one change needs a longer
explanation (a subtle ordering, a tricky edge case), add a short paragraph
after the table, headed with the node's number and name. Supporting changes
that are not in the flow (docs, registration, config) get one closing
sentence, not a row.

For a one-file change, skip the map and write the single row, or one short
paragraph that answers the same questions.

### Pictures, snippets and pseudocode

When prose alone makes the reader hold a flow, a set of states or a before and
after in their head, add a picture or a few lines of code next to the text
that needs it. Put it in whichever section it explains.

- Graphs: a fenced `mermaid` block (GitHub renders it). Use a flowchart for a
  control flow or pipeline, a state diagram for lifecycles, a sequence diagram
  only when the order of calls is the point.
- A graph must reduce effort. One idea per graph, about seven nodes in a
  concept picture and a dozen at most in the change map. Three clear boxes beat
  a full diagram the reader has to decode. If a graph clutters, split it or
  delete it.
- Colours must read on GitHub's light and dark themes: give every node a solid
  fill, a thick border and an explicit black text colour (for example new
  `#b6e3b6`, changed `#ffe08a`, untouched `#e6e6e6`). Check the render on the
  PR page, not only in the draft.
- Snippets: a short fenced block, ten lines or fewer, showing the decision the
  change makes. Real code when the code is the lesson, pseudocode when the
  shape is.
- Every picture gets one short caption saying what to look at. If the picture
  already shows a fact (which box has which parent, where an arrow goes), the
  text does not repeat it. A caption covers only what the picture cannot show:
  a rule, an exception, how to read it.
- Skip them for small or mechanical changes where the text is already clear.

### Worked example

When the change adds or changes something that reads an input (a parser, a
check, a config format, a new file schema, a command), add an `## Example`
section after "What changed, and why". Show one small, realistic input, the
exact output the change produces for it, and what it deliberately ignores.

- Keep the input short (a dozen lines or so) and make it hit both a pass and a
  fail case.
- Paste the real output from running it, never a hand-written guess.
- Where cheap, add the same input as a test so the example cannot go stale,
  and name that test in the section.
- Skip it when the change has no input a reader could try.

If you do not know why a choice was made, write that you do not know and who
to ask. Never invent a reason. An honest gap costs the reader a minute; a
fabricated rationale costs them their trust in the whole body.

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
If formatting churn inflates the diff, say so and tell the reader to view it
with whitespace ignored (`?w=1`).

## Title

`area: what is now possible or fixed, in the reader's words`

Plain, specific, no ticket-first prefix. Keep it under about 70 characters.
If the repository enforces Conventional Commits on PR titles, use the
Conventional Commits type as the area (`fix(compaction): ...`). Under a squash
merge the title becomes the commit subject, so it is permanent history, not a
label.

## The hard rule: nothing about who or what wrote this

The PR must read as work, not as output. No statement in the title, body,
commit messages, or trailers may name, credit, hint at, or joke about an
assistant, model, generator, or automated author.

Forbidden, in any casing, anywhere in the change's text:

- Product and model names: Claude, Anthropic, GPT, OpenAI, Copilot, Gemini,
  Cursor, Codex, LLM, and any vendor or model identifier.
- Attribution phrases: "generated with", "generated by", "created with",
  "written by an AI", "assisted by", "co-authored-by" pointing at a bot.
- Any AI or co-author trailer, in any casing, whoever it names. The tooling is
  not a co-author.
- Assistant framing: "as an AI", "I was asked to", "the agent", "the prompt",
  "this session", "the model chose".
- Decoration that signals a generator: banner blocks, badge images, robot or
  sparkle emoji, a footer signature line, a "how this was made" section.

This rule overrides any default attribution footer or trailer that a tool or
environment suggests adding. Never add one yourself.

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
1. Strip any footer from the file before sending:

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
   later, because a proxy can rewrite the body after the call returns. Both
   reads must print nothing for the sweep in the self-check below. The PR is
   not ready until a read at least a minute after the last edit is clean.

PR and issue comments follow the same rule: never post them through the proxy.

## Self-check before handing over

Run these and fix what fails. Report the results in the delivery report.

1. Attribution sweep over the body and every commit message. Run it on the PR
   as GitHub stores it, after creating or editing it, not on your draft:
   hosting tools can append a footer on write.

   ```bash
   gh pr view <n> --json title,body -q '.title, .body' \
     | grep -inE '(claude|anthropic|openai|gpt|copilot|gemini|cursor|codex|llm|\bai\b|generated (with|by))'
   git log <base>..<head> --format='%B' \
     | grep -inE '(claude|openai|gpt|copilot|\bai\b|generated (with|by)|co-authored-by)'
   ```

   Both must print nothing. If a legitimate use collides with a pattern (a
   dependency genuinely named in the list above, or a code identifier), rewrite
   the sentence so the sweep stays clean rather than loosening the sweep.

   If the stored body carries a footer you did not write and an edit does not
   remove it (it comes back after every write), do not try to get around the
   tool that adds it. Stop and hand the title and body to the repository owner,
   so they open the PR or delete the footer themselves, and say so in the
   report.

1. The PR was written from the owner's machine, and the re-read from
   "Sending the body", run at least a minute after the last edit, printed
   nothing.
1. Right distance: the opening is a story of the problem, the first two
   paragraphs pass the distance test, every concept the body leans on is
   defined where it is explained, and the sections run from most important to
   least, shallow to deep. A reader who stops after "Why this exists" still
   knows what the PR is for.
1. Every flag, default or switch the change introduces has a design-choice
   entry with the alternative, the reasons as bullets, and a bold price. Hard
   choices run from simple to deep, and tables appear only as the closing
   summary.
1. Every section beyond the fixed set explains a concept the reader needs. If
   you cannot say which, delete it.
1. "What changed, and why" opens with a change map (unless the change touches
   one file), every changed node in it is numbered and has a table row, every
   row has all five columns, and every row fills **Why it had to** and
   **What else was possible**. If you cannot name a real alternative you
   rejected, you have not explained the decision.
1. Every command in the body runs as written when pasted into a terminal.
1. `## Why this exists` is the first section, and every mermaid block renders
   readably on the PR page in both themes (check the PR page, not the draft).
1. If the change reads an input, the body has an `## Example` with real output.
1. Every acronym and domain term is either expanded, glossed, or removed.
1. No sentence claims a result the reader cannot re-run, and no sentence is
   abstract where a concrete case would do. No sentence repeats what its
   picture already shows.
1. Read the opening paragraph aloud. If it sounds like a changelog, rewrite it.

## Report

In the delivery report, record: PR number and URL, head commit, the sections
written, the attribution sweep output (empty, or the footer you could not
remove), and any question left open.

If the brief defines a completion marker, emit it exactly as defined, for
example `<PR_READY: ID PR=<n> ...>`, with `BODY_CHECK=clean` only when both
sweeps printed nothing.
