/**
 * Lessons: what went wrong before in this repository, and the rule it taught.
 *
 *   .planning/lessons/index.md     built here from the two folders, never by hand
 *   .planning/lessons/bugs/        one file per bug with its failing test, written once
 *   .planning/lessons/rules/       one file per lesson: the rule, and the bugs behind it
 *   .planning/lessons/verdicts/    one file per judged bug: is it a real problem, could a better
 *                                  plan have prevented it, and why
 *
 * The files are meant to be committed. The link from a lesson to its bugs is kept only in the
 * lesson, so a bug file never has to change. A person may edit a lesson file by hand; the only
 * line written again here is `bugs:`. The verdict sits beside the bug, not in it, so a bug file
 * stays as written and a person can overrule the judge by editing the verdict file. No model
 * is asked here (lesson-judge.ts does that).
 */

import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export const LESSONS_DIR = ".planning/lessons";

const NAME = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const STATUSES = ["on", "off", "locked"];
const IN_PLAN = ["yes", "no", "wrong", "unknown"];
/** A bug waits for a lesson when it is `real` and a better plan could have prevented it. The others are kept aside. */
export const VERDICTS = ["real", "far-fetched", "wrong"];
/** A bug file is evidence, so tools that tidy Markdown are told to leave it alone. */
const UNTOUCHED = "<!-- markdownlint-disable -->\n<!-- prettier-ignore-start -->\n";
const UNTOUCHED_END = "<!-- prettier-ignore-end -->\n";
const FIELDS = ["lesson", "rule", "should_have", "did", "test", "fix", "in_plan", "planner_had"];

export interface Learned {
  bug: string;
  /** False when a bug with the same test was saved before. */
  saved: boolean;
  lesson: string;
  notes: string[];
}

interface Lesson {
  name: string;
  rule: string;
  bugs: string[];
  status: string;
  reason: string;
  /** Why bm must not write into the file, if a hand or a merge left it so. */
  broken: string;
}

interface Bug {
  id: string;
  plannerHad: string[];
}

const folder = (repo: string, ...parts: string[]) => join(repo, LESSONS_DIR, ...parts);
const names = (dir: string) => (existsSync(dir) ? readdirSync(dir).filter((file) => file.endsWith(".md")).sort() : []);
/** A checkout may give the files other line ends. */
const read = (file: string) => readFileSync(file, "utf8").replace(/\r\n/g, "\n");
const list = (value: string) => value.split(",").map((part) => part.trim()).filter(Boolean);
/** What makes two tests the same one: an editor or a commit hook may trim spaces and lines. */
const same = (test: string) => test.replace(/[ \t\r]+$/gm, "").replace(/^\n+|\n+$/g, "");

/** `key: value` lines; an indented line goes on with the value above it. */
function fields(text: string): Record<string, string> {
  const found: Record<string, string> = {};
  let key = "";
  for (const line of text.split(/\r?\n/)) {
    const start = /^([a-z][a-z ]*):(.*)$/i.exec(line);
    if (start) {
      key = start[1].toLowerCase();
      found[key] = start[2].trim();
    } else if (key && /^\s+\S/.test(line)) found[key] = `${found[key]} ${line.trim()}`.trim();
    else key = "";
  }
  return found;
}

/** The `bugs:` line and the indented lines that go on with it. */
const BUGS_LINE = /^bugs:.*(\r?\n[ \t]+\S.*)*/im;

function broken(text: string, bugs: string[]): string {
  if (/^(<{7}|>{7})( |$)/m.test(text)) return "has merge conflict markers; solve the conflict first";
  // An id that starts a line anywhere else is a list written another way.
  const listed = /^\s*([-*+]|\d+[.)])?\s*B\d{8}-/m.test(text.replace(BUGS_LINE, ""));
  if (listed || bugs.some((id) => !/^B[\w-]+$/.test(id))) return "needs its bug ids on the bugs: line, with commas between them and nothing else";
  return "";
}

function readLesson(repo: string, file: string): Lesson {
  const text = read(folder(repo, "rules", file));
  const found = fields(text);
  const bugs = list(found.bugs ?? "");
  return {
    name: file.slice(0, -".md".length),
    rule: found.rule ?? "",
    bugs,
    status: (found.status ?? "").toLowerCase(),
    reason: found.reason ?? "",
    broken: broken(text, bugs),
  };
}

function readBug(repo: string, file: string): Bug {
  const [head] = read(folder(repo, "bugs", file)).split(/^test:[ \t]*$/m);
  return { id: file.slice(0, -".md".length), plannerHad: list(fields(head)["planner had the lesson"] ?? "") };
}

const lessons = (repo: string) => names(folder(repo, "rules")).map((file) => readLesson(repo, file));
const bugsOf = (repo: string) => names(folder(repo, "bugs")).map((file) => readBug(repo, file));

/** The count of a lesson is worked out here, never typed. */
function ranked(repo: string): { lesson: Lesson; line: string }[] {
  const bugs = new Map(bugsOf(repo).map((bug) => [bug.id, bug]));
  return lessons(repo)
    .map((lesson) => {
      const linked = lesson.bugs.flatMap((id) => bugs.get(id) ?? []);
      const after = linked.filter((bug) => bug.plannerHad.includes(lesson.name)).length;
      const count = `${linked.length} bug${linked.length === 1 ? "" : "s"} (${after} after the planner had it)`;
      return { lesson, size: linked.length, after, line: `${count} | ${lesson.name} | ${lesson.rule}` };
    })
    .sort((a, b) => b.size - a.size || b.after - a.after || a.lesson.name.localeCompare(b.lesson.name));
}

/** The lessons that are on, strongest first. Writes nothing. */
export function listLessons(repo: string): string[] {
  return ranked(repo).filter(({ lesson }) => lesson.status !== "off").map(({ line }) => line);
}

export interface Verdict {
  verdict: string;
  why: string;
  model: string;
  /** yes or no: could a better plan have prevented it? Empty when the judge did not say. */
  plan?: string;
  planWhy?: string;
}

/** The verdict on a bug, or undefined while nobody has judged it. */
export function verdictOn(repo: string, id: string): Verdict | undefined {
  const file = folder(repo, "verdicts", `${id}.md`);
  if (!existsSync(file)) return undefined;
  const found = fields(readFileSync(file, "utf8"));
  return { verdict: (found.verdict ?? "").toLowerCase(), why: found.why ?? "", model: found.model ?? "", plan: (found.plan ?? "").toLowerCase(), planWhy: found["plan why"] ?? "" };
}

/** Written once. Only a person changes it afterwards. */
export function recordVerdict(repo: string, id: string, { verdict, why, model, plan, planWhy }: Verdict, date: string): void {
  const oneLine = (text: string) => text.replace(/\s+/g, " ").trim();
  const prevented = plan ? `plan: ${plan}\nplan why: ${oneLine(planWhy ?? "")}\n` : "";
  // Another run may have judged it in the meantime; the first verdict stays.
  if (verdictOn(repo, id)) return;
  mkdirSync(folder(repo, "verdicts"), { recursive: true });
  writeFileSync(folder(repo, "verdicts", `${id}.md`), `${UNTOUCHED}verdict: ${verdict}\nwhy: ${oneLine(why)}\nmodel: ${model}\n${prevented}date: ${date}\n${UNTOUCHED_END}`, { flag: "wx" });
  rebuildIndex(repo);
}

const notReal = (verdict?: Verdict) => verdict !== undefined && verdict.verdict !== "real" && VERDICTS.includes(verdict.verdict);
const noPlan = (verdict?: Verdict) => verdict?.verdict === "real" && verdict.plan === "no";

/** Saved bugs that no lesson links yet. They may wait; they are not a fault. */
function unsorted(repo: string): string[] {
  const linked = new Set(lessons(repo).flatMap(({ bugs }) => bugs));
  return bugsOf(repo).map(({ id }) => id).filter((id) => !linked.has(id));
}

/** The bugs no lesson links: those still waiting for one, and those the judge kept aside. */
function split(repo: string) {
  const all = unsorted(repo).map((id) => ({ id, verdict: verdictOn(repo, id) }));
  return {
    waiting: all.filter(({ verdict }) => !notReal(verdict) && !noPlan(verdict)),
    rejected: all.filter(({ verdict }) => notReal(verdict)),
    unpreventable: all.filter(({ verdict }) => noPlan(verdict)),
  };
}

export function notInLessons(repo: string): { waiting: number; rejected: number } {
  const bugs = split(repo);
  return { waiting: bugs.waiting.length, rejected: bugs.rejected.length + bugs.unpreventable.length };
}

export function rebuildIndex(repo: string): void {
  const off = ranked(repo).filter(({ lesson }) => lesson.status === "off");
  const parts = ["# Lessons", "Built from bugs/ and rules/. Do not edit."];
  const on = listLessons(repo);
  if (on.length > 0) parts.push(on.join("\n"));
  if (off.length > 0) parts.push("## Off", off.map(({ lesson, line }) => `${line} (off: ${lesson.reason})`).join("\n"));
  const bugs = split(repo);
  if (bugs.waiting.length > 0) parts.push("## Waiting for a lesson", bugs.waiting.map(({ id, verdict }) => (verdict?.verdict === "real" ? `${id} (judged real)` : id)).join("\n"));
  if (bugs.rejected.length > 0) parts.push("## Rejected by the judge", bugs.rejected.map(({ id, verdict }) => `${id} | ${verdict!.verdict} | ${verdict!.why}`).join("\n"));
  if (bugs.unpreventable.length > 0) parts.push("## Real, but a better plan would not have prevented it", bugs.unpreventable.map(({ id, verdict }) => `${id} | ${verdict!.planWhy}`).join("\n"));
  writeFileSync(folder(repo, "index.md"), `${parts.join("\n\n")}\n`);
}

function oneLineField(input: Record<string, unknown>, key: string, fallback?: string): string {
  const value = input[key] ?? fallback;
  if (typeof value !== "string" || !value.trim()) throw new Error(`the lesson needs "${key}"`);
  if (value.trim().includes("\n")) throw new Error(`"${key}" must be one line`);
  return value.trim();
}

/** Everything is checked before anything is written. */
function parse(input: Record<string, unknown>) {
  for (const key of Object.keys(input)) if (!FIELDS.includes(key)) throw new Error(`unknown field "${key}"; the fields are ${FIELDS.join(", ")}`);
  const line = (key: string, fallback?: string) => oneLineField(input, key, fallback);
  const lesson = line("lesson");
  if (!NAME.test(lesson)) throw new Error(`a lesson name is small letters, digits and hyphens, such as outside-calls-can-fail; not ${JSON.stringify(lesson)}`);
  return { lesson, rule: input.rule === undefined ? undefined : line("rule"), ...parseBug(input) };
}

function parseBug(input: Record<string, unknown>) {
  const line = (key: string, fallback?: string) => oneLineField(input, key, fallback);
  const test = typeof input.test === "string" ? same(input.test) : "";
  if (!test.trim()) throw new Error("a lesson needs the failing test that shows the bug, copied in full");
  const inPlan = line("in_plan", "unknown");
  if (!IN_PLAN.includes(inPlan)) throw new Error(`"in_plan" is one of ${IN_PLAN.join(", ")}`);
  return {
    test,
    inPlan,
    shouldHave: line("should_have"),
    did: line("did"),
    fix: line("fix", "unknown"),
    plannerHad: line("planner_had", "none"),
  };
}

/**
 * Saves the bug unless it is there already, and says which file holds it.
 *
 * The id is the day and a hash, not a counter, so two branches cannot give different bugs the
 * same one. A bug is known again by the hash in its file name, never by what the file holds,
 * which a tool or a hand may have changed. Its test is what makes it the same bug. Once the
 * planner had this lesson, a return with another fix is a new bug: that is what the second count
 * counts.
 */
function saveBug(repo: string, bug: ReturnType<typeof parseBug> & { lesson?: string }, date: string): { id: string; saved: boolean } {
  const returned = bug.lesson !== undefined && list(bug.plannerHad).includes(bug.lesson);
  const identity = returned ? [bug.test, bug.lesson, bug.fix].join("\0") : bug.test;
  const hash = createHash("sha256").update(identity).digest("hex").slice(0, 8);
  const old = names(folder(repo, "bugs")).find((file) => file.endsWith(`-${hash}.md`));
  if (old) return { id: old.slice(0, -".md".length), saved: false };
  const id = `B${date.replaceAll("-", "")}-${hash}`;
  const longest = Math.max(2, ...(bug.test.match(/`+/g) ?? []).map((run) => run.length));
  const fence = "`".repeat(longest + 1);
  const head = [
    `id: ${id}`,
    `date: ${date}`,
    `should have: ${bug.shouldHave}`,
    `did: ${bug.did}`,
    `fix: ${bug.fix}`,
    `in the plan: ${bug.inPlan}`,
    `planner had the lesson: ${bug.plannerHad}`,
  ].join("\n");
  mkdirSync(folder(repo, "bugs"), { recursive: true });
  // Written whole or not at all: a call that is cut off leaves no half a bug behind.
  const part = folder(repo, "bugs", `${id}.part`);
  writeFileSync(part, `${UNTOUCHED}${head}\n\ntest:\n\n${fence}text\n${bug.test}\n${fence}\n${UNTOUCHED_END}`);
  renameSync(part, folder(repo, "bugs", `${id}.md`));
  return { id, saved: true };
}

/** A new lesson file, or one more bug on the `bugs:` line of an old one. */
function link(repo: string, name: string, id: string, rule: string): void {
  const file = folder(repo, "rules", `${name}.md`);
  if (!existsSync(file)) {
    mkdirSync(folder(repo, "rules"), { recursive: true });
    writeFileSync(file, `rule: ${rule}\nbugs: ${id}\nstatus: on\nreason:\n`, { flag: "wx" });
    return;
  }
  const { bugs } = readLesson(repo, `${name}.md`);
  if (bugs.includes(id)) return;
  const text = readFileSync(file, "utf8");
  const line = `bugs: ${[...bugs, id].join(", ")}`;
  writeFileSync(file, BUGS_LINE.test(text) ? text.replace(BUGS_LINE, line) : `${text.replace(/\n*$/, "\n")}${line}\n`);
}

/**
 * Save a bug that has no lesson yet. The same test saved before is the same bug, so this can be
 * run again. Returns the bug's id.
 */
export function keep(repo: string, input: Record<string, unknown>, date: string): { bug: string; saved: boolean } {
  const bug = parseBug(input);
  const { id, saved } = saveBug(repo, bug, date);
  if (saved) rebuildIndex(repo);
  return { bug: id, saved };
}

/**
 * Save the bug, link it to its lesson and rebuild the index. The same test learned again saves
 * no second bug, so a call that was cut off can simply be made again.
 */
export function learn(repo: string, input: Record<string, unknown>, date: string): Learned {
  const bug = parse(input);
  const known = lessons(repo);
  const lesson = known.find(({ name }) => name === bug.lesson);
  if (!lesson && !bug.rule) throw new Error(`${bug.lesson} is a new lesson, so it needs "rule"`);
  if (lesson?.broken) throw new Error(`${LESSONS_DIR}/rules/${lesson.name}.md ${lesson.broken}`);
  if (lesson && bug.rule && lesson.rule !== bug.rule) {
    throw new Error(`${bug.lesson} already says: ${lesson.rule}\nLeave "rule" out to add the bug to it, or give the new lesson another name. To change the words, edit the file.`);
  }
  const { id, saved } = saveBug(repo, bug, date);
  link(repo, bug.lesson, id, bug.rule ?? "");
  rebuildIndex(repo);
  const notes = saved ? [] : [`${id} was saved before with this test; its file stays as it was.`];
  if (lesson?.status === "off") notes.push(`${lesson.name} is off: ${lesson.reason}`);
  return { bug: id, saved, lesson: bug.lesson, notes };
}

/**
 * A bug file is evidence: its content must be what the commit that added it holds. Without a
 * Git history there is nothing to compare with.
 */
function rewritten(repo: string): string[] {
  const git = (...args: string[]) => spawnSync("git", ["-C", repo, ...args], { encoding: "utf8", maxBuffer: 16 * 1024 * 1024 });
  const log = git("log", "--reverse", "--no-renames", "--diff-filter=A", "--relative", "--name-only", "--format=commit %H", "--", `${LESSONS_DIR}/bugs`);
  if (log.status !== 0) return [];
  const first = new Map<string, string>();
  let commit = "";
  for (const line of log.stdout.split("\n")) {
    if (line.startsWith("commit ")) commit = line.slice("commit ".length);
    else if (line && !first.has(line)) first.set(line, commit);
  }
  return [...first].flatMap(([file, added]) => {
    if (!existsSync(join(repo, file))) return [`${file} was removed; bug files are never removed`];
    const then = git("show", `${added}:./${file}`).stdout;
    return then.replace(/\r\n/g, "\n") === read(join(repo, file)) ? [] : [`${file} was changed; bug files are never changed`];
  });
}

/** What is wrong with the store, one line each. */
export function checkLessons(repo: string): string[] {
  const ids = bugsOf(repo).map(({ id }) => id);
  const all = lessons(repo);
  const problems = all.flatMap(({ name, rule, bugs, status, reason, broken }) => {
    const at = `${LESSONS_DIR}/rules/${name}.md`;
    if (broken) return [`${at} ${broken}`];
    return [
      ...(rule ? [] : [`${at} has no rule`]),
      ...(STATUSES.includes(status) ? [] : [`${at}: status must be on, off or locked`]),
      ...(status === "off" && !reason ? [`${at} is off and gives no reason`] : []),
      ...(bugs.length > 0 ? [] : [`${at} links no bug`]),
      ...bugs.filter((id) => !ids.includes(id)).map((id) => `${at} links ${id}, which does not exist`),
    ];
  });
  const verdicts = names(folder(repo, "verdicts")).flatMap((file) => {
    const id = file.slice(0, -".md".length);
    const at = `${LESSONS_DIR}/verdicts/${file}`;
    return [
      ...(ids.includes(id) ? [] : [`${at} judges ${id}, which does not exist`]),
      ...(VERDICTS.includes(verdictOn(repo, id)!.verdict) ? [] : [`${at}: verdict must be one of ${VERDICTS.join(", ")}`]),
      ...(["", "yes", "no"].includes(verdictOn(repo, id)!.plan ?? "") ? [] : [`${at}: plan must be yes or no`]),
    ];
  });
  return [...problems, ...verdicts, ...rewritten(repo)];
}
