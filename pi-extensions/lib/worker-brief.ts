/** The brief a worker gets and the skills that go with it, ready to send or refused. */

import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import type { briefPlan } from "./built-brief.mjs";
import { absolute, asJson, ROLES_RELATIVE, runHelper } from "./commands.ts";
import { sh } from "./live-workers.ts";
import { briefMismatch } from "./relay-script.mjs";

const SKILLS_RELATIVE = ".planning/orch/skills";
const SKILL_RESOLVER_RELATIVE = ".planning/orch/roles/resolve_skills.py";
const BUILD_BRIEF_RELATIVE = ".planning/orch/roles/build_brief.py";
const MAX_BRIEF_BYTES = 100_000;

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
 * The brief a worker will get, ready to send, or a thrown refusal: built from the package
 * file or taken from the caller, then checked for size and for the report path the
 * worker writes. It starts nothing; the caller launches the worker.
 */
export async function prepareBrief(
  pi: ExtensionAPI,
  ctx: ExtensionContext,
  params: { role: string; briefPath?: string; allowUnmatchedBrief?: boolean; reportPath: string },
  plan: Exclude<ReturnType<typeof briefPlan>, { error: string }>,
  reportPath: string,
) {
  const cwd = ctx.cwd;
  let skills: string[];
  let briefPath: string;
  let deliveryRoute: string | undefined;
  if (plan.build) {
    // Implementation and review briefs are built from the package file and the
    // deliver-task fragments; the build also picks the skills to attach.
    const built = await runHelper(pi, ctx, BUILD_BRIEF_RELATIVE, plan.args);
    if (built.code !== 0) throw new Error(`refused: ${(built.stderr || built.stdout).trim() || "brief build failed"}`);
    const result = asJson<{ brief?: string; skills?: string[]; route?: unknown }>(built.stdout);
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
