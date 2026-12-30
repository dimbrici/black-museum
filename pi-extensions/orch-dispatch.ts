/**
 * Orchestrator dispatch tools: start a worker on the model its role is assigned,
 * watch it, and stop it cleanly.
 *
 * WHY THIS EXISTS. On 2026-10-01 the Orchestrator hand-typed
 * `herdr agent start <name> --kind pi --pane <pane>` seven times without pinning a
 * model. Every one silently came up on pi's default model instead of the routing
 * assignment, and one of them was a reviewer running the same model family as the
 * executor it was judging. Remembering is not a control. This tool reads
 * `.planning/orch/roles/models.yaml` through the shared
 * `routing_lookup.py`, verifies the provider with `pi auth check`, pins `--model`
 * explicitly, and reads the chosen model back out of the live pi session. There is
 * no default role and no fallback provider: an unassigned role is an error.
 *
 * It also collapses the rest of the hand-run dance: create the tab, refuse to
 * clobber a live agent, submit the brief, arm a watch-only relay that settles when the
 * worker's session writes its result (see orch-report.ts), and confirm the agent
 * actually started a turn.
 *
 * Tools are registered only in the Orchestrator's session, because the Orchestrator is
 * the sole control plane and a worker must not dispatch workers. They also refuse to run
 * in a session that has lost the name since.
 */

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
// CO-LOCATION REQUIREMENT: this file and ./lib/ must travel together. A copy of
// orch-dispatch.ts without its sibling ./lib/ fails at import time. Never copy
// one without the other (this bit a second .pi home that holds extensions without lib/).
import { registerPackageTools } from "./lib/package-tools.ts";
import { whenOrchestrator } from "./lib/run-identity.mjs";
import { registerSweepTool } from "./lib/sweep-tool.ts";
import { registerWorkerTools } from "./lib/worker-tools.ts";

export default function (pi: ExtensionAPI) {
  whenOrchestrator(pi, () => {
    registerWorkerTools(pi);
    registerSweepTool(pi);
    registerPackageTools(pi);
  });
}
