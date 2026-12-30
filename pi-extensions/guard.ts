/**
 * The worker guard: refuse the tool calls that orchestrated workers must not make.
 *
 * The executor card and the house rules said "do not push, merge or reset" and "do not
 * read secret files". That was advice; this makes it a refusal. The rules are in
 * ./lib/guard.mjs; this file only registers the flag and the `tool_call` hook.
 *
 * It does nothing unless the session was started with `--orch-role <role>` or is the
 * Orchestrator. Every file here loads into every pi session, including interactive ones,
 * and those are left alone.
 */

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

import { decide } from "./lib/guard.mjs";
import { inOwnFolder } from "./lib/own-folder.ts";
import { isWaitingPlan } from "./lib/plan.ts";
import { isOrchestrator } from "./lib/run-identity.mjs";

export default function (pi: ExtensionAPI) {
  pi.registerFlag("orch-role", {
    description: "Orchestrated worker role; turns on the worker guard",
    type: "string",
    default: "",
  });

  // The Orchestrator is the session that pi or herdr calls orchestrator[-x], the same test that
  // hands out the rulebook and the Orchestrator's tools. herdr is a process to start, so it is asked once per prompt.
  let orchestrator: boolean | undefined;
  pi.on("before_agent_start", async () => {
    orchestrator = undefined;
  });

  function roleOf(): string {
    const flag = pi.getFlag("orch-role");
    if (typeof flag === "string" && flag) return flag;
    orchestrator ??= isOrchestrator(pi);
    return orchestrator ? "orchestrator" : "";
  }

  pi.on("tool_call", async (event, ctx) => {
    const role = roleOf();
    if (!role) return undefined;
    const input = event.input as { path?: unknown; file_path?: unknown };
    const writes = event.toolName === "edit" || event.toolName === "write";
    const path = String(input?.path ?? input?.file_path ?? "");
    const mayEdit = role === "orchestrator" && writes && (inOwnFolder(ctx.cwd, path) || isWaitingPlan(ctx.cwd, path));
    return decide({ role, toolName: event.toolName, input, mayEdit }) ?? undefined;
  });
}
