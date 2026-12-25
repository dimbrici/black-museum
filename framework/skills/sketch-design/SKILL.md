---
name: sketch-design
description: Design with diagrams, not only with measurement. Map today's code as a clickable component diagram, play what-if regroupings (proposals) and compare their dependency-rule violations, sketch a not-yet-written design as stub files so the same viewer draws it, and overlay CRAP and mutation colours from .metrics/. Use when a structural question needs a picture: how a repo is layered, which modules depend on what, what a proposed regrouping would fix, or what a design would look like before it is built. Drives the external uml-viewer engine; holds a scanner for Markdown, YAML and shell trees.
metadata:
  scope: portable
  read-only: true
---

# Sketch Design

A diagram is a design tool: draw the structure, change it on paper, and see the violations move before any code moves. The engine is uml-viewer; this skill holds the conventions and one extra scanner, and does not vendor the engine.

## Boundaries

- Read-only on the code. The only files it writes are the policy (`.uml/policy.json`), the page (`.uml/uml.html`, best left out of git), and stub trees in a scratch or plan directory.
- It never moves code to match a picture. "Make the code match" is a separate, authorized refactoring.
- It does not run the project's tests. Colours come from snapshots `measure-code` already wrote.

## The engine

Use whichever uml-viewer the environment provides (a uml-viewer skill, or a checkout of it). Call its directory `<uml-viewer>`; it must contain `scripts/uml.py`. If none is available, say so and stop; do not install one unasked.

```bash
python3 <uml-viewer>/scripts/uml.py REPO                 # code: writes REPO/.uml/policy.json and REPO/.uml/uml.html
python3 md_uml.py ROOT --uml-viewer <uml-viewer> \
        --policy P.json --out O.html [--include DIR ...] # a Markdown/YAML/shell tree, such as an agent framework
```

`md_uml.py` (beside this file) adds a `framework` scanner: one module per skill directory or other file, the component taken from `metadata.scope` when declared and otherwise from the directory, and an edge for every literal reference (a file name, `skills/<name>`, a back-ticked skill name, a role card's `skills:` entry). A Python import of a scanned file is an edge: of the file beside the importer, or else of the only file with that name. TypeScript and `.mjs` files are modules too: their relative imports are edges, a file name they hold in a string is an edge, and a name in a comment is not. A doc with the same name as a code file joins its module. `--include` limits the walk to the named folders under ROOT.

Both scanners write the same IR JSON with `--ir`. `ir_to_mermaid.py` (beside this file) turns that IR into one Mermaid flowchart, for a PR body or any Markdown page that cannot embed the page:

```bash
python3 md_uml.py framework --uml-viewer <uml-viewer> --policy P.json --out /tmp/h.html --ir /tmp/head.json
# optional, for --base-ir: scan the base revision the same way from a worktree
git worktree add /tmp/basewt origin/main
python3 md_uml.py /tmp/basewt/framework --uml-viewer <uml-viewer> --policy P.json --out /tmp/b.html --ir /tmp/base.json
git worktree remove --force /tmp/basewt
python3 ir_to_mermaid.py /tmp/head.json --base-ir /tmp/base.json --focus $(git diff --name-only origin/main)
```

For code, replace the first scan with `python3 <uml-viewer>/scripts/uml.py REPO --ir /tmp/head.json`. Flags: `--focus` takes repository paths and keeps the modules they name plus their direct neighbours; `--max-nodes` (default 25) drops neighbours first and says how many it left out; `--policy` overrides the levels stored in the IR. Edges that break the dependency rule are red and labelled `violates`; with `--base-ir`, new edges are labelled `new` and removed ones are dashed.

## Modes

### Map

Draw today's structure. Rank `levels` from what the code is, inner first: pure rules and entities, then use cases and services, then frameworks, I/O, UI and composition roots. Read a few files of each component before ranking it, and state the ranking in one line so it can be corrected. Do not invent layers in the real diagram; a grouping that is not in the directories is a proposal. Report the components, the dependency flow, each violation as `from → to`, and any cycles.

To put a map of a change into a PR or any Markdown page, use the Mermaid output of `ir_to_mermaid.py` (see "The engine"); the interactive page stays the place to explore.

### What-if

Write each regrouping as a named entry in the policy's `proposals` (layers inner first; see `policy.example.json`), rebuild, and compare: violations before and after, and which modules end up unassigned. Each proposal layer is one rank, so dependencies inside one group are not checked; say so when it matters. Keep existing proposals when editing the policy, and add one only when asked.

### Sketch

Draw a design that does not exist yet. Write a small generator that emits the target layout as stub files: each stub holds only the front matter, section headings and references the real file is meant to have. Keep the whole design in one table in that generator so it is reviewed in one place, write the stubs to a git-ignored directory, and scan them with the same viewer and a target policy. A sketch that shows zero violations is evidence for a plan, not proof the port will reach it; measure the real tree as each slice lands.

### Overlay

When `.metrics/` holds crapper and mutator snapshots, the viewer colours boxes automatically (CRAP grade and killed ratio). With no snapshots the boxes are grey; ask `measure-code` for them rather than running the tools here.

## Deliver

The page is one self-contained HTML file: publish or attach it, or leave it at `.uml/uml.html` with how to open it. Committing `.uml/policy.json` is worthwhile, because it records the architecture decisions. Follow the page with the few findings it cannot state on its own.

## Uses

- `measure-code` for the overlay's numbers.

Judging a finding, and moving code to match an accepted proposal, belong to whoever assigned the sketch; this skill only draws.
