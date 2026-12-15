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

import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { decide, fastTrackWhy } from "./lib/guard.mjs";

const ORCHESTRATOR_NAME_RE = /^orchestrator(-[a-z0-9]+)*$/;
const OPEN_ROUTES = "framework/helpers/open_routes.py";
const OPEN_ROUTES_INSTALLED = ".planning/orch/roles/open_routes.py";
const FAST_TRACK_CHECKS = ".planning/ledger/fast-track.checks.json";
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

  // Whether every open package is low-risk, and if not, why: the refusal repeats the reason so
  // the Orchestrator knows what to do. Any doubt (no helper, no answer, an unknown route) closes it.
  async function fastTrack(cwd: string): Promise<{ open: boolean; why: string }> {
    const closed = (why: string) => ({ open: false, why });
    const helper = [join(cwd, OPEN_ROUTES_INSTALLED), join(cwd, OPEN_ROUTES)].find((p) => existsSync(p));
    if (!helper) return closed("the route helper (open_routes.py) is not installed here, so the route cannot be read");
    try {
      const res: any = await pi.exec("python3", [helper, join(cwd, MODELS), cwd], { timeout: 15000 });
      if (Number(res?.code ?? 1) !== 0) return closed("the route lookup failed, so the fast track is closed");
      const parsed = JSON.parse(String(res.stdout));
      const why = fastTrackWhy(parsed.open, parsed.why);
      return why === null ? { open: true, why: "" } : closed(why);
    } catch {
      return closed("the route lookup failed, so the fast track is closed");
    }
  }

  // The tree the index would commit, and the tree the last gate passed. Any error means no pass.
  function fastTrackGate(cwd: string): { staged: string | null; passed: string | null } {
    let staged: string | null = null;
    let passed: string | null = null;
    try {
      staged = execFileSync("git", ["write-tree"], { cwd, encoding: "utf8", timeout: 15000, stdio: ["ignore", "pipe", "ignore"] }).trim() || null;
      const gate = JSON.parse(readFileSync(join(cwd, FAST_TRACK_CHECKS), "utf8"))?.gate;
      if (gate?.result === "PASS" && typeof gate.commit === "string") passed = gate.commit;
    } catch {
      // no tree or no readable record: no pass
    }
    return { staged, passed };
  }

  pi.on("tool_call", async (event, ctx) => {
    const role = roleOf();
    if (!role) return undefined;
    const input = event.input;
    // Only the calls the rule can refuse need the (slower) route lookup.
    const orchestratorCall = role === "orchestrator" && ["edit", "write", "bash"].includes(event.toolName);
    const track = orchestratorCall ? await fastTrack(ctx.cwd) : { open: false, why: "" };
    const gated = track.open && event.toolName === "bash" && /\bcommit\b/.test(String((input as any)?.command ?? ""));
    const verdict = decide({
      role,
      toolName: event.toolName,
      input,
      fastTrack: track.open,
      fastTrackReason: track.why,
      fastTrackGate: gated ? fastTrackGate(ctx.cwd) : undefined,
    });
    return verdict ?? undefined;
  });
}
