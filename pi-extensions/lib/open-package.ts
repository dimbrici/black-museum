/**
 * orch_open's engine: turn judgments into an open package.
 *
 * The caller says what only a mind can: the goal, the answers to the risk questions, which files
 * may change, what will be claimed. open_package.py fills in every fact and writes the package
 * file; this file closes a replaced package's workers and writes the first ledger section.
 */

import { packageLedger } from "./ledger-update.ts";
import { closeOwn, readDispatches } from "./lanes.ts";
import type { Dispatch, LaneName, Sighting } from "./lanes.ts";
import type { Route } from "./next-step.ts";

export interface OpenRequest {
  cwd: string;
  /** Where reports go; a setting of the machine, not a judgment. */
  reportDir: string;
  /** The package this one corrects: its fields are copied and its branch is continued. */
  replaces?: string;
  /** The judgments, as open_package.py lists them. */
  [judgment: string]: unknown;
}

export interface OpenDeps {
  /** Run open_package.py with this request. */
  run(request: string): Promise<{ code: number; stdout: string; stderr: string }>;
  see(worker: Dispatch): Promise<Sighting>;
}

/** What open_package.py prints. */
interface Opened {
  id: string;
  branch: string;
  base: string;
  commit: string;
  report: string;
  route: Route;
  reason: string;
  checks: string[];
  checks_from: string | null;
  replaces: string | null;
  changed: string[];
  notes: string[];
}

export async function openPackage({ cwd, reportDir, ...judgments }: OpenRequest, deps: OpenDeps): Promise<{ id: string; text: string }> {
  const { replaces } = judgments;
  if (replaces) await refuseLiveWorkers(cwd, replaces, deps);
  const res = await deps.run(JSON.stringify({ ...judgments, report_dir: reportDir }));
  if (res.code !== 0) {
    const problems = (res.stderr || res.stdout).trim().split("\n").map((l) => `  - ${l.replace(/^open_package: /, "")}`);
    throw new Error(`no package was opened:\n${problems.join("\n")}`);
  }
  const pkg: Opened = JSON.parse(res.stdout);
  if (replaces) closeOwn(cwd, replaces);
  const facts = [`route: ${pkg.route} (${pkg.reason})`, `base: ${pkg.base} at ${pkg.commit}`, `branch: ${pkg.branch}`];
  if (pkg.replaces) facts.push(`replaces: ${pkg.replaces}`, `changed: ${pkg.changed.join(", ") || "nothing"}`);
  packageLedger(cwd, pkg.id).append("READY", facts.join("\n"));
  return { id: pkg.id, text: describe(pkg) };
}

/** Two packages must not write the same work. */
async function refuseLiveWorkers(cwd: string, id: string, deps: OpenDeps): Promise<void> {
  const workers = Object.entries(readDispatches(cwd, id)) as [LaneName, Dispatch][];
  for (const [, worker] of workers) {
    if (worker.own || worker.void) continue;
    if ((await deps.see(worker)).agent !== "gone") {
      throw new Error(`${worker.agent} is still there for ${id}. Stop it with orch_stop first, then open the package that replaces ${id}.`);
    }
  }
}

function describe(pkg: Opened): string {
  const lines = [
    `${pkg.id} is open: branch ${pkg.branch} from ${pkg.base}, ${pkg.route} (${pkg.reason}).`,
    `checks${pkg.checks_from ? ` (the same as ${pkg.checks_from})` : ""}: ${pkg.checks.join("; ") || "none, no command of the repository concerns these files"}`,
    ...pkg.notes.map((note) => `note: ${note}`),
  ];
  if (pkg.replaces) lines.push(`It replaces ${pkg.replaces}, which is closed; the work done there goes along.`);
  const own = pkg.route === "low-risk" ? `, or with self: true to do the work yourself` : "";
  lines.push(`NEXT: call orch_run for ${pkg.id} to start a worker${own}.`);
  return lines.join("\n");
}
