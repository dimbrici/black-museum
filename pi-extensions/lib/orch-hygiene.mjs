// Pure workspace-hygiene rules enforced by orch_dispatch, orch_stop, and orch_sweep.
// Kept free of pi runtime imports so every naming, layout-pane, and sweep invariant
// can be tested directly under `node --test`.

import { isAbsolute, relative, resolve } from "node:path";

const AGENT_NAME_RE = /^[a-z0-9][a-z0-9-]*_[a-z][a-z0-9_-]*$/;
export const MAX_AGENT_NAME_LEN = 32;

/**
 * Enforce the `<task>_<role>` worker session naming convention (e.g. `t107_executor`).
 */
export function validateAgentName(name) {
  if (typeof name !== "string" || name.length === 0) {
    return { ok: false, reason: "agent name must not be empty (expected <task>_<role>)" };
  }
  if (name.length > MAX_AGENT_NAME_LEN) {
    return { ok: false, reason: `agent name '${name}' exceeds ${MAX_AGENT_NAME_LEN} characters` };
  }
  if (!AGENT_NAME_RE.test(name)) {
    return {
      ok: false,
      reason: `agent name '${name}' must follow <task>_<role> (lowercase letters, digits, hyphens, underscore; e.g. t107_executor)`,
    };
  }
  return { ok: true };
}

/**
 * Enforce the `<task> - <description>` task tab naming convention (e.g. `t101 - routing refinement`).
 */
export function validateTabLabel(label) {
  if (typeof label !== "string" || label.trim().length === 0) {
    return { ok: false, reason: "tabLabel must follow '<task> - <description>' (e.g. 't101 - routing refinement')" };
  }
  const sep = label.indexOf(" - ");
  if (sep <= 0) {
    return {
      ok: false,
      reason: `tabLabel ${JSON.stringify(label)} must follow '<task> - <description>' (missing ' - ' separator)`,
    };
  }
  const task = label.slice(0, sep).trim();
  const desc = label.slice(sep + 3).trim();
  if (!task || !desc) {
    return {
      ok: false,
      reason: `tabLabel ${JSON.stringify(label)} must have both a non-empty <task> and <description>`,
    };
  }
  return { ok: true };
}

/**
 * Labelled panes (such as `tsk` or `Sidebar`) belong to the human's layout and are never closed.
 */
export function isProtectedPane(pane) {
  return Boolean(pane && typeof pane.label === "string" && pane.label.trim().length > 0);
}

/**
 * Parse `git worktree list --porcelain` output into structured worktree records.
 * The first entry emitted by git is always the main worktree.
 */
export function parseWorktrees(porcelain) {
  const entries = [];
  let current = null;

  const flush = () => {
    if (!current || !current.path) return;
    entries.push({ ...current, isMain: entries.length === 0 });
    current = null;
  };

  for (const raw of String(porcelain ?? "").split("\n")) {
    const line = raw.trim();
    if (!line) {
      flush();
      continue;
    }
    if (line.startsWith("worktree ")) {
      flush();
      current = { path: line.slice("worktree ".length).trim(), branch: null, prunable: false };
    } else if (current && line.startsWith("branch ")) {
      current.branch = line.slice("branch ".length).trim();
    } else if (current && line.startsWith("prunable")) {
      current.prunable = true;
    }
  }
  flush();
  return entries;
}

/**
 * A report path must sit in this lane: the repo, its package worktrees, or the lane's own
 * state folder. Anything else (another project's lane under /tmp/orch, say) is refused,
 * because a dispatch writes its brief and waits for its report there. Returns the
 * problem, or null.
 */
export function reportPathProblem(reportPath, roots) {
  const inside = (root) => {
    const rel = relative(resolve(root), resolve(reportPath));
    return rel !== "" && !rel.startsWith("..") && !isAbsolute(rel);
  };
  if (roots.some((root) => root && inside(root))) return null;
  return (
    `reportPath ${JSON.stringify(reportPath)} is outside this lane. Reports go under the repo ` +
    `(${roots.filter(Boolean).join(", ")}); never into another project's folder.`
  );
}

/**
 * Join `herdr pane list` onto `herdr tab list`. herdr's tab records carry no panes, so
 * a tab's panes are the pane records whose `tab_id` names it. Returns null when either
 * list is missing: "no pane data" must never read as "every tab is empty".
 */
export function tabsWithPanes(tabs, panes) {
  if (!Array.isArray(tabs) || !Array.isArray(panes)) return null;
  return tabs.map((tab) => ({ ...tab, panes: panes.filter((pane) => pane?.tab_id === tab?.tab_id) }));
}

/**
 * Compute the four-level workspace hygiene plan from live snapshots.
 * Never targets another project's workspace, the orchestrator's own tab, or labelled layout panes.
 * `liveAgents: null` means herdr did not answer: no relay counts as stale then, because
 * "no answer" is not "every agent is gone". The plan says so in `registryUnknown`.
 * `tabs` comes from `tabsWithPanes`; `null` (no pane data) or no known orchestrator tab
 * closes no tab, and the plan says so in `tabsUnknown`.
 */
export function planSweep({
  workspaceId = null,
  orchestratorTabId = null,
  liveAgents = [],
  relays = [],
  tabs = null,
  worktrees = [],
}) {
  const registryUnknown = !Array.isArray(liveAgents);
  if (registryUnknown) liveAgents = [];
  const liveNames = new Set(liveAgents.map((a) => a?.name).filter(Boolean));
  const livePaneIds = new Set(liveAgents.map((a) => a?.pane_id).filter(Boolean));

  const staleRelays = registryUnknown ? [] : relays.filter((r) => Boolean(r?.alive) && !liveNames.has(r.agent));

  const tabsUnknown = !Array.isArray(tabs) || !orchestratorTabId;
  const emptyTabs = tabsUnknown ? [] : tabs.filter((tab) => {
    if (!tab || !tab.tab_id) return false;
    if (workspaceId && tab.workspace_id && tab.workspace_id !== workspaceId) return false;
    if (tab.tab_id === orchestratorTabId) return false;
    if (!Array.isArray(tab.panes)) return false;
    const panes = tab.panes;
    if (panes.some((pane) => isProtectedPane(pane))) return false;
    if (panes.some((pane) => livePaneIds.has(pane?.pane_id))) return false;
    return panes.length === 0;
  });

  const untrackedReports = [];
  const prunableWorktrees = [];
  for (const wt of worktrees) {
    if (!wt || wt.isMain) continue;
    if (wt.prunable) prunableWorktrees.push(wt.path);
    if (Array.isArray(wt.untracked) && wt.untracked.length > 0) {
      untrackedReports.push({ worktree: wt.path, files: [...wt.untracked] });
    }
  }

  return { staleRelays, emptyTabs, untrackedReports, prunableWorktrees, registryUnknown, tabsUnknown };
}
