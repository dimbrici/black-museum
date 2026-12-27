// Which dispatches get their brief built from the package file
// (framework/helpers/build_brief.py), and the arguments for that build.
// Implementation and review briefs are never hand-written; the other roles
// still submit a brief file the Orchestrator wrote.

export const BUILT_ROLES = ["implementation", "reviewer"];

/**
 * What the worker was dispatched to do, which decides the outcomes its `orch_report` call
 * may give (lib/orch-report.mjs). It reaches the worker as `--orch-kind`.
 */
function workKind(p) {
  if (p.role === "implementation") return "implementation";
  if (p.role === "reviewer") return p.readback ? "readback" : "review";
  return "other";
}

/**
 * @param {{role: string, package?: string, briefPath?: string, reportPath: string,
 *          fixCycle?: number, findings?: string, takesBase?: boolean, readback?: boolean, client?: boolean}} p
 * @returns {{error: string} | {build: false, kind: string} | {build: true, kind: string, out: string, args: string[]}}
 */
export function briefPlan(p) {
  const pkg = p.package?.trim();
  if (!BUILT_ROLES.includes(p.role)) {
    if (p.fixCycle !== undefined || p.findings !== undefined || p.readback) {
      return { error: `refused: fixCycle, findings and readback are only for built briefs (${BUILT_ROLES.join(", ")})` };
    }
    if (!p.briefPath) return { error: `refused: role ${p.role} needs briefPath` };
    return { build: false, kind: workKind(p) };
  }
  if (p.readback && p.role !== "reviewer") return { error: "refused: readback is a reviewer dispatch" };
  if (!pkg) return { error: `refused: a ${p.role} dispatch needs package (the package id)` };
  if (p.briefPath) {
    return { error: `refused: the ${p.role} brief is built from the package; do not pass briefPath` };
  }
  const stem = p.reportPath.replace(/\.md$/, "");
  const out = `${stem}${p.fixCycle !== undefined ? `.fix${p.fixCycle}` : p.takesBase ? ".merge" : ""}.brief.md`;
  const args = [pkg, p.role, "--report", p.reportPath, "--out", out];
  if (p.fixCycle !== undefined) args.push("--fix", String(p.fixCycle));
  if (p.findings !== undefined) args.push("--findings", p.findings);
  if (p.takesBase) args.push("--takes-base");
  if (p.readback) args.push("--readback");
  if (p.client) args.push("--client");
  return { build: true, kind: workKind(p), out, args };
}
