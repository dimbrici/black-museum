---
name: write-pr
description: >-
  Write the pull request for a finished change: a plain-language body that explains why.
  Use when a package, fix or change is ready for a PR, or when a PR body must be rewritten.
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

So the body is organised as a gradient of understanding. The top is what every
reader needs, the middle is the decisions, the bottom is the depth for the ones
who want it. Then come the mechanical parts for the person reviewing. A change
log is the by-product, not the goal.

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
them as-is, without gloss. The exception covers only names that appear
literally in the diff. Domain words (trace, span, OTLP) are never framework
vocabulary, however often the author uses them: they go through the term
inventory below.

### Term inventory

Before you write, list every domain word the body will use. For each, ask:
would a competent engineer who is new to this repository know it? Known words
(HTTP, JSON, git) stay as they are. Every other word is defined where the
reader first meets it, in one plain sentence with a small example, snippet or
picture. The bridge concept is not the only term that needs this: a second
central word left undefined loses the reader just as surely.

When terms rest on each other (a span and a trace, a request and a session),
define the smaller first, then show the bigger one made of it.

## Body structure: a gradient from the most important and shallowest to the least important and deepest

Order the concepts of the change by importance, most important first, and within
that from shallow to deep. A reader can stop after any layer and still hold
something true and useful. Do not order by where things appear in the code.

The skill's sections are a fixed set, and the list below says which layer each
belongs to. A section beyond the set is allowed only when a concept needs
explaining at its layer (the necessity test below). Drop a section that would
be empty, and say in one line why.

### Layer 1: `## Why this exists` (always first, a story)

Tell it as a story of what happened, not as a description of the system:
we did X, we saw Y, so we needed Z, and the thing that gives us Z is the
**key concept**. Then, in one short paragraph, what the change does.

- Lead with what a person saw: the experiment, the number, the error, the wasted
  hour. Then what it cost.
- Name the one **bridge concept** that connects the problem to the change (in a
  tracing change, the span). Define it in plain words the first time it
  appears, and show a small example next to the definition: three lines of real
  output, a tiny picture, a before and after.
- Introduce only the bridge concept. Do not explain the systems around the
  problem (the agent, the harness, the framework) unless the reader cannot follow
  the problem without them. The test: could someone who has never seen this
  repository follow the first two paragraphs?
- Give the bridge concept its own subheading inside "Why this exists", named for the
  concept ("### What a span is"). End the story with the sentence that names it
  ("That record is the **span** this PR adds."), then let the subheading start the
  definition and the example. Close the section with a second subheading for what the
  change does ("### What this change does"), so a reader can jump to any of the three
  parts: the story, the concept, the change.
- When the bridge concept is a data structure, show its shape and not only an
  instance: the fields it has, and how instances link to each other (a tree, a
  graph, a list). Put a small type or schema next to the real example it is modelled
  on, and draw one real instance of the linked structure. Say how the structure is
  built or read ("rebuilt by following the parent ids").
- When the body defines two or more connected terms, show one real instance of
  the whole thing with each term labelled where it appears. Definitions explain
  each word; the labelled instance shows how they fit together:

  ```text
  trace c370…  (one run)                     ← trace: the whole tree, one id
  └─ orchestrator session   0.0 – 13.2 s     ← span: one timed step
     └─ orch_dispatch       1.5 –  8.7 s
        └─ worker session   1.8 –  8.3 s     ← parent link
  ```

- Then add a concept map in a collapsible `<details>` block (GitHub renders
  mermaid inside it). It is an undirected graph, Obsidian style: one round node
  per term from the inventory, and plain links meaning "these explain each
  other". Ideas only: no files, tools or processes. About seven nodes. The
  central concept is blue. Mark a concept **critical** with a red node and a ⚠
  in its label when it ties to an entry in "Are we reinventing the wheel?", a
  design choice with a real price, or an open question. Under the map, list each
  red node with why and a link to that entry, so the reader sees at once where
  issues may be. Skip the map when there are fewer than three terms.

  Never hand-write the map: a term used as a node id can be a mermaid keyword
  (`end` breaks the whole block on GitHub), and a long label makes a big circle
  that looks important. Write the terms, links and risks as JSON and generate
  the block with `references/concept_map.py` (its docstring shows the format).
  It uses safe ids, colours the central node, and refuses labels over 22
  characters or a risk without an anchor.

  ```mermaid
  graph LR
    span((span)) --- trace((trace))
    span --- parent((parent link))
    span --- format(("⚠ span file format"))
    classDef risk fill:#f4b6b6,stroke:#b00,stroke-width:3px,color:#000
    classDef idea fill:#e6e6e6,stroke:#333,stroke-width:2px,color:#000
    class format risk
    class span,trace,parent idea
  ```

- No sentence that only announces ("Some background first"). Cut it.
- If the change implements a decision made elsewhere, link the record and
  summarise the choice in a sentence. Do not re-argue it.

### Layer 2a: `## Are we reinventing the wheel?` (always present)

Right after "Why this exists" and before "Design choices". Whether to build
something comes before how to build it, and this section is lighter to read
than the design choices.

List every new thing the change brings in: a data structure, file format,
config, command, concept, helper or module. For each, check whether something
already does that job, in this repository, a dependency or a standard. Check
before you call anything "standard", "plain" or "the same as X".

- **No overlap:** one line naming what you checked, for example "No existing
  retry helper in this repository or its dependencies."
- **Overlap:** one entry, headed after the thing, with four bold leads in this
  order:
  - **What:** the existing thing we reinvent, and where it lives.
  - **Why:** why we build our own anyway.
  - **Pros:** what our own version gains, as bullets with bold lead-ins.
  - **Cons:** what it costs, including keeping two things in sync.

Reinventing can be the right call. The section exists so the reader sees it and
can judge it. If the cons outweigh the pros, that is a design problem: fix the
code before opening the PR, not the wording. If the change adds nothing new,
write one line saying so.

### Layer 2b: `## Design choices` (the decisions that shape the change)

One entry per real decision, most consequential first. Each entry says what was
chosen, why, the alternative that was not chosen, and the cost and benefit of
each. A choice the reader would otherwise ask "why not the default?" about must
be here: every flag, switch, default, new dependency or new file format the change
introduces gets an entry. "It is opt-in" without "why not on by default" is a defect.
Look past flags too: every repository or package boundary and every ordering the
change picks is a decision. For each, name the simplest alternative. If you
cannot name one, you have not yet seen the decision.

Give each entry a plain heading that states the question, such as `### Why spans
are opt-in, and not the new default`. Build each entry in this shape:

1. One or two sentences of prose that say what we needed and what the obvious
   option was.
2. The reasons as a **bulleted list**, one reason per bullet, each starting with a
   short bold lead and then one or two sentences with the "because" in them. A
   reader should be able to scan the leads and then read only the reason they
   doubt.
3. A closing paragraph that begins with the bold lead **The cost:** and says what the
   choice costs, and when we would revisit it if that applies. Use exactly this bold
   lead in every entry, so a reader scanning the section can find every price at a
   glance.

Order the entries so one choice leads into the next. When a choice raises a follow-up
question (here, "how does the switch work?"), put the follow-up entry right after it
and close the first entry with a pointer ("How that switch works is the next
choice"), so the reader meets the details only after the reason that calls for them.

A hard decision is explained from simple to deep, one step at a time. Start with the
situation in its simplest form, add one new idea per step, and let each step rest on
the one before. Do not open with the conclusion or the full mechanism. When the
decision involves how several parts relate (processes, panes, folders, config), draw
it: a graph of about four or five nodes beside the steps beats a paragraph that makes
the reader hold the parts in their head. State the final rule last, after the
reader has seen why it has to be so.

Do not bury several reasons in one paragraph ("First, ... Second, ... Third, ..."):
that is the version readers found hard, and the bulleted list is the readable form
of the same content. Reasoning stays in sentences, so a bullet is a full thought,
not a keyword.

Tables are only a summary: when the section has two or more decisions, close it with
one small table (decision, chosen, main alternative, why) so a reader can scan the
outcomes after having read the reasons. Do not put a table inside an entry, and do
not use one in place of the prose and bullets. Add a picture only if it makes a
trade-off easier to see.

### Layer 3: `## What you can learn here` (the deeper concepts)

Deeper ideas the change uses that are less central than the bridge concept but
worth having. One short subsection per concept, each:

- named exactly (write "the tracer", not "the code that makes spans");
- defined in a sentence, then shown with a snippet, a picture or a small graph;
- tied to this change: what this change teaches about the concept, not a general
  lecture.

Order the concepts by importance to the change, then shallow to deep. A concept
that is true of this change and reusable elsewhere belongs here; one that only
the code reviewer needs belongs in the table below.

### The mechanical parts, for the person reviewing

#### `## What changed, and why`

Lead with the picture. Draw a `mermaid` flowchart of the code the change touches.
Nodes are the modules, commands or functions involved, named as the reader would
say them. Edges follow the flow and are labelled with what passes along them.
Number the changed and new nodes and say so in the node text ("new", "changed").

Then a table with the columns `#`, `Part`, `What changes`, `Why it had to`,
`What else was possible`. One row per numbered node. Each cell is one or two plain
sentences about behaviour. In the last column, a decision that has its own entry in
Design choices is a pointer ("see: opt-in"), not a second copy of the argument.
Prose after the table only where a row cannot hold it.

For a one-file change, skip the map and write one short paragraph answering the
same three questions.

#### `## Example`

When the change reads an input (a parser, a check, a config format, a file
schema, a command), show one small realistic input, the exact output it
produces, and what it deliberately ignores. Paste the real output, never a guess.
Where cheap, add the same input as a test and name it. Skip it when there is no
input a reader could try.

#### `## How to check it yourself`

Exact commands, in order, that the reader can paste, and what a correct run prints.
Include the failure case where it is cheap. Point at evidence that already exists
(test names, job names) and never claim results the reader cannot re-run.

#### `## Limits and open questions`

What this does not do, what was left out, what is unproven. An open question is
stated as a question with the decision it blocks and the default if nobody answers.

#### `## Risk and rollback`

What breaks if this is wrong, and how to undo it. One short paragraph. If the
change is additive and inert, say that.

#### `## Reading order` (large diffs only)

When the diff exceeds roughly 400 changed lines, list the files in the order the
reader should meet them, one line each saying what to look for.

### The necessity test for any extra section

A section beyond the set above exists only if all three hold:

1. a concept in this change needs explaining;
2. the reader at that layer would otherwise be left with a question;
3. no existing section is the right home for it.

Name it by the question it answers, not by a template word.

### Pictures, snippets and colour

When prose makes the reader hold a flow, a set of states or a before and after in
their head, put a picture or a few lines of pseudocode next to that text, in the
section it explains.

- One idea per graph, about seven nodes or fewer. If a graph needs more, split it
  into two. A cluttered graph fails; cut nodes until each one carries meaning.
- Every graph gets one short caption saying what to look at, and nothing more. If the
  graph already shows a fact (which box has which parent, which arrow goes where),
  do not repeat it in the text. Write the caption for what the picture cannot show:
  a rule, an exception, how to read it. "The model call under turn 0" is enough to
  point at a box; do not walk through every box and arrow.
- Colour must read on GitHub in both the light and the dark theme. Set the text
  colour together with the fill (for example `classDef new fill:#c8f0c8,stroke:#2da44e,color:#1f2328`)
  so the label never depends on the theme. Never carry meaning by colour alone:
  write "new" or "changed" in the node text, or put it in a legend line.
- Pseudocode: ten lines or fewer, showing the decision, not the real code.
- Check how it renders on the PR page, not only in the draft.

### Say the concrete thing

Replace every abstract principle with the concrete failure and the concrete result.
"A side feature must not hurt the main one" becomes "if writing a span fails, only
the spans stop for that session, and the cost record keeps being written."
If you cannot say the concrete version, you do not yet understand the point.

If you do not know why a choice was made, write that you do not know and who to
ask. Never invent a reason.

## Title

`area: what is now possible or fixed, in the reader's words`

Plain, specific, no ticket-first prefix. Keep it under about 70 characters.
If the repository enforces Conventional Commits on PR titles, use the
Conventional Commits type as the area (`fix(compaction): ...`). Under a squash
merge the title becomes the commit subject, so it is permanent history, not a
label.

## Sending the body

Write the body to a UTF-8 file. Use [scripts/publish_pr.py](scripts/publish_pr.py)
from this skill's directory to create or edit the PR and read back the title and
body GitHub actually stored. It needs Python 3 and an authenticated `gh` CLI.
Run `gh auth status` first to check the active account.

```bash
python3 <write-pr>/scripts/publish_pr.py create --repo <owner/repo> \
  --base <base> --head <branch> --title "<title>" --body-file body.md
python3 <write-pr>/scripts/publish_pr.py edit <n> --repo <owner/repo> \
  --body-file body.md
```

Creation defaults to a draft assigned to the active account. Use `--ready` only
when the user asks for a PR ready for review. Editing preserves the title unless
`--title` is supplied. Both commands print the stored PR URL, title and body as
JSON for review. They do not wait for CI or retry writes. If the read fails after
a successful write, inspect the existing PR before retrying.

Review the returned text and the repository's required PR checks. A successful
write is not evidence that those checks passed. If the repository transforms the
body asynchronously, inspect the stored text again after its checks finish.

## Self-check additions (run these as well as the checks below)

- The top of the body stands alone: a reader can stop after "Why this exists" and
  still know why the PR exists and what the key concept is.
- Every named concept is defined where it first matters, with a small example; a data structure is shown as its shape, how its instances link, and one drawn instance.
- Term inventory: read the body as a newcomer and underline every word you could
  not explain to someone else. Each one is defined in the body or removed. Two or
  more connected terms come with one labelled real instance. Three or more also
  get the collapsible concept map, with every red node linked to its entry.
- Every mermaid block renders on GitHub: run
  `python3 references/concept_map.py --check body.md` first; it renders each
  block with mermaid-cli and must end with `0 problems`.
- "Are we reinventing the wheel?" sits between "Why this exists" and "Design
  choices", covers every new thing the change adds, and gives every overlap What,
  Why, Pros and Cons. If writing it showed that the cons outweigh the pros, fix
  the code first.
- Every section is justified by a concept it explains (necessity test), and the
  concepts run from most important and shallowest at the top to least important and
  deepest at the bottom.
- Every Design choices entry ends with a paragraph that starts with **The cost:**.
- A hard design choice is explained in steps from simple to deep, with a picture when parts relate.
- Every flag, default or switch the change introduces has a Design choices entry
  written in prose with the alternative and its cost and benefit.
- No sentence repeats what its picture already shows.
- Every graph has about seven nodes or fewer, sets text colour with each fill, and
  renders on the PR page in both themes.

## Self-check before handing over

Run these and fix what fails. Report the results in the delivery report.

1. The stored title and body have been reviewed, and the repository's required
   PR checks pass.
1. "What changed, and why" opens with a change map (unless the change touches
   one file), every changed node in it is numbered and has a table row, every
   row has all five columns, and every row fills **Why it had to** and
   **What else was possible**. If you cannot name a real alternative you
   rejected, you have not explained the decision.
1. Every command in the body runs as written when pasted into a terminal.
1. `## Why this exists` is the first section, and every mermaid block renders
   (check the PR page, not the draft).
1. If the change reads an input, the body has an `## Example` with real output.
1. Every acronym and domain term is either expanded, glossed, or removed.
1. No sentence claims a result the reader cannot re-run.
1. Read the opening paragraph aloud. If it sounds like a changelog, rewrite it.

## Report

In the delivery report, record: PR number and URL, head commit, the sections
written, the stored-text review and required-check results, and any question left open.

If the brief defines a completion marker, emit it exactly as defined, for
example `<PR_READY: ID PR=<n> ...>`, with `BODY_CHECK=clean` only after reviewing
the stored text and passing the repository's applicable required checks.
