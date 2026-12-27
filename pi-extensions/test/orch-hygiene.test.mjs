import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, test } from "node:test";
import {
  isProtectedPane,
  parseWorktrees,
  planSweep,
  reportPathProblem,
  tabsWithPanes,
  validateAgentName,
  validateTabLabel,
} from "../lib/orch-hygiene.mjs";

describe("validateAgentName (<task>_<role>)", () => {
  test("accepts standard <task>_<role> names", () => {
    for (const name of ["t107_executor", "t107_reviewer", "t111_researcher", "t105_interlocutor", "qp-4_architect"]) {
      assert.deepEqual(validateAgentName(name), { ok: true }, name);
    }
  });

  test("rejects bare names without underscore, uppercase, or overlong names", () => {
    for (const bad of ["", "executor", "T107_executor", "_executor", "t107_", "t107_a".repeat(10), "t107 executor"]) {
      const res = validateAgentName(bad);
      assert.equal(res.ok, false, `expected reject for ${JSON.stringify(bad)}`);
      assert.ok(res.reason.length > 0);
    }
  });
});

describe("validateTabLabel (<task> - <description>)", () => {
  test("accepts <task> - <description>", () => {
    for (const label of ["t101 - routing refinement", "qp-012 - skill wiring", "t42 - fix relay"]) {
      assert.deepEqual(validateTabLabel(label), { ok: true }, label);
    }
  });

  test("rejects untitled or missing separator/parts", () => {
    for (const bad of ["", "   ", "t101", "t101-routing", " - description", "t101 - ", "t101 -   "]) {
      const res = validateTabLabel(bad);
      assert.equal(res.ok, false, `expected reject for ${JSON.stringify(bad)}`);
      assert.ok(res.reason.length > 0);
    }
  });
});

describe("isProtectedPane (labelled human layout panes)", () => {
  test("treats any pane with a non-empty label as protected", () => {
    assert.equal(isProtectedPane({ pane_id: "p1", label: "tsk" }), true);
    assert.equal(isProtectedPane({ pane_id: "p2", label: "Sidebar" }), true);
  });

  test("unlabelled panes are not protected", () => {
    assert.equal(isProtectedPane({ pane_id: "p3" }), false);
    assert.equal(isProtectedPane({ pane_id: "p4", label: "" }), false);
    assert.equal(isProtectedPane({ pane_id: "p5", label: "   " }), false);
    assert.equal(isProtectedPane(null), false);
  });
});

describe("parseWorktrees (git worktree list --porcelain)", () => {
  test("parses main, active linked, and prunable worktrees", () => {
    const porcelain = [
      "worktree /repo/main",
      "HEAD aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "branch refs/heads/main",
      "",
      "worktree /repo/wt-active",
      "HEAD bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
      "branch refs/heads/feat/lane-a",
      "",
      "worktree /repo/wt-gone",
      "HEAD cccccccccccccccccccccccccccccccccccccccc",
      "branch refs/heads/feat/lane-b",
      "prunable gitdir file points to non-existent location",
      "",
    ].join("\n");

    const parsed = parseWorktrees(porcelain);
    assert.deepEqual(parsed, [
      { path: "/repo/main", branch: "refs/heads/main", prunable: false, isMain: true },
      { path: "/repo/wt-active", branch: "refs/heads/feat/lane-a", prunable: false, isMain: false },
      { path: "/repo/wt-gone", branch: "refs/heads/feat/lane-b", prunable: true, isMain: false },
    ]);
  });
});

describe("planSweep (four-level hygiene)", () => {
  test("identifies stale relays, empty tabs in own workspace, skips labelled/other-workspace/orchestrator tabs", () => {
    const plan = planSweep({
      workspaceId: "w1",
      orchestratorTabId: "w1:t0",
      liveAgents: [
        { name: "orchestrator", pane_id: "w1:p0" },
        { name: "t10_executor", pane_id: "w1:p1" },
      ],
      relays: [
        { agent: "t10_executor", script: "/tmp/orch/r/T10-watch.sh", alive: true },
        { agent: "t09_reviewer", script: "/tmp/orch/r/T09-watch.sh", alive: true },
        { agent: "t08_executor", script: "/tmp/orch/r/T08-watch.sh", alive: false },
      ],
      tabs: [
        { tab_id: "w1:t0", workspace_id: "w1", label: "orchestrator", panes: [{ pane_id: "w1:p0" }] },
        { tab_id: "w1:t1", workspace_id: "w1", label: "t10 - active", panes: [{ pane_id: "w1:p1" }] },
        { tab_id: "w1:t2", workspace_id: "w1", label: "t09 - done", panes: [] },
        { tab_id: "w1:t3", workspace_id: "w1", label: "t08 - has layout", panes: [{ pane_id: "w1:p9", label: "tsk" }] },
        { tab_id: "w2:t1", workspace_id: "w2", label: "other project", panes: [] },
      ],
      worktrees: [
        { path: "/repo/main", branch: "refs/heads/main", prunable: false, isMain: true, untracked: ["ignored.md"] },
        { path: "/repo/wt-1", branch: "refs/heads/feat/a", prunable: false, isMain: false, untracked: ["report.md"] },
        { path: "/repo/wt-2", branch: "refs/heads/feat/b", prunable: true, isMain: false, untracked: [] },
      ],
    });

    assert.deepEqual(plan.staleRelays, [{ agent: "t09_reviewer", script: "/tmp/orch/r/T09-watch.sh", alive: true }]);
    assert.deepEqual(plan.emptyTabs, [{ tab_id: "w1:t2", workspace_id: "w1", label: "t09 - done", panes: [] }]);
    assert.deepEqual(plan.untrackedReports, [{ worktree: "/repo/wt-1", files: ["report.md"] }]);
    assert.deepEqual(plan.prunableWorktrees, ["/repo/wt-2"]);
  });

  test("an unknown registry kills no relay: herdr not answering is not every agent gone", () => {
    const plan = planSweep({
      liveAgents: null,
      relays: [
        { agent: "t10_executor", script: "/tmp/orch/r/T10-watch.sh", alive: true },
        { agent: "t09_reviewer", script: "/tmp/orch/r/T09-watch.sh", alive: true },
      ],
    });
    assert.deepEqual(plan.staleRelays, []);
    assert.equal(plan.registryUnknown, true);
  });

  test("a known registry is not reported as unknown", () => {
    assert.equal(planSweep({ liveAgents: [] }).registryUnknown, false);
  });

  const lib = (name) => readFileSync(join(import.meta.dirname, "..", "lib", name), "utf8");

  test("orch_sweep passes null, not an empty list, when herdr agent list fails", () => {
    const text = lib("sweep-tool.ts");
    assert.doesNotMatch(text, /\["agent", "list"\]\)\)\?\.agents \?\? \[\]/, "a failed agent list must not become an empty list");
    assert.match(text, /plan\.registryUnknown/);
  });

  test("the tools enforce naming, the protected-pane check and the empty-tab close", () => {
    const launch = lib("launch-worker.ts");
    assert.match(launch, /validateAgentName/);
    assert.match(launch, /validateTabLabel/);
    const stop = lib("worker-tools.ts");
    assert.match(stop, /isProtectedPane/);
    assert.match(stop, /"tab",\s*"close"/);
    const sweep = lib("sweep-tool.ts");
    assert.match(sweep, /"tab",\s*"close"/);
    assert.match(sweep, /name:\s*"orch_sweep"/);
  });
});

// Contract: the shapes below are herdr 0.9.1's real output (test/fixtures/herdr-0.9.1),
// not hand-written. `tab list` has a pane_count but no panes; panes come from `pane list`.
describe("sweep against real herdr 0.9.1 output", () => {
  const fixture = (name) =>
    JSON.parse(readFileSync(join(dirname(fileURLToPath(import.meta.url)), "fixtures/herdr-0.9.1", name), "utf8")).result;
  const rawTabs = fixture("tab-list.json").tabs;
  const rawPanes = fixture("pane-list.json").panes;

  test("the real tab list carries no panes array", () => {
    for (const tab of rawTabs) assert.equal("panes" in tab, false);
  });

  test("raw tabs without pane data close nothing", () => {
    const plan = planSweep({ workspaceId: "w1", orchestratorTabId: "w1:t1", tabs: tabsWithPanes(rawTabs, undefined) });
    assert.deepEqual(plan.emptyTabs, []);
    assert.equal(plan.tabsUnknown, true);
  });

  test("tabs whose panes the pane list shows are not empty", () => {
    const tabs = tabsWithPanes(rawTabs, rawPanes);
    assert.deepEqual(tabs.map((t) => t.panes.length), [1, 1]);
    const plan = planSweep({ workspaceId: "w1", orchestratorTabId: "w1:t1", tabs });
    assert.deepEqual(plan.emptyTabs, []);
    assert.equal(plan.tabsUnknown, false);
  });

  test("a tab with no pane in the pane list is empty", () => {
    const tabs = tabsWithPanes(rawTabs, rawPanes.filter((p) => p.tab_id !== "w1:t2"));
    const plan = planSweep({ workspaceId: "w1", orchestratorTabId: "w1:t1", tabs });
    assert.deepEqual(plan.emptyTabs.map((t) => t.tab_id), ["w1:t2"]);
  });

  test("a labelled real pane protects its tab", () => {
    const tabs = tabsWithPanes(rawTabs, rawPanes);
    assert.equal(isProtectedPane(tabs[0].panes[0]), true);
  });

  test("without a known orchestrator tab nothing is closed", () => {
    const tabs = tabsWithPanes(rawTabs, rawPanes.filter((p) => p.tab_id !== "w1:t2"));
    const plan = planSweep({ workspaceId: "w1", orchestratorTabId: null, tabs });
    assert.deepEqual(plan.emptyTabs, []);
    assert.equal(plan.tabsUnknown, true);
  });
});

describe("reportPathProblem (a report stays in its own lane)", () => {
  const roots = ["/work/harness3", "/work/harness3.worktrees", "/tmp/orch/harness3"];

  test("paths in the repo, its worktrees and its own lane folder are fine", () => {
    for (const path of [
      "/work/harness3/.planning/ledger/T3-report.md",
      "/work/harness3.worktrees/T3/notes.md",
      "/tmp/orch/harness3/reports/T3/implementation.md",
    ]) {
      assert.equal(reportPathProblem(path, roots), null, path);
    }
  });

  test("another project's lane is refused, and the message names the allowed places", () => {
    const problem = reportPathProblem("/tmp/orch/catalog/reports/T3/implementation.md", roots);
    assert.match(problem, /outside this lane/);
    assert.match(problem, /\/work\/harness3/);
  });

  test("a path that climbs out with .. is refused", () => {
    assert.ok(reportPathProblem("/work/harness3/../catalog/r.md", roots));
  });

  test("a sibling with the same name prefix is not inside", () => {
    assert.ok(reportPathProblem("/work/harness3-other/r.md", roots));
  });

  test("the root itself is not a report file", () => {
    assert.ok(reportPathProblem("/work/harness3", roots));
  });
});
