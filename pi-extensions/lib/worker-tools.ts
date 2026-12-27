/** The Orchestrator's tools for single workers: orch_consult, orch_status and orch_stop. */

import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { StringEnum } from "@earendil-works/pi-ai";
import { Type } from "typebox";
import { herdrResult, POLL_MS, sleep } from "./commands.ts";
import { DEFAULT_CONFIRM_MS, launchWorker } from "./launch-worker.ts";
import { agentLookup, markTold, relayAlive, relayIndex, sh } from "./live-workers.ts";
import { modelFromSession } from "./model-route.ts";
import { isProtectedPane } from "./orch-hygiene.mjs";
import { readResult, resultPathFor } from "./orch-report.mjs";
import { orchestratorOnly } from "./run-identity.mjs";
// The relay uses the same helpers, so the settle gate and the status line can never disagree.
import { freshResult, lastSavedTurn } from "./session-turn.mjs";

const DEFAULT_STOP_MS = 60_000;

/** The roles orch_consult starts. A package's executor and reviewer are started by bm_next. */
const DISPATCH_ROLES = [
  "planning",
  "architect",
  "interlocutor",
  "deliberation",
  "research",
] as const;

/** One worker as orch_status reports it. */
interface StatusRow {
  agent: string;
  exists: boolean | "unknown";
  state: string;
  lookupError?: string;
  pane: string | null;
  cwd: string | null;
  model: string | null;
  relay: { script: string; task?: string; alive: boolean } | null;
  result?: { outcome?: string } | null;
  lastTurn?: { savedAt: string } | null;
}

/** What orch_stop did with one worker. */
interface StopRow {
  agent: string;
  found: boolean;
  pane: string | null;
  outcome?: string;
  paneClosed?: boolean;
  paneProtected?: boolean;
  paneCloseError?: string;
  tabClosed?: boolean;
  tabId?: string;
  tabCloseError?: string;
}

export function registerWorkerTools(pi: ExtensionAPI) {
  pi.registerTool({
    name: "orch_consult",
    label: "Dispatch worker",
    description:
      "Start a planning or decision worker (never a package's executor or reviewer: bm_next starts those) on the model its ROLE is assigned in .planning/orch/roles/models.yaml, " +
      "pin that model explicitly, submit a brief file, arm a watch-only relay, and confirm the agent started a turn. " +
      "Orchestrator-only; refuses an unassigned role or an unready provider with no fallback.",
    promptSnippet: "Start a worker on its role's assigned model and arm a completion relay",
    promptGuidelines: [
      "Use orch_consult instead of hand-typing 'herdr agent start' so the worker always runs the model its role is assigned; never pass a model yourself.",
      "Give orch_consult a role, an agent name, the report path and a brief file path. A worker that stops with its report written settles its relay; a verdict, a block or a question comes from its orch_report call.",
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
      const details: StatusRow[] = [];
      const lines: string[] = [];

      for (const name of params.agents) {
        const found = await agentLookup(pi, name);
        const info = found.state === "found" ? found.agent : undefined;
        const relay = relays[name];
        const model = modelFromSession(info?.agent_session?.value);
        const row: StatusRow = {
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

    async execute(_id, params, _signal, _onUpdate, ctx: ExtensionContext) {
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);

      const relays = relayIndex(ctx.cwd);
      const closePane = params.closePane !== false;
      const closeTab = params.closeTab !== false;
      const timeout = params.timeoutMs ?? DEFAULT_STOP_MS;
      const lines: string[] = [];
      const details: StopRow[] = [];

      for (const name of params.agents) {
        const lookup = await agentLookup(pi, name);
        const before = lookup.state === "found" ? lookup.agent : undefined;
        const pane = before?.pane_id;
        const row: StopRow = { agent: name, found: Boolean(before), pane: pane ?? null };

        if (lookup.state === "absent") {
          row.outcome = "already gone";
          markTold(relays[name]);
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
        if (gone) markTold(relays[name]);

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
              if (Array.isArray(paneList) && !paneList.some((p) => p?.tab_id === tabId)) {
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
}
