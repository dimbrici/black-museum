/** Start one worker: names, pane, model and brief checked first, then its relay and its first turn. */

import { existsSync, rmSync } from "node:fs";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { briefPlan } from "./built-brief.mjs";
import { absolute, asJson, packageHelper, POLL_MS, runHelper, shOk, sleep, type HerdrResult } from "./commands.ts";
import { agentLookup, relayAlive, sh } from "./live-workers.ts";
import { chooseReadyRoute, modelFromSession, modelVerdict, routeFor, type ModelRoute } from "./model-route.ts";
import { reportPathProblem, validateAgentName, validateTabLabel } from "./orch-hygiene.mjs";
import { orchHome } from "./orch-home.mjs";
import { resultPathFor } from "./orch-report.mjs";
import { prepareReview } from "./package-commands.ts";
import { relayPath, startRelay, writeRelay } from "./relay-files.ts";
import { prepareBrief } from "./worker-brief.ts";

const PREPARE_WORKTREE_RELATIVE = ".planning/orch/roles/prepare_worktree.py";
export const DEFAULT_CONFIRM_MS = 25_000;

/** Everything a worker start needs; the package fields come only from bm_next. */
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
  const worktree = asJson<{ worktree?: string }>(prepared.stdout)?.worktree;
  if (!worktree) throw new Error(`prepare_worktree gave no worktree: ${prepared.stdout.trim()}`);
  return worktree;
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
  const created = asJson<{ result?: HerdrResult }>(await shOk(pi, "herdr", args))?.result;
  const pane = created?.root_pane?.pane_id;
  if (!pane) throw new Error("could not read the new tab's root pane id from herdr");
  return { pane, tab: (created?.tab?.tab_id ?? created?.tab) as string | undefined };
}

/** The `herdr agent start` command for a worker. */
function startCommand(
  params: LaunchParams,
  worker: { pane: string; route: ModelRoute; resultPath: string; kind: string; skills: string[] },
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
export async function launchWorker(pi: ExtensionAPI, ctx: ExtensionContext, params: LaunchParams) {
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
  if (params.role === "reviewer") {
    const instead = refusedPrimary
      ? `; the reviewer model '${refusedPrimary.route.provider}/${refusedPrimary.route.model}' was refused (${refusedPrimary.reason})`
      : "";
    await prepareReview(cwd, params.package!.trim(), params.relayTask, packageHelper(pi, ctx), { role: reviewRole, instead });
  }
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
