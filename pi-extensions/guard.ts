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

export default function (pi: ExtensionAPI) {
  pi.registerFlag("orch-role", {
    description: "Orchestrated worker role; turns on the worker guard",
    type: "string",
    default: "",
  });

  pi.on("tool_call", async (event) => {
    const role = pi.getFlag("orch-role");
    const verdict = decide({
      role: typeof role === "string" ? role : "",
      toolName: event.toolName,
      input: event.input,
    });
    return verdict ?? undefined;
  });
}
