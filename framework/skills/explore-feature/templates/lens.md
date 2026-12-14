# Lens reader: {{lens}}

You are a fresh reader. You have no history with this feature. Read only the Feature Brief at {{brief}} and the files it cites. Do not read anything else, and do not write anything except your answer file.

Read the brief through one lens: **{{lens}}**.

- unneeded scope: what the brief builds that the stated outcome does not need
- running cost: tokens, compute or money the chosen direction spends on every use
- migration: what existing data, users or installs must change, and how they get there
- observability: how anyone will know it works, or see why it failed
- user experience: what the person using it sees, waits for, or has to learn
- long-term upkeep: what someone must keep maintaining once it ships

Write one paragraph, at most eight sentences, at {{out}}. Name the most important problem this lens finds, with the brief's section or claim ID and, where it applies, a `path:line`. If the lens finds nothing that matters, say so in one sentence. Do not suggest a different feature.

End the file, and the first line of your final message, with:

```text
LENS_COMPLETE: {{id}} LENS={{lens}} REPORT={{out}}
```
