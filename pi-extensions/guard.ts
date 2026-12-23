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

import { decide } from "./lib/guard.mjs";
import { inOwnFolder } from "./lib/own-folder.ts";

const ORCHESTRATOR_NAME_RE = /^orchestrator(-[a-z0-9]+)*$/;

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

  pi.on("tool_call", async (event, ctx) => {
    const role = roleOf();
    if (!role) return undefined;
    const input = event.input as { path?: unknown; file_path?: unknown };
    const writes = event.toolName === "edit" || event.toolName === "write";
    const ownFolder = role === "orchestrator" && writes && inOwnFolder(ctx.cwd, String(input?.path ?? input?.file_path ?? ""));
    return decide({ role, toolName: event.toolName, input, ownFolder }) ?? undefined;
  });
}
