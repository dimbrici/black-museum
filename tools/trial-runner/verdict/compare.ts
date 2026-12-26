// usage: node verdict/compare.ts <manifest.tsv>
// Read-only. The manifest has one line per Harbor job: model<TAB>task<TAB>arm<TAB>jobdir
// (arm is control or skill; jobdir is used as given, relative to the current directory). No header; blank lines are skipped.
// Prints a GitHub-markdown table of verdict counts and pass rates, then one skill-minus-control line per model.
import { existsSync, readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { countVerdicts, type Verdict } from "./verdict.ts";

export type Arm = "control" | "skill";
export interface Row {
  model: string;
  task: string;
  arm: Arm;
  counts: Record<Verdict, number>;
}

export interface ManifestEntry {
  line: number;
  model: string;
  task: string;
  arm: Arm;
  jobDir: string;
}

export class ManifestError extends Error {
  readonly line: number;
  constructor(line: number, reason: string) {
    super(reason);
    this.line = line;
  }
}

const ARMS: Arm[] = ["control", "skill"];

export function parseManifest(content: string): ManifestEntry[] {
  const entries: ManifestEntry[] = [];
  const seen = new Set<string>();
  content.split("\n").forEach((raw, index) => {
    const line = index + 1;
    const text = raw.replace(/\r$/, "");
    if (text.trim() === "") return;
    const columns = text.split("\t");
    if (columns.length !== 4 || columns.some((c) => c === "")) {
      throw new ManifestError(line, "expected 4 non-empty tab-separated columns: model, task, arm, jobdir");
    }
    const [model, task, arm, jobDir] = columns;
    if (arm !== "control" && arm !== "skill") {
      throw new ManifestError(line, `arm must be control or skill, got "${arm}"`);
    }
    const key = `${model}\t${task}\t${arm}`;
    if (seen.has(key)) throw new ManifestError(line, `duplicate row for ${model} ${task} ${arm}`);
    seen.add(key);
    entries.push({ line, model, task, arm, jobDir });
  });
  return entries;
}

// Pass rate counts only pass and fail. not-run and not-graded say nothing about the skill, so they are
// left out of the denominator on purpose.
function passRate(counts: Record<Verdict, number>): string {
  const graded = counts.pass + counts.fail;
  return graded === 0 ? "n/a" : `${counts.pass}/${graded} (${Math.round((100 * counts.pass) / graded)}%)`;
}

function tableRow(model: string, task: string, arm: Arm, counts: Record<Verdict, number>): string {
  return `| ${model} | ${task} | ${arm} | ${counts.pass} | ${counts.fail} | ${counts["not-run"]} | ${counts["not-graded"]} | ${passRate(counts)} |`;
}

function sumCounts(rows: Row[]): Record<Verdict, number> {
  const total: Record<Verdict, number> = { pass: 0, fail: 0, "not-run": 0, "not-graded": 0 };
  for (const row of rows) {
    for (const verdict of Object.keys(total) as Verdict[]) total[verdict] += row.counts[verdict];
  }
  return total;
}

// The difference is taken between the exact rates and rounded once, so it can differ by a point from
// the difference of the two printed percentages.
function deltaLine(model: string, skill: Record<Verdict, number>, control: Record<Verdict, number>): string {
  const skillGraded = skill.pass + skill.fail;
  const controlGraded = control.pass + control.fail;
  const head = `${model}: skill minus control pass rate =`;
  const detail = `(skill ${skill.pass}/${skillGraded}, control ${control.pass}/${controlGraded})`;
  if (skillGraded === 0 || controlGraded === 0) return `${head} n/a ${detail}`;
  const points = Math.round((100 * skill.pass) / skillGraded - (100 * control.pass) / controlGraded);
  return `${head} ${points > 0 ? "+" : ""}${points} pts ${detail}`;
}

/** Markdown table: per model, a row per task and arm, then an `all` total per arm, then one delta line per model. */
export function table(rows: Row[]): string {
  const out = [
    "| model | task | arm | pass | fail | not-run | not-graded | pass rate |",
    "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
  ];
  const deltas: string[] = [];
  const models = [...new Set(rows.map((r) => r.model))].sort();
  for (const model of models) {
    const mine = rows.filter((r) => r.model === model);
    const tasks = [...new Set(mine.map((r) => r.task))].sort();
    for (const task of tasks) {
      for (const arm of ARMS) {
        const row = mine.find((r) => r.task === task && r.arm === arm);
        if (row) out.push(tableRow(model, task, arm, row.counts));
      }
    }
    const control = sumCounts(mine.filter((r) => r.arm === "control"));
    const skill = sumCounts(mine.filter((r) => r.arm === "skill"));
    out.push(tableRow(model, "all", "control", control), tableRow(model, "all", "skill", skill));
    deltas.push(deltaLine(model, skill, control));
  }
  if (deltas.length > 0) out.push("", ...deltas);
  return out.join("\n");
}

function isDirectory(path: string): boolean {
  return existsSync(path) && statSync(path).isDirectory();
}

function main(argv: string[]): number {
  const manifest = argv[0];
  if (!manifest) {
    console.error("usage: node verdict/compare.ts <manifest.tsv>");
    return 64;
  }
  if (!existsSync(manifest)) {
    console.error(`no such manifest: ${manifest}`);
    return 1;
  }
  let entries: ManifestEntry[];
  try {
    entries = parseManifest(readFileSync(manifest, "utf8"));
  } catch (err) {
    if (!(err instanceof ManifestError)) throw err;
    console.error(`${manifest}:${err.line}: ${err.message}`);
    return 64;
  }
  if (entries.length === 0) {
    console.error(`${manifest}: no rows`);
    return 64;
  }
  for (const entry of entries) {
    if (!isDirectory(entry.jobDir)) {
      console.error(`${manifest}:${entry.line}: jobdir not found: ${entry.jobDir}`);
      return 1;
    }
  }
  const rows: Row[] = entries.map((entry) => ({
    model: entry.model,
    task: entry.task,
    arm: entry.arm,
    counts: countVerdicts(entry.jobDir),
  }));
  console.log(table(rows));
  return 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = main(process.argv.slice(2));
}
