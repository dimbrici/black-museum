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
 * Tools are registered for every session but refuse to run outside the
 * Orchestrator, because the Orchestrator is the sole control plane and a worker
 * must not dispatch workers.
 */

import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import { StringEnum } from "@earendil-works/pi-ai";
import { spawn } from "node:child_process";
// The generated relay lives in ./lib/relay-script.mjs, so it can be rendered and tested
// without loading the pi runtime. shellQuote() went with it: it writes that script's own lines.
// CO-LOCATION REQUIREMENT: this file and ./lib/ must travel together. A copy of
// orch-dispatch.ts without its sibling ./lib/ fails at import time. Never copy
// one without the other (this bit a second .pi home that holds extensions without lib/).
// The P1b brief cross-check lives there too, for the same testability reason; it is a
// separate statement because the import-shape test pins the relayScript import line.
import { relayScript } from "./lib/relay-script.mjs";
import { briefMismatch } from "./lib/relay-script.mjs";
import { readAgentGet } from "./lib/herdr-agent.mjs";
// orch_status reads the worker's result and its last saved turn with the same helpers the
// relay uses, so the settle gate and the status line can never disagree.
import { freshResult, lastSavedTurn } from "./lib/session-turn.mjs";
import { readResult, resultPathFor } from "./lib/orch-report.mjs";
// Lane state (relay scripts, with their stamps and logs) is resolved per REPO rather
// than from one project's hardcoded /tmp path. See ./lib/orch-home.mjs for the
// convention and for how to pin a repo to a legacy directory.
import { inboxDir, orchHome, relayDir, runsDir } from "./lib/orch-home.mjs";
import { isOrchestratorName, sessionIdentity } from "./lib/run-identity.mjs";
import { awaitsCommand } from "./lib/run-store.mjs";
import { openPackage } from "./lib/open-package.ts";
import { saveRequest, wordsOf } from "./lib/request.ts";
import { runPackage, type HelperStep, type RunDeps } from "./lib/run-package.ts";
import type { Dispatch, Sighting } from "./lib/lanes.ts";
import { briefPlan } from "./lib/built-brief.mjs";
import {
  isProtectedPane,
  parseWorktrees,
  planSweep,
  reportPathProblem,
  tabsWithPanes,
  validateAgentName,
  validateTabLabel,
} from "./lib/orch-hygiene.mjs";
import {
  chmodSync,
  closeSync,
  existsSync,
  mkdirSync,
  openSync,
  readFileSync,
  readdirSync,
  readSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { basename, dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

/** The roles orch_dispatch starts. A package's executor and reviewer are started by orch_run. */
const DISPATCH_ROLES = [
  "planning",
  "architect",
  "interlocutor",
  "deliberation",
  "research",
] as const;

const ROUTING_RELATIVE = ".planning/orch/roles/models.yaml";
const LOOKUP_RELATIVE = ".planning/orch/roles/routing_lookup.py";
const ROLES_RELATIVE = ".planning/orch/roles";
const SKILLS_RELATIVE = ".planning/orch/skills";
const SKILL_RESOLVER_RELATIVE = ".planning/orch/roles/resolve_skills.py";
const HANDOFF_CHECK_RELATIVE = ".planning/orch/roles/check_report.py";
/** Both checks can run the package battery, regression tests and then crapper and dryer on base and head. */
const PACKAGE_CHECK_MS = 60 * 60_000;
const SPEC_REFS_RELATIVE = ".planning/orch/roles/check_spec_refs.py";
const MERGE_BACK_RELATIVE = ".planning/orch/roles/merge_package.py";
const FAMILY_CHECK_RELATIVE = ".planning/orch/roles/check_family.py";
const REVIEW_SNAPSHOT_RELATIVE = ".planning/orch/roles/review_snapshot.py";
const RECORD_REVIEW_RELATIVE = ".planning/orch/roles/record_review.py";
const BUILD_BRIEF_RELATIVE = ".planning/orch/roles/build_brief.py";
const OPEN_PACKAGE_RELATIVE = ".planning/orch/roles/open_package.py";
const OWN_WORK_RELATIVE = ".planning/orch/roles/own_work.py";
const PREPARE_WORKTREE_RELATIVE = ".planning/orch/roles/prepare_worktree.py";
/** The merge runs the package's check battery twice, so it gets a long bound. */
const MERGE_BACK_MS = 30 * 60_000;
const RELAY_LIB_RELATIVE = ".planning/orch/relay-lib.sh";
/**
 * The turn-end reader the relay runs as a command. It travels in ./lib/ with this file
 * (see the co-location requirement in orch-dispatch.md).
 */
const SESSION_TURN = fileURLToPath(new URL("./lib/session-turn.mjs", import.meta.url));

const MAX_BRIEF_BYTES = 100_000;
const DEFAULT_CONFIRM_MS = 25_000;
const DEFAULT_STOP_MS = 60_000;
const POLL_MS = 1_500;
/**
 * Every command this extension runs is bounded. A herdr that stops answering would
 * otherwise hang the tool call -- and the Orchestrator with it -- indefinitely. Callers
 * with a longer legitimate wait pass their own timeout.
 */
const DEFAULT_EXEC_MS = 60_000;
/** pi records the chosen model in the session file; it appears near the top. */
const SESSION_SCAN_BYTES = 262_144;

type RunResult = { stdout: string; stderr: string; code: number };
type HerdrAgent = {
  name?: string;
  agent_status?: string;
  pane_id?: string;
  cwd?: string;
  agent_session?: { value?: string };
};

const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));

function asJson(text: string): any {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function absolute(cwd: string, path: string): string {
  // Some models prefix paths with "@"; built-in tools strip it, so does this one.
  const cleaned = path.startsWith("@") ? path.slice(1) : path;
  return isAbsolute(cleaned) ? cleaned : resolve(cwd, cleaned);
}

async function sh(pi: ExtensionAPI, cmd: string, args: string[], timeout?: number): Promise<RunResult> {
  // A command pi kills at the timeout comes back non-zero (128 + signal), never as success.
  const raw: any = await pi.exec(cmd, args, { timeout: timeout ?? DEFAULT_EXEC_MS });
  return {
    stdout: String(raw?.stdout ?? ""),
    stderr: String(raw?.stderr ?? ""),
    code: Number(raw?.code ?? 0),
  };
}

async function shOk(pi: ExtensionAPI, cmd: string, args: string[], timeout?: number): Promise<string> {
  const result = await sh(pi, cmd, args, timeout);
  if (result.code !== 0) {
    const detail = (result.stderr || result.stdout).trim() || "(no output)";
    throw new Error(`${cmd} ${args.join(" ")} exited ${result.code}: ${detail}`);
  }
  return result.stdout;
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

/** Refuse outside the Orchestrator session. Returns a message, or null to proceed. */
function orchestratorOnly(pi: ExtensionAPI): string | null {
  const { name, source } = sessionIdentity(pi);
  if (!isOrchestratorName(name)) {
    const who = name ? `"${name}" (from ${source})` : `${source}`;
    return (
      `refused: the orch_* tools are Orchestrator-only, and this session identifies as ${who}. ` +
      "The Orchestrator is the sole control plane, so a worker must not dispatch or stop workers. " +
      "If this really is the Orchestrator, give it a name with /name orchestrator."
    );
  }
  return null;
}

/** Run a read-only herdr command and unwrap its `.result` JSON payload, or undefined. */
async function herdrResult(pi: ExtensionAPI, args: string[]): Promise<any> {
  const result = await sh(pi, "herdr", args);
  return result.code === 0 ? asJson(result.stdout)?.result : undefined;
}

type AgentLookup =
  | { state: "found"; agent: HerdrAgent }
  | { state: "absent" }
  | { state: "unknown"; detail: string };

/**
 * Ask herdr about one agent. Only herdr's own agent_not_found is "absent": a call that
 * timed out or failed is "unknown", never proof that the agent is gone.
 */
async function agentLookup(pi: ExtensionAPI, target: string): Promise<AgentLookup> {
  return readAgentGet(await sh(pi, "herdr", ["agent", "get", target]));
}

/** Read the model pi actually chose, out of the live agent's session file. */
function modelFromSession(file: string | undefined): string | undefined {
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

type ModelRoute = { provider: string; model: string; thinking?: string };

/**
 * provider+model+thinking for a role, or a thrown error. No default, no fallback.
 *
 * 'thinking' is optional: when the routing file omits it the agent inherits pi's
 * per-provider default, which is not uniform (github-copilot starts at medium,
 * opencode-go at high). Pinning it in the file makes dispatch deterministic.
 */
async function routeFor(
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
 * Resolve the SKILL.md paths bound in the role's card, or throw. No silent omission.
 */
async function skillsFor(pi: ExtensionAPI, cwd: string, role: string): Promise<string[]> {
  const rolesDir = join(cwd, ROLES_RELATIVE);
  const skillsDir = join(cwd, SKILLS_RELATIVE);
  const resolver = join(cwd, SKILL_RESOLVER_RELATIVE);
  if (!existsSync(resolver)) throw new Error(`skill resolver not found: ${resolver}`);
  if (!existsSync(skillsDir)) throw new Error(`skills directory not found: ${skillsDir}`);

  const result = await sh(pi, "python3", [resolver, rolesDir, skillsDir, role]);
  if (result.code !== 0) {
    throw new Error((result.stderr || result.stdout).trim() || `could not resolve skills for role '${role}'`);
  }
  const paths = result.stdout
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  if (paths.length === 0) {
    throw new Error(`skill resolver returned no skills for role '${role}'`);
  }
  return paths;
}

/**
 * Run a Python helper installed beside the role cards, passing `ctx.cwd` and `args`.
 * The tools only pass the package id and relay the helper's own lines, so the rules
 * have one home: the helpers and their tests.
 */
async function runHelper(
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

/**
 * The brief a worker will get, ready to send, or a thrown refusal: built from the package
 * file or taken from the caller, then checked for size and for the report path the
 * worker writes. It starts nothing; the caller launches the worker.
 */
async function prepareBrief(pi: ExtensionAPI, ctx: ExtensionContext, params: any, plan: any, reportPath: string) {
  const cwd = ctx.cwd;
  let skills: string[];
  let briefPath: string;
  let deliveryRoute: string | undefined;
  if (plan.build) {
    // Implementation and review briefs are built from the package file and the
    // deliver-task fragments; the build also picks the skills to attach.
    const built = await runHelper(pi, ctx, BUILD_BRIEF_RELATIVE, plan.args);
    if (built.code !== 0) throw new Error(`refused: ${(built.stderr || built.stdout).trim() || "brief build failed"}`);
    const result = asJson(built.stdout);
    if (!result?.brief || !Array.isArray(result.skills)) throw new Error(`build_brief gave no brief: ${built.stdout.trim()}`);
    briefPath = result.brief;
    skills = result.skills;
    deliveryRoute = typeof result.route === "string" ? result.route : undefined;
  } else {
    briefPath = absolute(cwd, params.briefPath!);
    skills = await skillsFor(pi, cwd, params.role);
  }

  if (!existsSync(briefPath)) throw new Error(`brief not found: ${briefPath}`);
  const briefBytes = statSync(briefPath).size;
  if (briefBytes > MAX_BRIEF_BYTES) {
    throw new Error(
      `brief is ${briefBytes} bytes (limit ${MAX_BRIEF_BYTES}); prompt the agent with the path instead`,
    );
  }
  const brief = readFileSync(briefPath, "utf8");

  // P1 single-sourcing: the report path is authored once, in the brief. Refuse
  // before any herdr call when the brief does not literally name it (study DELIVERY-STUDY-T160 §1.A: 11 lanes dispatched on a bare path no
  // brief ever stated). Both the as-given and the normalised path count, so a
  // brief may author the path relative to the repo.
  if (!params.allowUnmatchedBrief) {
    // The extension host loads this module once at session start: if the
    // session predates the P1P3 change, briefMismatch is undefined and a
    // bare call crashes every dispatch. Fail with the remedy, not a TypeError.
    if (typeof briefMismatch !== "function") {
      throw new Error(
        "refused: the loaded extension predates the brief cross-check " +
          "(briefMismatch missing). Run /reload and dispatch again."
      );
    }
    const mismatches = briefMismatch(brief, params.reportPath, reportPath);
    if (mismatches.length > 0) {
      throw new Error(
        `refused: the brief ${briefPath} does not literally contain reportPath ` +
          `(given ${JSON.stringify(params.reportPath)}, normalised ${JSON.stringify(reportPath)}). ` +
          "Fix the brief or the argument; override only with allowUnmatchedBrief=true and a recorded reason.",
      );
    }
  }
  return { briefPath, brief, briefBytes, skills, deliveryRoute };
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
async function chooseReadyRoute(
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

/** Index the generated relay scripts by the agent they watch, for the repo at `cwd`. */
function relayIndex(
  cwd: string,
): Record<string, { script: string; task?: string; report?: string; result?: string; armedAt?: number; tskId?: string; finalDir?: string }> {
  const index: Record<string, { script: string; task?: string; report?: string; result?: string; armedAt?: number; tskId?: string; finalDir?: string }> = {};
  const dir = relayDir(cwd);
  if (!existsSync(dir)) return index;
  for (const name of readdirSync(dir)) {
    if (!name.endsWith("-watch.sh")) continue;
    const script = join(dir, name);
    let text: string;
    try {
      text = readFileSync(script, "utf8");
    } catch {
      continue;
    }
    // Values are written with shellQuote(); read back the simple single-quoted form
    // and skip anything that does not match rather than guessing. Accept "KEY='v'"
    // whether it owns its line or sits after a semicolon on a packed line.
    const field = (key: string) => new RegExp(`(?:^|[;\\s])${key}='([^']*)'`, "m").exec(text)?.[1];
    const agent = field("AGENT");
    if (!agent) continue;
    const rawArmed = field("ARMED_AT");
    const armedAt = rawArmed !== undefined && Number.isFinite(Number(rawArmed)) ? Number(rawArmed) : undefined;
    index[agent] = {
      script,
      task: field("TASK"),
      report: field("REPORT"),
      result: field("RESULT"),
      armedAt,
      tskId: field("TSK_ID"),
      finalDir: field("FINAL_DIR"),
    };
  }
  return index;
}

async function relayAlive(pi: ExtensionAPI, script: string): Promise<boolean> {
  const result = await sh(pi, "pgrep", ["-f", script]);
  return result.code === 0 && result.stdout.trim().length > 0;
}

/**
 * Wait until a freshly started agent is willing to take input. `agent start`
 * reports readiness, but a prompt issued a moment later can still come back
 * `agent_not_ready` and be DROPPED SILENTLY -- observed live, where the worker sat
 * at its prompt having never received the brief.
 */
async function waitReady(pi: ExtensionAPI, name: string, timeoutMs = 30_000): Promise<boolean> {
  const result = await sh(pi, "herdr", [
    "agent",
    "wait",
    name,
    "--until",
    "idle",
    "--until",
    "done",
    "--timeout",
    String(timeoutMs),
  ], timeoutMs + 5_000); // just past herdr's own --timeout, in case herdr itself hangs
  return result.code === 0;
}

/**
 * Poll until a turn is visibly under way (working/blocked/done) or the deadline
 * passes, reading the model pi really chose back out of the live session.
 */
async function pollTurn(
  pi: ExtensionAPI,
  name: string,
  timeoutMs: number,
): Promise<{ state: string; model?: string }> {
  const deadline = Date.now() + timeoutMs;
  let state = "unknown";
  let model: string | undefined;
  while (Date.now() < deadline) {
    const found = await agentLookup(pi, name);
    if (found.state === "found") {
      const info = found.agent;
      state = info.agent_status ?? "unknown";
      model = model ?? modelFromSession(info.agent_session?.value);
      if (model && (state === "working" || state === "blocked" || state === "done")) break;
    }
    await sleep(POLL_MS);
  }
  return { state, model };
}

/** Everything a worker start needs; the package fields come only from orch_run. */
interface LaunchParams {
  role: string;
  agent: string;
  reportPath: string;
  relayTask: string;
  briefPath?: string;
  allowUnmatchedBrief?: boolean;
  tskId?: string;
  package?: string;
  fixCycle?: number;
  findings?: string;
  takesBase?: boolean;
  readback?: boolean;
  pane?: string;
  tabLabel?: string;
  tabCwd?: string;
  workspace?: string;
  confirmMs?: number;
}

/** Where the tree a reviewer starts from is recorded, to prove later that it changed nothing. */
const snapshotPath = (cwd: string, relayTask: string) => join(relayDir(cwd), `${relayTask}.snapshot.json`);

const relayPath = (cwd: string, relayTask: string) => join(relayDir(cwd), `${relayTask}-watch.sh`);

/** Write the relay for a worker, armed now: only turns that end after this belong to it. */
function writeRelay(cwd: string, w: { agent: string; task: string; report: string; tskId?: string }): string {
  const root = relayDir(cwd);
  mkdirSync(root, { recursive: true });
  const stamp = join(root, `${w.task}.armed`);
  const armedAt = Date.now();
  const scriptPath = relayPath(cwd, w.task);
  writeFileSync(stamp, "", "utf8");
  writeFileSync(
    scriptPath,
    relayScript({
      agent: w.agent,
      task: w.task,
      report: w.report,
      result: resultPathFor(w.report),
      tskId: w.tskId ?? "",
      relayLib: join(cwd, RELAY_LIB_RELATIVE),
      inbox: inboxDir(cwd),
      stamp,
      log: join(root, `${w.task}-relay.log`),
      node: process.execPath,
      sessionTurn: SESSION_TURN,
      armedAt,
      finalDir: join(root, `${w.task}-turns`),
      runsDir: runsDir(cwd),
    }),
    "utf8",
  );
  chmodSync(scriptPath, 0o755);
  return scriptPath;
}

function startRelay(scriptPath: string): void {
  spawn(scriptPath, [], { detached: true, stdio: "ignore" }).unref();
}

/** Refuse a launch whose names or report path do not fit this lane, before anything is prepared. */
function checkNames(cwd: string, params: LaunchParams): void {
  const agentCheck = validateAgentName(params.agent);
  if (!agentCheck.ok) throw new Error(`refused: ${agentCheck.reason}`);
  if (params.tabLabel !== undefined) {
    const tabCheck = validateTabLabel(params.tabLabel);
    if (!tabCheck.ok) throw new Error(`refused: ${tabCheck.reason}`);
  }
  const laneProblem = reportPathProblem(absolute(cwd, params.reportPath), [cwd, `${cwd}.worktrees`, orchHome(cwd)]);
  if (laneProblem) throw new Error(`refused: ${laneProblem}`);
}

/**
 * An Executor works in its own worktree on the package branch. Dispatch creates it
 * (the helper is safe to run again, as on a fix cycle) so no worker has to, and the
 * helper records the path in the package file for the brief and the checks.
 * Undefined for every other role: they work in the repo.
 */
async function prepareWorktree(pi: ExtensionAPI, ctx: ExtensionContext, params: LaunchParams): Promise<string | undefined> {
  if (params.role !== "implementation" || !params.package) return undefined;
  const prepared = await runHelper(pi, ctx, PREPARE_WORKTREE_RELATIVE, [params.package.trim()]);
  if (prepared.code !== 0) throw new Error(`refused: ${(prepared.stderr || prepared.stdout).trim() || "worktree setup failed"}`);
  const worktree = asJson(prepared.stdout)?.worktree;
  if (!worktree) throw new Error(`prepare_worktree gave no worktree: ${prepared.stdout.trim()}`);
  return worktree;
}

/**
 * A review is tied to a package: its risk decides the family rule, and the tree is
 * recorded now so orch_run can prove the reviewer changed nothing.
 */
async function prepareReview(
  pi: ExtensionAPI,
  ctx: ExtensionContext,
  params: LaunchParams,
  reviewRole: string,
  refusedPrimary?: { route: ModelRoute; reason: string },
): Promise<void> {
  const cwd = ctx.cwd;
  const pkg = params.package!.trim();
  const family = await runHelper(pi, ctx, FAMILY_CHECK_RELATIVE, [pkg, reviewRole], undefined, [join(cwd, ROUTING_RELATIVE)]);
  if (family.code !== 0) {
    const why = refusedPrimary
      ? `; the reviewer model '${refusedPrimary.route.provider}/${refusedPrimary.route.model}' was refused (${refusedPrimary.reason})`
      : "";
    throw new Error(`refused: ${(family.stderr || family.stdout).trim()}${why}`);
  }
  mkdirSync(relayDir(cwd), { recursive: true });
  const taken = await runHelper(pi, ctx, REVIEW_SNAPSHOT_RELATIVE, [pkg, "take", snapshotPath(cwd, params.relayTask)]);
  if (taken.code !== 0) throw new Error(`refused: could not record the tree before review: ${(taken.stderr || taken.stdout).trim()}`);
}

/** Refuse a relay task or an agent name that is still in use. */
async function refuseTaken(pi: ExtensionAPI, cwd: string, params: LaunchParams): Promise<void> {
  // A live watcher on this relayTask would be silently overwritten, mixing two
  // lanes into one relay log (observed: CAMPAIGN-S1-FIX-C1-REVPLAN). Refuse.
  const liveWatch = relayPath(cwd, params.relayTask);
  if (existsSync(liveWatch) && (await relayAlive(pi, liveWatch))) {
    throw new Error(
      `refused: relayTask ${params.relayTask} still has a live watcher at ${liveWatch}. ` +
        "Pick a unique relayTask per dispatch (or stop the old watcher first).",
    );
  }

  const existing = await agentLookup(pi, params.agent);
  if (existing.state === "found") {
    throw new Error(
      `an agent named '${params.agent}' already exists (state ${existing.agent.agent_status ?? "?"}); ` +
        "refusing to replace it. Stop it first, or pick another name.",
    );
  }
  if (existing.state === "unknown") {
    throw new Error(
      `could not confirm that no agent named '${params.agent}' exists (${existing.detail}); ` +
        "refusing to start one that might replace it. Check herdr and dispatch again.",
    );
  }
}

/** The pane the worker starts in: the one the caller gave, or the root pane of a new tab. */
async function openPane(pi: ExtensionAPI, cwd: string, params: LaunchParams, workerCwd?: string): Promise<{ pane: string; tab?: string }> {
  const given = params.pane?.trim();
  if (given) return { pane: given };
  if (!params.tabLabel) {
    throw new Error("give either pane (an existing shell pane) or tabLabel (to create a tab)");
  }
  const tabCwd = params.tabCwd ? absolute(cwd, params.tabCwd) : workerCwd ?? cwd;
  const args = ["tab", "create", "--cwd", tabCwd, "--label", params.tabLabel];
  // The tab must land in THIS orchestrator's workspace, not in whichever workspace
  // happens to have focus. herdr's own default ("current") follows focus, so a
  // dispatch issued while another lane is focused would put this lane's worker into
  // that lane's workspace. Observed 2026-10-13: t189-fixtures was created in gamma's
  // workspace (wA, pane wA:pR6) because focus had moved there mid-dispatch. The defect
  // is symmetric -- any orchestrator could leak a worker into any other lane -- so the
  // default is derived from the orchestrator's own environment instead. An explicit
  // `workspace` param still wins, and an unset HERDR_WORKSPACE_ID falls back to
  // herdr's own default rather than guessing.
  const workspace = params.workspace?.trim() || process.env.HERDR_WORKSPACE_ID?.trim();
  if (workspace) args.push("--workspace", workspace);
  const created = asJson(await shOk(pi, "herdr", args))?.result;
  const pane = created?.root_pane?.pane_id;
  if (!pane) throw new Error("could not read the new tab's root pane id from herdr");
  return { pane, tab: created?.tab?.tab_id ?? created?.tab };
}

/** The `herdr agent start` command for a worker. */
function startCommand(
  params: LaunchParams,
  worker: { pane: string; route: Awaited<ReturnType<typeof routeFor>>; resultPath: string; kind: string; skills: string[] },
): string[] {
  const { route } = worker;
  return [
    "agent", "start", params.agent, "--kind", "pi", "--pane", worker.pane, "--",
    "--model", `${route.provider}/${route.model}`,
    "--orch-role", params.role,
    // The worker's session writes its result here when it stops (orch-report.ts).
    "--orch-result", worker.resultPath,
    "--orch-kind", worker.kind,
    ...(params.package ? ["--orch-package", params.package.trim()] : []),
    // The session carries the agent's name, so records such as pi-meter's can be told apart.
    "--name", params.agent,
    // Pin the level when the routing file names one; otherwise the agent inherits
    // pi's per-provider default, which differs between providers.
    ...(route.thinking ? ["--thinking", route.thinking] : []),
    ...worker.skills.flatMap((path) => ["--skill", path]),
  ];
}

/** What became of the brief: whether herdr took it, and what the session was seen doing after. */
interface Submission {
  accepted: boolean;
  /** Why herdr refused it, or "". */
  note: string;
  retried: boolean;
  state: string;
  model?: string;
}

/** Send the brief to a worker that just started, watch for a turn, and send it once more when it was lost. */
async function submitBrief(pi: ExtensionAPI, agent: string, brief: string, confirmMs: number, onSent: () => void): Promise<Submission> {
  const send = async () => {
    const sent = await sh(pi, "herdr", ["agent", "prompt", agent, brief]);
    return { accepted: sent.code === 0, note: sent.code === 0 ? "" : (sent.stderr || sent.stdout).trim(), said: `${sent.stderr} ${sent.stdout}` };
  };
  const first = await send();
  onSent();
  // Confirm, rather than assume: did a turn actually start, and which model did
  // pi really pick? Read the model back out of the live session.
  const seen = await pollTurn(pi, agent, confirmMs);

  // Two distinct ways a brief is lost, and both were observed live:
  //  1. the prompt command is refused while the agent is still settling;
  //  2. the command SUCCEEDS but no turn ever starts -- the agent sits at an
  //     empty prompt (this silently produced an idle worker that looked
  //     dispatched).
  // Retry once for either shape. Never retry on a bare timeout, because that
  // does not prove the first attempt was lost.
  const refused = !first.accepted && /not.?ready|stalled|timeout/.test(first.said.toLowerCase());
  const neverStarted = first.accepted && seen.state === "idle";
  if (!refused && !neverStarted) return { accepted: first.accepted, note: first.note, retried: false, ...seen };

  await waitReady(pi, agent);
  await sleep(2_000);
  const second = await send();
  return { accepted: second.accepted, note: second.note, retried: true, ...(await pollTurn(pi, agent, confirmMs)) };
}

const turnStarted = (state: string) => state === "working" || state === "blocked" || state === "done";

/**
 * Whether the live session runs the assigned model.
 *
 * Compare normalized ids. pi records some ids with punctuation swapped
 * (github-copilot/claude-sonnet-5.5 is written to the session as
 * "claude-sonnet-5-5"), which produced a FALSE MISMATCH warning on the first
 * dispatch under the new routing. A false alarm is as harmful as a missed one:
 * it teaches distrust of valid work. Normalize both sides before comparing.
 */
function modelVerdict(live: string | undefined, assigned: string): "ok" | "MISMATCH" | "unconfirmed" {
  if (live === undefined) return "unconfirmed";
  return sameModel(live, assigned) ? "ok" : "MISMATCH";
}

/** The lines for everything that did not go as it should; none when all is well. */
function launchWarnings(submitted: Submission, ready: boolean, modelOk: string): string[] {
  const lines: string[] = [];
  if (submitted.note) lines.push(`WARNING: prompt rejected: ${submitted.note}`);
  if (submitted.retried) lines.push("note: the prompt was resubmitted once");
  if (!ready) lines.push("WARNING: the worker did not reach idle before the prompt.");
  if (modelOk === "MISMATCH") {
    lines.push("WARNING: the live session is NOT on the assigned model. Fix this before trusting any output.");
  }
  if (!turnStarted(submitted.state)) {
    lines.push("WARNING: no working/blocked/done state was observed; the brief may not have started a turn.");
  }
  return lines;
}

/**
 * Start one worker on its role's assigned model, arm its relay, submit the brief, and
 * confirm that a turn started. Everything that can refuse comes before the tab opens.
 */
async function launchWorker(pi: ExtensionAPI, ctx: ExtensionContext, params: LaunchParams) {
  const cwd = ctx.cwd;
  checkNames(cwd, params);
  const plan = briefPlan(params);
  if ("error" in plan) throw new Error(plan.error);
  const primaryRoute = await routeFor(pi, cwd, params.role);
  const workerCwd = await prepareWorktree(pi, ctx, params);
  const reportPath = absolute(cwd, params.reportPath);
  const resultPath = resultPathFor(reportPath);
  const { briefPath, brief, briefBytes, skills, deliveryRoute } = await prepareBrief(pi, ctx, params, plan, reportPath);
  const { route, reviewRole, backupNote, refusedPrimary } = await chooseReadyRoute(pi, cwd, params.role, primaryRoute);
  if (params.role === "reviewer") await prepareReview(pi, ctx, params, reviewRole, refusedPrimary);
  await refuseTaken(pi, cwd, params);
  const { pane, tab } = await openPane(pi, cwd, params, workerCwd);

  // A result left from an earlier dispatch on the same report would settle this one at once.
  rmSync(resultPath, { force: true });
  await shOk(pi, "herdr", startCommand(params, { pane, route, resultPath, kind: plan.kind, skills }));

  // Arm the relay before submitting: the arm time is what makes turns that end
  // after it belong to this dispatch.
  const scriptPath = writeRelay(cwd, { agent: params.agent, task: params.relayTask, report: reportPath, tskId: params.tskId });

  const ready = await waitReady(pi, params.agent);
  // A freshly started pi agent reports idle while it is still attaching, and a
  // prompt submitted in that window is silently dropped (observed on every
  // dispatch of the 2026-10-01 wave). Let it settle before the first prompt.
  await sleep(3_000);
  const submitted = await submitBrief(pi, params.agent, brief, params.confirmMs ?? DEFAULT_CONFIRM_MS, () => startRelay(scriptPath));
  const { state, model } = submitted;
  const modelOk = modelVerdict(model, route.model);

  // One line when all is well: the orchestrator needs the outcome and where the files are, not
  // every field (those are in `details`). Anything off gets its own line.
  const lines = [
    `dispatched ${params.agent} role=${params.role} model=${route.provider}/${route.model} (${modelOk}) ` +
      `${deliveryRoute ? `route=${deliveryRoute} ` : ""}pane=${pane}${tab ? ` tab=${tab}` : ""} state=${state}`,
    ...(backupNote ? [backupNote] : []),
    `brief ${briefPath} (${briefBytes} bytes); relay ${scriptPath}; it settles when the worker's result ${resultPath} says it is finished, else the relay reports turn_ended`,
    ...launchWarnings(submitted, ready, modelOk),
  ];

  return {
    content: [{ type: "text", text: lines.join("\n") }],
    details: {
      agent: params.agent,
      role: params.role,
      provider: route.provider,
      assignedModel: route.model,
      assignedThinking: route.thinking ?? null,
      skills,
      route: deliveryRoute ?? null,
      sessionModel: model ?? null,
      modelConfirmed: modelOk === "ok",
      pane,
      tab: tab ?? null,
      briefPath,
      reportPath,
      resultPath,
      kind: plan.kind,
      relayScript: scriptPath,
      relayTask: params.relayTask,
      promptAccepted: submitted.accepted,
      promptRetried: submitted.retried,
      readyBeforePrompt: ready,
      promptNote: submitted.note,
      state,
      turnStarted: turnStarted(state),
    },
  };
}

/** herdr's word for a worker, and its result. The Orchestrator's own work has no agent to ask about. */
async function seeWorker(pi: ExtensionAPI, cwd: string, worker: Dispatch): Promise<Sighting> {
  const result = freshResult(resultPathFor(absolute(cwd, worker.report)), worker.armedAt)?.result ?? null;
  if (worker.own) return { agent: "own", result };
  const found = await agentLookup(pi, worker.agent);
  if (found.state === "unknown") throw new Error(`herdr did not say whether ${worker.agent} is there: ${found.detail}. Call again.`);
  if (found.state === "absent") return { agent: "gone", result };
  // Idle while its own long command runs is still at work, unless it asked or reported something.
  const waits = !result && ["idle", "done"].includes(found.agent.agent_status ?? "") && awaitsCommand(found.agent.agent_session?.value, runsDir(cwd));
  return { agent: waits ? "working" : found.agent.agent_status ?? "unknown", result };
}

/** The run engine's hands: helpers, herdr and the relay, for one package. */
function runDeps(pi: ExtensionAPI, ctx: ExtensionContext, id: string): RunDeps {
  const cwd = ctx.cwd;
  const helpers: Record<HelperStep, (args: string[]) => ReturnType<typeof runHelper>> = {
    status: () => runHelper(pi, ctx, MERGE_BACK_RELATIVE, [id, "--status"]),
    handoff: (args) => runHelper(pi, ctx, HANDOFF_CHECK_RELATIVE, [id, ...args], PACKAGE_CHECK_MS),
    compareReview: ([task]) => runHelper(pi, ctx, REVIEW_SNAPSHOT_RELATIVE, [id, "compare", snapshotPath(cwd, task)]),
    recordReview: ([reviewFile]) => runHelper(pi, ctx, RECORD_REVIEW_RELATIVE, [id, reviewFile], PACKAGE_CHECK_MS),
    merge: () => runHelper(pi, ctx, MERGE_BACK_RELATIVE, [id], MERGE_BACK_MS),
    prepareFolder: () => runHelper(pi, ctx, PREPARE_WORKTREE_RELATIVE, [id]),
    ownWork: (args) => runHelper(pi, ctx, OWN_WORK_RELATIVE, [id, ...args]),
  };
  return {
    run: (step, args = []) => helpers[step](args),
    see: (worker) => seeWorker(pi, cwd, worker),
    async start(a) {
      const started = await launchWorker(pi, ctx, {
        role: a.work === "implementation" ? "implementation" : "reviewer",
        readback: a.work === "readback" || undefined,
        package: id,
        agent: a.agent,
        relayTask: a.task,
        tabLabel: a.tabLabel,
        reportPath: a.report,
        fixCycle: a.fixCycle,
        findings: a.findings,
        takesBase: a.takesBase,
      });
      return started.content[0].text;
    },
    async tell(worker, message) {
      // A relay that ended with the last result is armed again; a live one keeps watching.
      const alive = await relayAlive(pi, relayPath(cwd, worker.task));
      const script = alive ? null : writeRelay(cwd, { agent: worker.agent, task: worker.task, report: absolute(cwd, worker.report) });
      await shOk(pi, "herdr", ["agent", "prompt", worker.agent, message]);
      if (script) startRelay(script);
    },
  };
}

export default function (pi: ExtensionAPI) {
  pi.registerTool({
    name: "orch_dispatch",
    label: "Dispatch worker",
    description:
      "Start a planning or decision worker (never a package's executor or reviewer: orch_run starts those) on the model its ROLE is assigned in .planning/orch/roles/models.yaml, " +
      "pin that model explicitly, submit a brief file, arm a watch-only relay, and confirm the agent started a turn. " +
      "Orchestrator-only; refuses an unassigned role or an unready provider with no fallback.",
    promptSnippet: "Start a worker on its role's assigned model and arm a completion relay",
    promptGuidelines: [
      "Use orch_dispatch instead of hand-typing 'herdr agent start' so the worker always runs the model its role is assigned; never pass a model yourself.",
      "Give orch_dispatch a role, an agent name, the report path and a brief file path. A worker that stops with its report written settles its relay; a verdict, a block or a question comes from its orch_report call.",
      "A relay only reports; use orch_status to read a worker's real state and model, and orch_stop to retire it.",
    ],
    parameters: Type.Object({
      role: StringEnum(DISPATCH_ROLES),
      agent: Type.String({ description: "Unique agent name in the form <task>_<role>: lowercase letters, digits and hyphens, an underscore, then the role; at most 32 characters, e.g. t107_executor" }),
      briefPath: Type.String({ description: "Path to the brief file whose contents are submitted" }),
      reportPath: Type.String({ description: "The report the worker writes; its result goes beside it in <reportPath>.result.json" }),
      relayTask: Type.String({ description: "Relay TASK name, e.g. T9-B-R2-REVIEW" }),
      allowUnmatchedBrief: Type.Optional(
        Type.Boolean({
          description:
            "Escape hatch for the brief cross-check: dispatch even though the brief text does not literally contain reportPath. Use only for a verified false refusal (e.g. a path written across lines) and record the reason.",
        }),
      ),
      tskId: Type.Optional(Type.String({ description: "Board task id for the RELAY_EVENT" })),
      pane: Type.Optional(Type.String({ description: "Existing shell pane; omit to create a tab" })),
      tabLabel: Type.Optional(Type.String({ description: "Tab label when creating a tab, in the form '<task> - <description>', e.g. 't101 - routing refinement'" })),
      tabCwd: Type.Optional(Type.String({ description: "Working directory for the new tab (default: the session cwd)" })),
      workspace: Type.Optional(Type.String({ description: "Workspace for the new tab (default: this orchestrator's own workspace; pass to place the worker elsewhere)" })),
      confirmMs: Type.Optional(Type.Number({ description: `Milliseconds to await turn+model confirmation (default ${DEFAULT_CONFIRM_MS})` })),
    }),

    async execute(_id, params, signal, _onUpdate, ctx: ExtensionContext) {
      if (signal?.aborted) throw new Error("cancelled before dispatch");
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);
      return launchWorker(pi, ctx, params);
    },
  });

  pi.registerTool({
    name: "orch_status",
    label: "Worker status",
    description:
      "Read the live state, the model each worker is actually running, its relay status, its result, and its last saved turn in one call. " +
      "Nothing here is cached: state and model are read from Herdr and from each agent's own pi session file.",
    promptSnippet: "Read workers' live state, model, relay status, and last turn end",
    promptGuidelines: [
      "Use orch_status instead of several 'herdr agent get' calls when checking on dispatched workers.",
      "Trust orch_status state idle/done as completion; a relay event is only a trigger to go and look.",
    ],
    parameters: Type.Object({
      agents: Type.Array(Type.String(), { description: "Agent names to inspect" }),
    }),

    async execute(_id, params, _signal, _onUpdate, ctx: ExtensionContext) {
      // Guarded like the others. It is read-only, but leaving ONE of the three
      // control-plane tools unguarded created a trap: an authorization test written
      // against the unguarded one reports PASS while proving nothing. Uniform is
      // the only shape that cannot mislead.
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);

      const relays = relayIndex(ctx.cwd);
      const details: any[] = [];
      const lines: string[] = [];

      for (const name of params.agents) {
        const found = await agentLookup(pi, name);
        const info = found.state === "found" ? found.agent : undefined;
        const relay = relays[name];
        const model = modelFromSession(info?.agent_session?.value);
        const row: any = {
          agent: name,
          // "unknown" when herdr did not answer: that is not the same as gone.
          exists: found.state === "found" ? true : found.state === "absent" ? false : "unknown",
          state: info?.agent_status ?? (found.state === "absent" ? "gone" : "unknown"),
          ...(found.state === "unknown" ? { lookupError: found.detail } : {}),
          pane: info?.pane_id ?? null,
          cwd: info?.cwd ?? null,
          model: model ?? null,
          relay: relay ? { script: relay.script, task: relay.task, alive: await relayAlive(pi, relay.script) } : null,
        };

        const resPath = relay?.result ?? (relay?.report ? resultPathFor(relay.report) : null);
        row.result = resPath
          ? relay?.armedAt !== undefined
            ? freshResult(resPath, relay.armedAt)?.result ?? null
            : readResult(resPath)
          : null;
        row.lastTurn = relay?.finalDir && relay.task ? lastSavedTurn(relay.finalDir, relay.task) : null;

        details.push(row);
        lines.push(
          `${name}: state=${row.state} model=${row.model ?? "?"} result=${row.result?.outcome ?? "none"} last turn=${
            row.lastTurn ? row.lastTurn.savedAt : "none"
          } relay=${row.relay ? (row.relay.alive ? "watching" : "not running") : "-"}`,
        );
      }

      return { content: [{ type: "text", text: lines.join("\n") }], details: { agents: details } };
    },
  });

  pi.registerTool({
    name: "orch_stop",
    label: "Stop worker",
    description:
      "Retire workers: send /quit through the pane, wait until the agent is actually GONE, then close the pane " +
      "(skipping labelled layout panes) and close the tab once its last pane is gone. " +
      "Verifies disappearance instead of assuming the quit worked.",
    promptSnippet: "Quit workers, verify they are gone, and close their panes and empty tabs",
    promptGuidelines: [
      "Use orch_stop to retire a finished worker: it sends /quit, waits for the agent to disappear, closes the pane (never labelled layout panes), and closes the tab once its last pane is gone.",
      "Set orch_stop closePane=false or closeTab=false when the pane or tab should be kept.",
    ],
    parameters: Type.Object({
      agents: Type.Array(Type.String(), { description: "Agent names to retire" }),
      closePane: Type.Optional(Type.Boolean({ description: "Close the pane after the agent is gone (default true)" })),
      closeTab: Type.Optional(Type.Boolean({ description: "Close the tab when closing the pane leaves it empty (default true)" })),
      timeoutMs: Type.Optional(Type.Number({ description: `Milliseconds to wait for each agent to disappear (default ${DEFAULT_STOP_MS})` })),
    }),

    async execute(_id, params) {
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);

      const closePane = params.closePane !== false;
      const closeTab = params.closeTab !== false;
      const timeout = params.timeoutMs ?? DEFAULT_STOP_MS;
      const lines: string[] = [];
      const details: any[] = [];

      for (const name of params.agents) {
        const lookup = await agentLookup(pi, name);
        const before = lookup.state === "found" ? lookup.agent : undefined;
        const pane = before?.pane_id;
        const row: any = { agent: name, found: Boolean(before), pane: pane ?? null };

        if (lookup.state === "absent") {
          row.outcome = "already gone";
          lines.push(`${name}: already gone`);
          details.push(row);
          continue;
        }
        if (lookup.state === "unknown") {
          row.outcome = `UNKNOWN, not stopped: ${lookup.detail}`;
          lines.push(`${name}: ${row.outcome}`);
          details.push(row);
          continue;
        }

        const rawPane = pane ? await herdrResult(pi, ["pane", "get", pane]) : undefined;
        const paneInfo = rawPane?.pane ?? rawPane;
        const tabId: string | undefined = paneInfo?.tab_id;

        if (pane) await sh(pi, "herdr", ["pane", "run", pane, "/quit"]);

        const deadline = Date.now() + timeout;
        let gone = false;
        while (Date.now() < deadline) {
          if ((await agentLookup(pi, name)).state === "absent") {
            gone = true;
            break;
          }
          await sleep(POLL_MS);
        }
        row.outcome = gone ? "gone" : "STILL PRESENT after timeout";

        if (gone && closePane && pane) {
          if (isProtectedPane(paneInfo)) {
            row.paneClosed = false;
            row.paneProtected = true;
          } else {
            const closed = await sh(pi, "herdr", ["pane", "close", pane]);
            row.paneClosed = closed.code === 0;
            if (closed.code !== 0) {
              row.paneCloseError = (closed.stderr || closed.stdout).trim();
            } else if (closeTab && tabId) {
              // Close the tab only when herdr says it holds no pane: an unanswered or
              // pane-less listing is "unknown", not "empty".
              const paneList = (await herdrResult(pi, ["pane", "list"]))?.panes;
              if (Array.isArray(paneList) && !paneList.some((p: any) => p?.tab_id === tabId)) {
                const tabClosed = await sh(pi, "herdr", ["tab", "close", tabId]);
                row.tabClosed = tabClosed.code === 0;
                row.tabId = tabId;
                if (tabClosed.code !== 0) {
                  row.tabCloseError = (tabClosed.stderr || tabClosed.stdout).trim();
                }
              }
            }
          }
        }

        lines.push(
          `${name}: ${row.outcome}` +
            `${row.paneProtected ? ", pane kept (labelled layout pane)" : row.paneClosed === true ? ", pane closed" : row.paneClosed === false ? ", PANE CLOSE FAILED" : ""}` +
            `${row.tabClosed === true ? `, tab ${row.tabId} closed` : row.tabClosed === false ? `, TAB ${row.tabId} CLOSE FAILED` : ""}`,
        );
        details.push(row);
      }

      return { content: [{ type: "text", text: lines.join("\n") }], details: { agents: details } };
    },
  });

  pi.registerTool({
    name: "orch_sweep",
    label: "Sweep workspace hygiene",
    description:
      "Run the four-level workspace hygiene sweep: kill relays whose watched agent is gone, close empty task tabs in this workspace " +
      "(skipping the orchestrator tab and any labelled layout panes), list untracked files in linked worktrees so reports are never lost, " +
      "and prune gone git worktrees. Orchestrator-only.",
    promptSnippet: "Kill orphaned relays, close empty task tabs, list untracked worktree files, and prune worktrees",
    promptGuidelines: [
      "Run orch_sweep after retiring workers or settling a wave to clear stale relays, empty tabs, and prunable worktrees without touching other workspaces or labelled layout panes.",
      "Use dryRun=true to inspect without mutating.",
    ],
    parameters: Type.Object({
      dryRun: Type.Optional(Type.Boolean({ description: "Report findings without killing relays, closing tabs, or pruning worktrees (default false)" })),
    }),

    async execute(_id, params, _signal, _onUpdate, ctx: ExtensionContext) {
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);

      const dryRun = Boolean(params.dryRun);
      const workspaceId = process.env.HERDR_WORKSPACE_ID?.trim() || null;
      const myPaneId = process.env.HERDR_PANE_ID?.trim() || null;

      // null when herdr did not answer: planSweep then kills no relay, since a failed
      // list says nothing about which agents are gone.
      const agentList = (await herdrResult(pi, ["agent", "list"]))?.agents;
      const liveAgents: HerdrAgent[] | null = Array.isArray(agentList) ? agentList : null;
      // herdr's tab list has no panes: join the pane list onto it. tabs stays null when
      // either call fails, and planSweep then closes no tab.
      const rawTabs = (await herdrResult(pi, ["tab", "list"]))?.tabs;
      const rawPanes = (await herdrResult(pi, ["pane", "list"]))?.panes;
      const tabs = tabsWithPanes(rawTabs, rawPanes);
      const orchTab = myPaneId
        ? tabs?.find((t: any) => t.panes.some((p: any) => p?.pane_id === myPaneId))
        : undefined;

      const index = relayIndex(ctx.cwd);
      const relays = await Promise.all(
        Object.entries(index).map(async ([agent, entry]) => ({
          agent,
          script: entry.script,
          alive: await relayAlive(pi, entry.script),
        })),
      );

      const wtRes = await sh(pi, "git", ["-C", ctx.cwd, "worktree", "list", "--porcelain"]);
      const parsedWts = wtRes.code === 0 ? parseWorktrees(wtRes.stdout) : [];
      const worktrees = await Promise.all(
        parsedWts.map(async (wt) => {
          if (wt.isMain || wt.prunable || !existsSync(wt.path)) return { ...wt, untracked: [] as string[] };
          const st = await sh(pi, "git", ["-C", wt.path, "status", "--porcelain", "--untracked-files=all"]);
          const untracked = st.code === 0
            ? st.stdout
                .split("\n")
                .filter((ln) => ln.startsWith("?? "))
                .map((ln) => ln.slice(3).trim())
                .filter(Boolean)
            : [];
          return { ...wt, untracked };
        }),
      );

      const plan = planSweep({
        workspaceId,
        orchestratorTabId: orchTab?.tab_id ?? null,
        liveAgents,
        relays,
        tabs,
        worktrees,
      });

      const killedRelays: string[] = [];
      const closedTabs: string[] = [];
      let pruned = false;

      if (!dryRun) {
        for (const relay of plan.staleRelays) {
          const res = await sh(pi, "pkill", ["-f", relay.script]);
          if (res.code === 0) killedRelays.push(relay.script);
        }
        for (const tab of plan.emptyTabs) {
          const res = await sh(pi, "herdr", ["tab", "close", tab.tab_id]);
          if (res.code === 0) closedTabs.push(tab.tab_id);
        }
        if (plan.prunableWorktrees.length > 0) {
          const res = await sh(pi, "git", ["-C", ctx.cwd, "worktree", "prune"]);
          pruned = res.code === 0;
        }
      }

      const lines = [
        `orch_sweep (${dryRun ? "dry-run" : "applied"})`,
        plan.registryUnknown
          ? "  stale relays       : skipped (herdr agent list did not answer)"
          : `  stale relays       : ${plan.staleRelays.length}${dryRun ? "" : ` (${killedRelays.length} killed)`}`,
        plan.tabsUnknown
          ? "  empty tabs         : skipped (herdr pane data or the orchestrator's own tab is unknown)"
          : `  empty tabs         : ${plan.emptyTabs.length}${dryRun ? "" : ` (${closedTabs.length} closed)`}`,
        `  untracked reports  : ${plan.untrackedReports.length} worktree(s)`,
        `  prunable worktrees : ${plan.prunableWorktrees.length}${dryRun ? "" : pruned ? " (pruned)" : ""}`,
      ];
      for (const item of plan.untrackedReports) {
        lines.push(`    ${item.worktree}: ${item.files.join(", ")}`);
      }

      return {
        content: [{ type: "text", text: lines.join("\n") }],
        details: { dryRun, plan, killedRelays, closedTabs, pruned },
      };
    },
  });

  pi.registerTool({
    name: "orch_open",
    label: "Open package",
    description:
      "Open a package of work. You give what needs judgment; code fills in the id, base, branch, report path, dates and commits, " +
      "and adds the repository's own commands that concern owned_paths. It tries the commands on the base branch first, so a command " +
      "that can never work is refused before any work starts. It writes the package file and the first ledger section, and says which route the package gets. " +
      "To correct an open package, set replaces to its id and give only the fields that change: the work done so far goes along and the old package is closed.",
    promptSnippet: "Open a package from its goal, risk answers, files and claims; code fills in the rest",
    promptGuidelines: [
      "Open every piece of work with orch_open, also work you will do yourself, then call orch_run with the id it returns.",
      "A contract row says one thing that will be true when the work is done, and what will show it.",
      "Give orch_open regression_test only for a bug fix: a command that fails on the code as it is now and passes once it is fixed.",
    ],
    parameters: Type.Object({
      objective: Type.Optional(Type.String({ description: "What the work is for, in one sentence" })),
      risk_answers: Type.Optional(
        Type.Record(
          Type.String(),
          Type.Object({
            answer: StringEnum(["yes", "no"]),
            quote: Type.Optional(Type.String({ description: "For a yes: one short piece of the task, copied word for word, that makes it a yes" })),
          }),
          {
            description:
              "One answer, by name, to each of this repository's risk questions (`questions` in .planning/orch/roles/checks.yaml: read them first) and to these two. " +
              "exact_result: Does the task state the exact result it wants, such as an example input with its output, or an exact rule for every case it mentions? " +
              "one_place: Does the task change what the program does in only one function or one command? " +
              "Code sets the risk from the answers. Answer about the work the task describes, not about programs in general",
          },
        ),
      ),
      owned_paths: Type.Optional(Type.Array(Type.String(), { description: "Files or folders this work may change, tests included" })),
      contract: Type.Optional(
        Type.Array(
          Type.Object({
            id: Type.Optional(Type.String({ description: "Leave out: C1, C2, ... are filled in" })),
            claim: Type.String({ description: "What will be true when the work is done" }),
            evidence: Type.String({ description: "What will show it: a test, a command or an output" }),
            regression_test: Type.Optional(Type.String({ description: "Bug fix only: a command that fails before the fix and passes after it" })),
          }),
        ),
      ),
      specs: Type.Optional(Type.Array(Type.String(), { description: "Spec sections this work implements, as <file>#<heading>. Give either this or specs_none" })),
      specs_none: Type.Optional(Type.String({ description: "Needed when you give no specs: why no spec section covers this work" })),
      checks: Type.Optional(Type.Array(Type.String(), { description: "Commands that must pass on the result, besides the `commands` in .planning/orch/roles/checks.yaml that concern owned_paths. Needed when that file lists none and no package was merged yet" })),
      refactor: Type.Optional(
        Type.Object(
          {
            metric: Type.String({ description: "What gets better, such as lines" }),
            measure: Type.String({ description: "Command that prints that number" }),
            direction: Type.Optional(StringEnum(["lower", "higher"], { description: "Which way is better; lower when left out" })),
            golden: Type.Optional(Type.Array(Type.String(), { description: "Commands whose output must be the same before and after. Not test commands, whose output changes with every added test: those go in checks" })),
          },
          { description: "Only when behaviour must stay the same" },
        ),
      ),
      replaces: Type.Optional(Type.String({ description: "Id of the open package this one corrects; its other fields are copied" })),
      id: Type.Optional(Type.String({ description: "Only when the task already has an id; otherwise the next free one is used" })),
      route: Type.Optional(StringEnum(["low-risk", "medium-risk", "high-risk"], { description: "Only to ask for a stricter route than the answers give" })),
      plan: Type.Optional(Type.String({ description: "Path of the plan this package is one part of" })),
      protected_paths: Type.Optional(Type.Array(Type.String(), { description: "Files inside owned_paths that must not change" })),
      tests_may_change: Type.Optional(Type.Array(Type.String(), { description: "Existing test files that may lose or change assertions" })),
      skills: Type.Optional(Type.Array(Type.String(), { description: "Extra skills for the worker" })),
    }),
    async execute(_id, params, _signal, _onUpdate, ctx: ExtensionContext) {
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);
      const words = wordsOf(ctx.sessionManager.getBranch());
      const { id, text } = await openPackage({ cwd: ctx.cwd, reportDir: join(orchHome(ctx.cwd), "reports"), words, ...params }, {
        run: (request) => runHelper(pi, ctx, OPEN_PACKAGE_RELATIVE, [request], PACKAGE_CHECK_MS),
        see: (worker) => seeWorker(pi, ctx.cwd, worker),
      });
      saveRequest(ctx.cwd, id, words, params.replaces);
      return { content: [{ type: "text", text }], details: { id } };
    },
  });

  pi.registerTool({
    name: "orch_check_spec_refs",
    label: "Check spec references",
    description:
      "Check that every file path and symbol cited in .planning/specs still exists in the repo. " +
      "First layer of the drift check; writes the result as a Markdown file and lists each missing reference.",
    promptSnippet: "Find spec references to files and symbols that no longer exist",
    promptGuidelines: [
      "Run orch_check_spec_refs when a batch of packages reaches INTEGRATED or when the human asks for a drift check, before dispatching the researcher with check-drift.",
    ],
    parameters: Type.Object({
      out: Type.Optional(Type.String({ description: "Result file, relative to the repo (default .planning/drift/<today>-refs.md)" })),
    }),
    async execute(_id, params, _signal, _onUpdate, ctx: ExtensionContext) {
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);
      const today = new Date();
      const day = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
      const out = params.out ?? `.planning/drift/${day}-refs.md`;
      const result = await runHelper(pi, ctx, SPEC_REFS_RELATIVE, ["--out", out]);
      if (result.code === 2) throw new Error((result.stderr || result.stdout).trim() || "spec reference check refused");
      return {
        content: [{ type: "text", text: (result.stdout + result.stderr).trim() }],
        details: { missing: result.code === 1, code: result.code, out },
      };
    },
  });

  pi.registerTool({
    name: "orch_run",
    label: "Run package",
    description:
      "Take a package to its next stop. One call reads the package's record and does every step that is open: start the read-back, executor, " +
      "reviewer or fix cycle; run the handoff check; record the reviewer's verdict; write the ledger sections; merge into the base once the human approved it. " +
      "It works out the names, paths, cycle number and findings itself. It returns when a worker is busy or a decision is needed, and says what to do next. " +
      "With self: true you do low-risk work yourself instead of a worker, and shown hands it in; the checks are the same. " +
      "It never pushes, and it never merges without the human's approval. Safe to call again: finished steps are not repeated.",
    promptSnippet: "Start or continue a package: workers, checks, fix cycles, ledger and merge in one call",
    promptGuidelines: [
      "Call orch_run with the package id once the package is open, and again each time one of its workers reports. Do not run those checks, write those ledger sections, commit or merge by hand.",
      "To do low-risk work yourself, call orch_run with self: true. It names the folder to edit in. When the work is done, call it again with shown: for each contract id and spec reference, how it was shown.",
      "Calling orch_run accepts what the worker reported if the checks pass, so read the report, read-back or review first.",
      "Pass orch_run mergeApproval only with the human's own words that approve this merge, from the task or a later message. If they have not approved it, leave it out: the package is accepted and waits. When orch_run says the code changed after their approval, tell them what changed and wait for new words.",
      "Pass orch_run message to answer a worker's question or to tell a stopped worker how to go on. On a merge CONFLICT, tell the executor to resolve it; never resolve it by discarding a side.",
    ],
    parameters: Type.Object({
      id: Type.String({ description: "Package id, as in .planning/ledger/<id>.package.yaml" }),
      mergeApproval: Type.Optional(Type.String({ description: "The human's own words that approve this merge; recorded in the ledger" })),
      message: Type.Optional(Type.String({ description: "For the package's worker that asked something or stopped: the answer or instruction" })),
      self: Type.Optional(Type.Boolean({ description: "true: you do this low-risk work yourself. false: hand work you started yourself to a worker" })),
      shown: Type.Optional(
        Type.Record(Type.String(), Type.String(), {
          description: "Hands in your own work: how each claim was shown, by contract id and spec reference, such as {\"C1\": \"test_calc.py adds 1, 2 and 3\"}. Add \"doubt\" for anything you are not sure of",
        }),
      ),
    }),
    async execute(_id, params, signal, _onUpdate, ctx: ExtensionContext) {
      if (signal?.aborted) throw new Error("cancelled before it started");
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);
      // A package file the Planner wrote did not come through orch_open.
      if (existsSync(join(ctx.cwd, ".planning", "ledger", `${params.id}.package.yaml`))) {
        saveRequest(ctx.cwd, params.id, wordsOf(ctx.sessionManager.getBranch()));
      }
      const { outcome, text } = await runPackage({ cwd: ctx.cwd, ...params }, runDeps(pi, ctx, params.id));
      return { content: [{ type: "text", text: `${outcome}: ${text}` }], details: { outcome } };
    },
  });
}
