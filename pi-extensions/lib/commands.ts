/** Commands the Orchestrator's tools run: herdr, and the Python helpers beside the role cards. */

import { existsSync } from "node:fs";
import { isAbsolute, join, resolve } from "node:path";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { sh, type HerdrAgent } from "./live-workers.ts";
import type { Helper } from "./package-commands.ts";

export const ROLES_RELATIVE = ".planning/orch/roles";

export const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** How often a wait asks herdr again. */
export const POLL_MS = 1_500;

export function asJson<T = unknown>(text: string): T | undefined {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

export function absolute(cwd: string, path: string): string {
  // Some models prefix paths with "@"; built-in tools strip it, so does this one.
  const cleaned = path.startsWith("@") ? path.slice(1) : path;
  return isAbsolute(cleaned) ? cleaned : resolve(cwd, cleaned);
}

export async function shOk(pi: ExtensionAPI, cmd: string, args: string[], timeout?: number): Promise<string> {
  const result = await sh(pi, cmd, args, timeout);
  if (result.code !== 0) {
    const detail = (result.stderr || result.stdout).trim() || "(no output)";
    throw new Error(`${cmd} ${args.join(" ")} exited ${result.code}: ${detail}`);
  }
  return result.stdout;
}

type HerdrTab = { tab_id?: string };
export type HerdrPane = { pane_id?: string; tab_id?: string; label?: string };

/** The fields the tools read from a herdr `.result` payload; each command fills only its own. */
export interface HerdrResult extends HerdrPane {
  agents?: HerdrAgent[];
  tab?: HerdrTab;
  tabs?: HerdrTab[];
  pane?: HerdrPane;
  panes?: HerdrPane[];
  root_pane?: HerdrPane;
}

/** Run a read-only herdr command and unwrap its `.result` JSON payload, or undefined. */
export async function herdrResult(pi: ExtensionAPI, args: string[]): Promise<HerdrResult | undefined> {
  const result = await sh(pi, "herdr", args);
  return result.code === 0 ? asJson<{ result?: HerdrResult }>(result.stdout)?.result : undefined;
}

/**
 * Run a Python helper installed beside the role cards, passing `ctx.cwd` and `args`.
 * The tools only pass the package id and relay the helper's own lines, so the rules
 * have one home: the helpers and their tests.
 */
export async function runHelper(
  pi: ExtensionAPI,
  ctx: ExtensionContext,
  relative: string,
  args: string[],
  timeout?: number,
  before: string[] = [],
) {
  const script = join(ctx.cwd, relative);
  if (!existsSync(script)) throw new Error(`helper not found: ${script}`);
  return sh(pi, "python3", [script, ...before, ctx.cwd, ...args], timeout);
}

export const packageHelper = (pi: ExtensionAPI, ctx: ExtensionContext): Helper => (script, args, timeout, before) =>
  runHelper(pi, ctx, join(ROLES_RELATIVE, script), args, timeout, before);
