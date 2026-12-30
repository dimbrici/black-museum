/** The orch_sweep tool: clear what finished workers left behind. The rules are in orch-hygiene.mjs. */

import { existsSync } from "node:fs";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import { herdrResult, type HerdrPane } from "./commands.ts";
import { markTold, relayAlive, relayIndex, sh, type HerdrAgent } from "./live-workers.ts";
import { parseWorktrees, planSweep, tabsWithPanes } from "./orch-hygiene.mjs";
import { orchestratorOnly } from "./run-identity.mjs";
import { freshResult } from "./session-turn.mjs";

export function registerSweepTool(pi: ExtensionAPI) {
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
        ? tabs?.find((t: { panes: HerdrPane[] }) => t.panes.some((p) => p?.pane_id === myPaneId))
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
          if (res.code !== 0) continue;
          killedRelays.push(relay.script);
          markTold(index[relay.agent]);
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
      for (const relay of plan.staleRelays) {
        const entry = index[relay.agent];
        const outcome = freshResult(entry?.result, entry?.armedAt)?.result?.outcome;
        lines.push(`    ${relay.agent} is gone${outcome ? `, it had reported ${outcome}` : " and had reported nothing"}`);
      }
      for (const item of plan.untrackedReports) {
        lines.push(`    ${item.worktree}: ${item.files.join(", ")}`);
      }

      return {
        content: [{ type: "text", text: lines.join("\n") }],
        details: { dryRun, plan, killedRelays, closedTabs, pruned },
      };
    },
  });
}
