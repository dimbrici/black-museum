/** Which model a worker runs: the route its role is assigned, whether that provider answers, and what pi really picked. */

import { closeSync, existsSync, openSync, readSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { sh } from "./live-workers.ts";

const ROUTING_RELATIVE = ".planning/orch/roles/models.yaml";
const LOOKUP_RELATIVE = ".planning/orch/roles/routing_lookup.py";
/** pi records the chosen model in the session file; it appears near the top. */
const SESSION_SCAN_BYTES = 262_144;

export type ModelRoute = { provider: string; model: string; thinking?: string };

/**
 * provider+model+thinking for a role, or a thrown error. No default, no fallback.
 *
 * 'thinking' is optional: when the routing file omits it the agent inherits pi's
 * per-provider default, which is not uniform (github-copilot starts at medium,
 * opencode-go at high). Pinning it in the file makes dispatch deterministic.
 */
export async function routeFor(
  pi: ExtensionAPI,
  cwd: string,
  role: string,
): Promise<ModelRoute> {
  const routing = join(cwd, ROUTING_RELATIVE);
  const lookup = join(cwd, LOOKUP_RELATIVE);
  if (!existsSync(routing)) throw new Error(`routing file not found: ${routing}`);
  if (!existsSync(lookup)) throw new Error(`routing lookup not found: ${lookup}`);

  const result = await sh(pi, "python3", [lookup, routing, role]);
  if (result.code !== 0) {
    throw new Error((result.stderr || result.stdout).trim() || `no route for role '${role}'`);
  }
  const [provider, model, thinking] = result.stdout.trim().split(/\s+/);
  if (!provider || !model) {
    throw new Error(`routing lookup for '${role}' printed ${JSON.stringify(result.stdout)}`);
  }
  return { provider, model, thinking: thinking || undefined };
}

/**
 * The route for a role only when models.yaml assigns it; undefined when the role is
 * absent. A role that is listed but half-written still throws, as routeFor does.
 */
async function routeIfAssigned(
  pi: ExtensionAPI,
  cwd: string,
  role: string,
): Promise<ModelRoute | undefined> {
  const routing = join(cwd, ROUTING_RELATIVE);
  const lookup = join(cwd, LOOKUP_RELATIVE);
  const result = await sh(pi, "python3", [lookup, routing, "--roles"]);
  if (result.code !== 0) throw new Error((result.stderr || result.stdout).trim() || "could not list assigned roles");
  if (!result.stdout.split(/\s+/).includes(role)) return undefined;
  return routeFor(pi, cwd, role);
}

/**
 * Read-only availability probe. Never prints or transmits a secret value.
 *
 * `pi auth check` only knows providers it can build without loading packages, so a
 * provider supplied by an installed extension answers `provider_not_found` (or
 * `invalid_state` once `--model` forces a runtime) even when it works. Live case:
 * `commandcode` ships as an extension, answers not_ready, and runs this session.
 * So when the verdict is not `ready`, ask the runtime once with a one-token call
 * against the role's own model, and accept only real output. A model that cannot
 * answer stays refused; chooseReadyRoute may then use the reviewer's assigned
 * backup, never an arbitrary route.
 */
async function providerProblem(pi: ExtensionAPI, provider: string, model: string): Promise<string | undefined> {
  const result = await sh(pi, "pi", ["auth", "check", "--provider", provider]);
  const verdict = (result.stdout.trim().split("\n").pop() ?? "").trim();
  if (verdict === "ready") return undefined;

  const probe = await sh(
    pi,
    "/usr/bin/env",
    [
      "-u",
      "PI_SESSION_FILE",
      "-u",
      "PI_SESSION_ID",
      "-u",
      "PI_PROVIDER",
      "-u",
      "PI_MODEL",
      "-u",
      "PI_REASONING_LEVEL",
      "pi",
      "--print",
      "--model",
      `${provider}/${model}`,
      "Reply with exactly: PROBE_OK",
    ],
    180_000,
  );
  const probeOut = probe.stdout.trim();
  const probeErr = probe.stderr.trim();
  if (probe.code === 0 && probeOut.includes("PROBE_OK")) return undefined;

  return (
    `provider '${provider}' is not ready (pi auth check said: '${verdict || result.stderr.trim()}'; ` +
    `model probe on '${provider}/${model}' exited ${probe.code}: ` +
    `'${(probeErr || probeOut).slice(0, 200) || "(no output)"}')`
  );
}

/**
 * Pick the route that really runs. The reviewer may have an assigned
 * reviewer_backup in models.yaml: when the primary is not ready and the backup
 * is ready, run the backup and say so in its own line. When neither is ready,
 * refuse naming both models and their reasons. Other roles have no backup.
 */
export async function chooseReadyRoute(
  pi: ExtensionAPI,
  cwd: string,
  role: string,
  primary: ModelRoute,
): Promise<{
  route: ModelRoute;
  reviewRole: string;
  backupNote?: string;
  refusedPrimary?: { route: ModelRoute; reason: string };
}> {
  const problem = await providerProblem(pi, primary.provider, primary.model);
  if (!problem) return { route: primary, reviewRole: role };

  const reason = problem.replace(/\s+/g, " ").trim();
  const refusal = `${problem}. No substitution is made -- fix the route or pick another assigned role.`;
  if (role !== "reviewer") throw new Error(refusal);

  let backup: ModelRoute | undefined;
  try {
    backup = await routeIfAssigned(pi, cwd, "reviewer_backup");
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    throw new Error(
      `refused: reviewer model '${primary.provider}/${primary.model}' was not ready (${reason}); ` +
        `reviewer_backup cannot be used: ${detail}. No worker was started; fix reviewer_backup in models.yaml.`,
    );
  }
  if (!backup) throw new Error(refusal);

  const backupProblem = await providerProblem(pi, backup.provider, backup.model);
  if (backupProblem) {
    throw new Error(
      `refused: neither the reviewer model '${primary.provider}/${primary.model}' nor its backup ` +
        `'${backup.provider}/${backup.model}' is ready. Primary: ${problem}. Backup: ${backupProblem}. ` +
        "No worker was started; fix the route or pick another assigned role.",
    );
  }

  return {
    route: backup,
    reviewRole: "reviewer_backup",
    refusedPrimary: { route: primary, reason },
    backupNote:
      `note: reviewer model ${primary.provider}/${primary.model} was not ready (${reason}); ` +
      `using reviewer_backup ${backup.provider}/${backup.model}`,
  };
}

/** Read the model pi actually chose, out of the live agent's session file. */
export function modelFromSession(file: string | undefined): string | undefined {
  if (!file || !existsSync(file)) return undefined;
  try {
    const fd = openSync(file, "r");
    try {
      const buffer = Buffer.alloc(SESSION_SCAN_BYTES);
      const read = readSync(fd, buffer, 0, buffer.length, 0);
      const match = buffer.subarray(0, read).toString("utf8").match(/"model"\s*:\s*"([^"]+)"/);
      return match?.[1];
    } finally {
      closeSync(fd);
    }
  } catch {
    return undefined;
  }
}

/**
 * Compare two model ids for equality, tolerating punctuation differences.
 *
 * pi writes some provider ids to the session with punctuation swapped:
 * github-copilot/claude-sonnet-5.5 is recorded as "claude-sonnet-5-5". A strict
 * string comparison therefore reported a FALSE MISMATCH on the first dispatch
 * under the new routing, and warned that a correctly-routed worker could not be
 * trusted. Both failure directions matter: a false alarm trains distrust of valid
 * work, and a comparison loose enough to hide a real substitution would defeat
 * the point of reading the model back at all. So normalize punctuation and case,
 * but compare the whole id -- never a prefix, never a substring.
 */
function sameModel(a: string, b: string): boolean {
  const norm = (s: string) => s.toLowerCase().replace(/[._\-\/]/g, "");
  return norm(a) === norm(b);
}

/**
 * Whether the live session runs the assigned model.
 *
 * Compare normalized ids. pi records some ids with punctuation swapped
 * (github-copilot/claude-sonnet-5.5 is written to the session as
 * "claude-sonnet-5-5"), which produced a FALSE MISMATCH warning on the first
 * dispatch under the new routing. A false alarm is as harmful as a missed one:
 * it teaches distrust of valid work. Normalize both sides before comparing.
 */
export function modelVerdict(live: string | undefined, assigned: string): "ok" | "MISMATCH" | "unconfirmed" {
  if (live === undefined) return "unconfirmed";
  return sameModel(live, assigned) ? "ok" : "MISMATCH";
}
