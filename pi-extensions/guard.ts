/**
 * The worker guard: refuse the tool calls that orchestrated workers must not make.
 *
 * The executor card and the house rules said "do not push, merge or reset" and "do not
 * read secret files". That was advice; this makes it a refusal. The rules are in
 * ./lib/guard.mjs; this file only registers the flag and the `tool_call` hook.
 *
 * It does nothing unless the session was started with `--orch-role <role>`. Every file
 * here loads into every pi session, including interactive ones, so without the flag the
 * hook returns at once and blocks nothing.
 */

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

import { existsSync } from "node:fs";
import { join } from "node:path";

import { decide, fastTrackOpen } from "./lib/guard.mjs";

const ORCHESTRATOR_NAME_RE = /^orchestrator(-[a-z0-9]+)*$/;
const OPEN_ROUTES = "framework/helpers/open_routes.py";
const OPEN_ROUTES_INSTALLED = ".planning/orch/roles/open_routes.py";
const MODELS = ".planning/orch/roles/models.yaml";

export default function (pi: ExtensionAPI) {
  pi.registerFlag("orch-role", {
    description: "Orchestrated worker role; turns on the worker guard",
    type: "string",
    default: "",
  });

  // The Orchestrator is the session named orchestrator[-x], not one started with the flag.
  function roleOf(): string {
    const flag = pi.getFlag("orch-role");
    if (typeof flag === "string" && flag) return flag;
    try {
      const name = pi.getSessionName()?.trim().toLowerCase() ?? "";
      return ORCHESTRATOR_NAME_RE.test(name) ? "orchestrator" : "";
    } catch {
      return "";
    }
  }

  // True only when every open package is low-risk. Any doubt (no helper, no answer, an
  // unknown route) is false, so the Orchestrator then hands the edit to a worker.
  async function fastTrack(cwd: string): Promise<boolean> {
    const helper = [join(cwd, OPEN_ROUTES_INSTALLED), join(cwd, OPEN_ROUTES)].find((p) => existsSync(p));
    if (!helper) return false;
    try {
      const res: any = await pi.exec("python3", [helper, join(cwd, MODELS), cwd], { timeout: 15000 });
      if (Number(res?.code ?? 1) !== 0) return false;
      return fastTrackOpen(JSON.parse(String(res.stdout)).open);
    } catch {
      return false;
    }
  }

  pi.on("tool_call", async (event, ctx) => {
    const role = roleOf();
    if (!role) return undefined;
    const input = event.input;
    // Only the calls the rule can refuse need the (slower) route lookup.
    const orchestratorCall = role === "orchestrator" && ["edit", "write", "bash"].includes(event.toolName);
    const verdict = decide({
      role,
      toolName: event.toolName,
      input,
      fastTrack: orchestratorCall ? await fastTrack(ctx.cwd) : false,
    });
    return verdict ?? undefined;
  });
}
