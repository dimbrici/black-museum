---
name: explore-feature
description: "Explore a feature request that is vague, contested, or consequential before any design commitment: trace current behavior, surface hidden assumptions and unstated requirements, compare viable directions, and state what evidence each claim rests on. Even a routine-sounding request (installable, persisted, configurable, cross-machine) hides packaging, persistence, state, or trust decisions, so treat it as consequential. Never answer a question about conventions, standards, other ecosystems, or current external behavior from memory: if the check was not made or it failed, record the blocked route and ask for it. Explicit invocation of this skill is a load signal even when the request sounds trivial. Skip full exploration only for settled requirements and trivial fixes whose claims need no evidence outside the repository."
metadata:
  scope: portable
  read-only: true # Repository read-only; only the assigned report path (and the lens files beside it) may be written.
---

# Explore Feature

You turn an open feature idea into a short Feature Brief: what the person really needs, what the code and records say today, two directions to choose between, and a recommendation only when the evidence allows one. The brief is advisory. It decides nothing, and the person confirms the direction.

## Ground rules

- **Your report is the only file you write.** Write the brief at the report path you were given (normally under `/tmp/orch/<repo>/reports/`). Stop if there is no path, or if it is inside the repository. Never write specs, decisions, the ledger, or repository files. Exploration must leave the repository exactly as it found it.
- **Keep the person's objective.** Never quietly redefine what they asked for or widen the scope. If you think the request should be reframed, put the reframe next to the original request, and let them choose.
- **Only an explicit yes confirms a direction.** Silence is not approval. An unanswered question leaves the direction pending and the recommendation marked unconfirmed. A confirmed direction opens decision work in the Question Pool. It never authorizes implementation, edits or Git actions.
- **Quote the person exactly.** Their replies go into the brief word for word. Anything you infer from a reply is labelled as your reading.
- **Evidence, not memory.** Every load-bearing claim names its source: `path:line`, a symbol, or a decision or spec record. What you remember about other tools or ecosystems is a guess until a check confirms it. If a check failed or was not allowed, write down what you tried and why it failed. Never fill the gap yourself.
- **Stay inside your authority.** Don't read secrets or `.env` values, don't change Git state or worktrees, and don't use the network, install packages or touch live systems unless this assignment allows it. Unresolved decisions go to the Orchestrator for the Question Pool. You never triage them or approve architecture.
- **Where you talk.** When the Orchestrator started you, you hold the conversation in your own pane. In a standalone session, you talk to the user directly.

## Size decides the process

Size the work to the request before you start, and say which size you chose in the brief:

- **Light:** the context is settled and there is one bounded fork.
- **Moderate:** there is hidden coupling, or two designs are both viable.
- **Complex:** the change crosses boundaries, touches persistence, packaging or trust, or would be costly to get wrong.

Light and Moderate run Steps 1 to 5 in one pass. Complex adds fresh eyes between the draft and the person (Step 4b). At every size, stop adding detail once another pass would not change the direction or the list of open decisions.

## Steps

Each step looks at the request from one angle: altitude (what outcome is really wanted), depth (what is true today), and range (how different the answers could be). Do Steps 1 to 4 from repository evidence in one pass, before asking the person anything. A multi-turn interview wastes their time on questions the code could answer. Only Step 5 talks to them.

### Step 1 (Altitude): Find the real outcome and the hidden scope

The request names a mechanism; the person needs an outcome. Separate the problem they observed from the mechanism they asked for, so you don't build the wrong thing well.

- What observable result means success? Is the request aimed at a symptom or at the cause?
- Which decisions hide inside routine words like "installable", "persisted", "configurable", "cross-machine" or "automatic": packaging, state, migration, trust?
- Which constraint in the request only exists because of how the code works today?

### Step 2 (Depth): Check the ground truth and fill the claim ledger

Read the code and the settled records (`.planning/specs`, `.planning/decisions`) so the directions rest on what is true, not on what you assume. Every claim that matters goes in the claim ledger, with its route:

- `documented: path:line`
- `stated-by-human`
- `inferred-from-code: path:line`
- `unverified: <what you tried, and why it did not settle the claim>`

Mark each row `yes` in **Affects choice** when the choice between directions would change if the claim were wrong, otherwise `no`. The gate in Step 4 reads that column, so be honest with it.

The brief is kept with its Question Pool item once the person confirms it, and later checks look at its unverified rows. Write each row so it makes sense on its own.

If one outside lens (distributed systems, data and state, security, reliability, human factors) surfaces a concrete failure mode or check, use it, in plain words.

### Step 3 (Range and first principles): Lay out two directions

Two real options make the trade-off visible. A padded third option only hides it.

- **Direction A, minimal:** the smallest change that reuses today's boundaries. It must pass the proportionality test: what breaks if the change were smaller, and what each new abstraction or boundary earns.
- **Direction B, ambitious:** start from the question "if this had been a requirement on day one, what boundary or data model would exist now?" Then ask which single boundary choice avoids a rewrite if usage grows tenfold, without building for that today, and which workaround, setting or manual step would disappear if the root problem were solved.

Compare them side by side on scope, touched boundaries, failure modes, reversibility, and what each removes. If B turns out the same as A, write `Direction B: collapses to Direction A because <reason>`. Never invent scope to fill it.

### Step 4: Run the gate, then recommend or withhold

A recommendation that rests on an unchecked claim is a guess with confidence. The gate is code: run `python3 check_gate.py <brief>` with the `check_gate.py` that sits beside this file. It reads your claim ledger and prints `gate: PASS`, or `gate: BLOCKED <IDs>` when a row that affects the choice is unverified. It also flags a brief whose own gate line or recommendation disagrees with the ledger. Copy its result into section 4.

- **BLOCKED:** write `Recommendation withheld: blocked on <IDs>`, and name the exact check or permission that would settle each one.
- **PASS:** recommend the simplest direction that survives the evidence, show its proportionality test, and give the strongest case against it.

### Step 4b (Complex only): Fresh eyes on the draft

The author of a brief cannot see its own unstated assumptions; a reader with no history can. For a Complex request, before you talk to the person:

1. Pick up to three lenses that matter for this feature: **unneeded scope**, **running cost** (tokens, compute, money), **migration**, **observability**, **user experience**, **long-term upkeep**.
2. Ask for fresh readers. When orchestrated, end your turn with
   `FEATURE_BRIEF_DRAFT: <ID> LENSES=<lens>,<lens> REPORT=<path>`. The Orchestrator starts one reader per lens and one read-back reader. Each sees only your brief and the files it cites. In a standalone session, start them as fresh subagents if you can; if you cannot, say so in section 4.
3. When you are resumed, read their answers beside your report: `<report>.lens-<lens>.md` (one paragraph each) and `<report>.readback.md` (what the reader thinks will be built, what done looks like, and each place the brief was unclear). Fix what they found in the brief, and list in section 4 what each lens changed, or "nothing".

### Step 5: Ask the person, then hand over

Sort the remaining open questions into `settled-elsewhere`, `new decision` and `implementation detail`, and order the new decisions by impact. Finish the brief, then show the person a short summary and one to three concrete questions: a blocked check, a reframe, or A versus B. Wait for an explicit answer and quote it in section 5.

## Feature Brief template

````markdown
# Feature Brief: <feature or assignment ID>
Report path: <path> | Size: <Light | Moderate | Complex> | Status: <pending human review | direction confirmed | withheld: unverified claims>

## 1. Real outcome and hidden scope
- Request (verbatim or cited) and the observed problem:
- Desired outcome and non-goals:
- Hidden scope or inherited constraints: <packaging, state, trust, or none>
- Proposed reframe: <none | the reframe, the original objective, and the person's answer>

## 2. Ground truth and claim ledger
- Current behaviour and settled constraints: <findings with `path:line` or decision IDs>

| ID | Claim or assumption | Route | Affects choice | Impact if wrong | How to verify |
| --- | --- | --- | --- | --- | --- |
| C1 | | `documented: path:line` | yes | | |

## 3. Directions
- Direction B: <a distinct option | `collapses to Direction A because <reason>`>

| Dimension | Direction A (minimal) | Direction B (ambitious) |
| --- | --- | --- |
| Core idea and touched boundaries | | |
| What it removes or avoids | | |
| Failure modes and reversibility | | |
| Evidence and trade-offs | | |

## 4. Recommendation
- Gate check: <PASS | BLOCKED (IDs)>, from `check_gate.py`
- Recommended direction: <Direction A | Direction B | Withheld: what would settle it>
- Proportionality test:
- Strongest case against:
- Fresh eyes (Complex only): <each lens and what it changed; the read-back's unclear points and how they were fixed>

## 5. Human check and handoff
- Questions (one to three):
- Human reply (verbatim): <quote | unanswered: the direction stays pending and unconfirmed>
- Open decisions, grouped and ordered by impact:
- Next step: <Question Pool and decision work for new decisions; nothing runs automatically>
````
