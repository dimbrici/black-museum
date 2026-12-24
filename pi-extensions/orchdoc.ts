import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { isOrchestrator } from "./lib/run-identity.mjs";

// Injects the orchestrator rulebook into the system prompt on every turn,
// but ONLY for the Orchestrator session. Every other session (workers,
// reviewers, researchers, discussion participants, ...) gets nothing.
// Three documents are appended in order, each under its own sentinel line
// naming its path: the Orchestrator role document, the shared house-rules
// skill (SKILL.md), and its approval-required reference. A missing or
// unreadable document is replaced by a WARNING line; the others still load.
//
// The files are read fresh from disk every turn, so editing
// .planning/orch/roles/orchestrator.md or .planning/orch/skills/house-rules/
// takes effect on the Orchestrator's very next prompt — no /reload and no restart
// needed. /reload is only required when this extension file itself changes.
//
// Who the Orchestrator is comes from lib/run-identity.mjs, which also asks herdr: the live
// Orchestrator often has no pi session name, and a check on that name alone silently
// skipped the rulebook on every turn.

/** Injected in this order, after the Orchestrator's system prompt. */
const DOCS: { title: string; path: string }[] = [
  { title: "Orchestrator rulebook", path: ".planning/orch/roles/orchestrator.md" },
  { title: "House rules", path: ".planning/orch/skills/house-rules/SKILL.md" },
  {
    title: "House rules: approval-required list",
    path: ".planning/orch/skills/house-rules/references/approval-required.md",
  },
];

export default function (pi: ExtensionAPI) {
  pi.on("before_agent_start", async (event, ctx) => {
    if (!isOrchestrator(pi)) return undefined; // inject nothing

    let systemPrompt = event.systemPrompt;
    for (const doc of DOCS) {
      const sentinel = `\n\n# ${doc.title} (${doc.path}, re-read this turn)\n`;
      const path = join(ctx.cwd, doc.path);
      try {
        const text = readFileSync(path, "utf8").trim();
        if (!text) throw new Error("empty");
        systemPrompt += `${sentinel}${text}`;
      } catch {
        // Doc missing/unreadable/empty: say so rather than silently running unruled.
        systemPrompt += `${sentinel}[orchdoc] WARNING: could not read ${path}`;
      }
    }
    return { systemPrompt };
  });
}
