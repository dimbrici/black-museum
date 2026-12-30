// Agent identity for detached helpers: the relay must knock the agent that is
// really running, not a name that may have been retired and reused.
//
// whoami = match this process's HERDR_PANE_ID against `herdr agent list`, which
// carries name, agent_status and agent_session for every live agent.

import { spawnSync } from "node:child_process";

/**
 * Anchored: a substring test for "orch" let a session named "worker-not-orch" dispatch, and a
 * stray test run killed a live campaign's runner. It also keeps out discussion sessions such as
 * "orch_discuss". relay-lib.sh has the same pattern.
 */
const ORCHESTRATOR_NAME_RE = /^orchestrator(-[a-z0-9]+)*$/;

/** True for the name of the control plane. */
export function isOrchestratorName(name) {
  return typeof name === "string" && ORCHESTRATOR_NAME_RE.test(name.toLowerCase());
}

/** The herdr binary to call: test override, then herdr's own path, then PATH. */
export function herdrBin(env = process.env) {
  return env.RUN_RELAY_HERDR_BIN || env.HERDR_BIN_PATH || "herdr";
}

/**
 * Read the herdr registry.
 *
 * `ok: false` means the call itself failed (socket error, non-zero exit, bad
 * JSON, empty output). Callers must NOT treat that as "the agent is gone": a
 * transient failure would otherwise fire a death event at a healthy worker.
 */
export function listAgents(bin = herdrBin(), env = process.env) {
  let result;
  try {
    result = spawnSync(bin, ["agent", "list"], { encoding: "utf8", timeout: 15_000, env });
  } catch {
    return { ok: false, agents: [] };
  }
  if (!result || result.status !== 0 || !result.stdout) return { ok: false, agents: [] };
  let parsed;
  try {
    parsed = JSON.parse(result.stdout);
  } catch {
    return { ok: false, agents: [] };
  }
  const agents = parsed?.result?.agents;
  return Array.isArray(agents) ? { ok: true, agents } : { ok: false, agents: [] };
}

function sessionOf(entry) {
  const value = entry?.agent_session?.value;
  return typeof value === "string" ? value : "";
}

/** True when the registry entry is the agent we bound to. */
export function ownerMatch(agents, owner) {
  if (!Array.isArray(agents) || !owner?.pane_id) return false;
  return agents.some(
    (entry) =>
      entry?.pane_id === owner.pane_id &&
      entry?.name === owner.name &&
      (!owner.session_file || !sessionOf(entry) || sessionOf(entry) === owner.session_file),
  );
}

/**
 * Resolve the calling session to its herdr agent.
 * Returns { name, pane_id, session_file } or null when it cannot be resolved.
 */
export function whoami(env = process.env, bin = herdrBin(env)) {
  const pane = env.HERDR_PANE_ID;
  if (!pane) return null;
  const { ok, agents } = listAgents(bin, env);
  if (!ok) return null;
  const mine = agents.find((entry) => entry?.pane_id === pane);
  if (!mine || typeof mine.name !== "string" || !mine.name) return null;
  return { name: mine.name, pane_id: pane, session_file: env.PI_SESSION_FILE || sessionOf(mine) };
}

/**
 * The name of this pi session and where it comes from: pi's own name first, which `/name` sets,
 * then the herdr agent in this pane, which is what dispatch uses. A session that was never
 * named has no pi name, so pi alone is not enough. `name` is null when neither knows it, and
 * callers must not guess then.
 */
export function sessionIdentity(pi, env = process.env) {
  let name;
  try {
    name = pi?.getSessionName?.()?.trim();
  } catch {
    // no name to read
  }
  if (name) return { name, source: "pi session name" };
  const agent = whoami(env);
  if (agent) return { name: agent.name.trim(), source: `herdr agent in pane ${agent.pane_id}` };
  return { name: null, source: "unresolved" };
}

/**
 * Calls `start` once when this pi session is the control plane: at its start, or at the first
 * prompt after it got the name. The Orchestrator's tools are registered here, so that no other
 * session pays for their descriptions with every model call.
 */
export function whenOrchestrator(pi, start, env = process.env) {
  let started = false;
  const check = async (_event, ctx) => {
    if (started || !isOrchestrator(pi, env)) return;
    started = true;
    start(ctx);
  };
  pi.on("session_start", check);
  pi.on("before_agent_start", check);
  pi.on("session_shutdown", async () => {
    started = false;
  });
}

/** True when this pi session is the control plane. */
export function isOrchestrator(pi, env = process.env) {
  return isOrchestratorName(sessionIdentity(pi, env).name);
}

/** Refuse outside the Orchestrator session. Returns a message, or null to proceed. */
export function orchestratorOnly(pi) {
  const { name, source } = sessionIdentity(pi);
  if (!isOrchestratorName(name)) {
    const who = name ? `"${name}" (from ${source})` : `${source}`;
    return (
      `refused: this tool is Orchestrator-only, and this session identifies as ${who}. ` +
      "The Orchestrator is the sole control plane, so a worker must not dispatch or stop workers. " +
      "If this really is the Orchestrator, give it a name with /name orchestrator."
    );
  }
  return null;
}
