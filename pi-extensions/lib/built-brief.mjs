// Which dispatches get their brief built from the package file
// (framework/helpers/build_brief.py), and the arguments for that build.
// Implementation and review briefs are never hand-written; the other roles
// still submit a brief file the Orchestrator wrote.

export const BUILT_ROLES = ["implementation", "reviewer"];

/**
 * @param {{role: string, package?: string, briefPath?: string, reportPath: string, marker?: string,
 *          fixCycle?: number, findings?: string, readback?: boolean}} p
 * @returns {{error: string} | {build: false} | {build: true, out: string, args: string[]}}
 */
export function briefPlan(p) {
  const pkg = p.package?.trim();
  if (!BUILT_ROLES.includes(p.role)) {
    if (p.fixCycle !== undefined || p.findings !== undefined || p.readback) {
      return { error: `refused: fixCycle, findings and readback are only for built briefs (${BUILT_ROLES.join(", ")})` };
    }
    if (!p.briefPath) return { error: `refused: role ${p.role} needs briefPath` };
    if (!p.marker?.trim()) return { error: `refused: role ${p.role} needs marker, the exact marker its brief asks for` };
    return { build: false };
  }
  if (p.readback && p.role !== "reviewer") return { error: "refused: readback is a reviewer dispatch" };
  if (!pkg) return { error: `refused: a ${p.role} dispatch needs package (the package id)` };
  if (p.briefPath) {
    return { error: `refused: the ${p.role} brief is built from the package; do not pass briefPath` };
  }
  const stem = p.reportPath.replace(/\.md$/, "");
  const out = `${stem}${p.fixCycle !== undefined ? `.fix${p.fixCycle}` : ""}.brief.md`;
  const args = [pkg, p.role, "--report", p.reportPath, "--out", out];
  if (p.fixCycle !== undefined) args.push("--fix", String(p.fixCycle));
  if (p.findings !== undefined) args.push("--findings", p.findings);
  if (p.readback) args.push("--readback");
  return { build: true, out, args };
}
