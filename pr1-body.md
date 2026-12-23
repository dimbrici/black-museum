## Why this exists

You ask for a rate limiter whose message reads `retry after 2.0s`. The finished work prints `retry after 2.0 s`, with a space. The worker's tests pass, the reviewer says OK, and the change is merged with the wrong text.

This happened in a trial run. Nobody misread your request: the worker and the reviewer never saw it. They only saw the **contract**, the list of claims the orchestrator writes from your request. The orchestrator had added the space there, the worker obeyed, and the reviewer confirmed that the code matched the contract.

The missing thing is your own words, unchanged, next to that contract.

### What a request file is

The **request** is every message you typed before the work was opened. Code saves it as a plain list, beside the file that holds the contract:

```text
.planning/ledger/
  T1.package.yaml     ← the contract: claims in the orchestrator's words
  T1.request.json     ← the request: ["print `rate limited: retry after <N>s`", ...]
```

The **brief** is the text a worker or reviewer starts from. It now shows both, and says which one wins:

```text
# Package T1: review brief
## What the human asked for, in their own words
> When limited, print `rate limited: retry after <retry_after:.1f>s`     ← request
## Contract
- C4: when limited it prints "rate limited: retry after <N>.1f s"        ← contract, with the mistake
```

This change saves the request in code, prints it above the contract, and tells the worker and the reviewer that your words win when the two differ.

## Are we reinventing the wheel?

- **`lib/request.ts`, the saved request.**
  - **What:** `pi` already keeps every message in its session file.
  - **Why:** the brief is built by a Python program that knows the package, not the session. The session file also holds all tool calls and replies.
  - **Pros:**
    - **It stays with the work:** a new session can still build the same brief.
    - **It is only your words:** nothing has to be filtered again by each reader.
  - **Cons:** the words are stored twice on your disk. The file is never committed, because `.planning/ledger/` is ignored by git.

## Design choices

### Why code copies the words, and not the orchestrator

The simplest alternative is one more field that the orchestrator fills in with your request. That is the step where the space crept in.

- **No retyping:** code reads the messages from the session, so nothing can be reworded.
- **No extra effort:** the orchestrator doesn't have to remember it.

**Price:** code can't tell which messages matter, so it takes all of them. That leads to the next choice.

### Why every message, with a limit of 12,000 characters

The alternative is only the last message, or only the first. A request often spreads over several: "add this", then "and use seconds, not minutes".

- **Nothing is guessed away:** the brief says that the package may cover only part of the text.
- **Later wins:** when two messages differ, the newer one counts.
- **The brief stays readable:** past 12,000 characters it prints the newest messages, says how many are left out, and names the file.

**Price:** a long conversation makes a longer brief. The limit is a chosen number, not a measured one.

### Why the file is written once

It could be refreshed every time the work goes on. Then a later, unrelated message would change what the reviewer judges.

- **Fixed target:** the worker and the reviewer read the same request.
- **Corrections still work:** opening a corrected package keeps the old words and adds the new ones.

**Price:** if you change your mind halfway, the orchestrator has to open a corrected package. Telling it in chat isn't enough.

| Choice | Chosen | Main alternative | Why |
| --- | --- | --- | --- |
| Who copies | code | the orchestrator | no rewording |
| How much | all messages, newest 12,000 characters shown | only the last one | requests spread over messages |
| When | once, at opening | refreshed each time | one fixed target |

## What you can learn here

- **A summary hides its own mistakes.** Everyone who works from the summary agrees with it. Only someone holding the original can see the difference.
- **Checking against the wrong source looks like success.** The reviewer did its job here: the code did match the contract.

## What changed, and why

```mermaid
flowchart LR
  H["your messages"] -->|"text"| O["orch_open / orch_run"]
  O -->|"messages"| R["1 lib/request.ts (new)"]
  R -->|"ID.request.json"| B["2 build_brief.py (changed)"]
  P["package file"] -->|"contract"| B
  B -->|"brief"| W["3 worker and reviewer texts (changed)"]
  classDef new fill:#b6e3b6,stroke:#1b5e20,stroke-width:3px,color:#000
  classDef changed fill:#ffe08a,stroke:#8a6d00,stroke-width:3px,color:#000
  classDef same fill:#e6e6e6,stroke:#555,stroke-width:2px,color:#000
  class R new
  class B,W changed
  class H,O,P same
```

🟩 new, 🟨 changed, ⬜ as before. `orch_open` and `orch_run` each gained one call. Start with box 1.

| # | Part | What changes | Why it had to | What else was possible |
| --- | --- | --- | --- | --- |
| 1 | `lib/request.ts` (new) | Saves what you typed, once per package. Automatic messages from workers are left out. | Worker events also arrive as user messages, and would look like your words. | Let the orchestrator copy it. See [the first choice](#why-code-copies-the-words-and-not-the-orchestrator). |
| 2 | `build_brief.py` | Prints your messages above the contract, as quotes. | The worker and the reviewer only see the brief. | Give them only the path to the file, which they may never open. |
| 3 | Worker and reviewer texts | Your words win over the contract. The worker reports a difference, quoting both. | Two sources that disagree need a rule. | Stop and ask you each time, which would halt work over a space. |

`orch_run` saves the request too, because a planner can write package files without `orch_open`. Low-risk work has no reviewer, but its worker gets your words as well.

## Example

Three messages of 9,000 characters each, so the limit is reached. The brief then holds:

```text
2 earlier message(s) are left out here. Read them first: .planning/ledger/T1.request.json in <repo>.

> cccccccc…
```

`test_a_long_history_keeps_the_newest_words_and_names_the_rest` keeps this example true. Without a request file the section is left out, so older packages still work.

## How to check it yourself

```bash
python3 -m pytest -q framework/helpers/tests/test_build_brief.py -k "request or history"
node --test pi-extensions/test/request.test.mjs
```

Both end without failures. To see one fail, delete the `!text.startsWith(EVENT)` condition in `pi-extensions/lib/request.ts` and run the second command again.

## Limits and open questions

- **The worker can still ignore your words.** This change puts them in front of it. The follow-up, `feat/reviewer-writes-cases`, makes the reviewer test them.
- **Secrets you paste into the chat** now also sit in the request file and in the brief. Both stay on your machine and out of git.
- **The design left open which messages to copy.** This change answers "all of them before opening". If long conversations confuse workers, that is the rule to revisit.

## Risk and rollback

The main risk is a worker that builds more than the package covers, because it now sees the whole request. The brief says that the objective and the contract limit the work. Reverting the commit is enough; leftover request files are ignored.
