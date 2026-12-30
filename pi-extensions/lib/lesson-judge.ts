/**
 * The step from a proven bug to the lesson store.
 *
 * A failed review leaves each failing case in `.planning/ledger/<ID>.checks.json`, and the
 * package merges only once a later review ran those cases again and they passed. So after a
 * merge they are bugs that were proven and fixed. Each is saved with no lesson, and the judge
 * model (`judge` in models.yaml) says whether it is a real problem.
 *
 * Nothing here may stop or undo a merge: every failure ends as a note. The record is read
 * again each time, so whatever could not be saved or judged is done on the next run.
 */

import { execFile } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative } from "node:path";
import { keep, recordVerdict, VERDICTS, verdictOn } from "./lessons.ts";
import { readRequest } from "./request.ts";

export interface Route {
  provider: string;
  model: string;
  thinking?: string;
}

/** Ask the model one question and return what it says. */
export type Ask = (route: Route, prompt: string) => Promise<string>;

interface Case {
  folder: string;
  claim: string;
  quote: string;
  run: string;
  at?: string;
  failed_at?: string;
  printed?: string;
  /** The reviewer's word on the plan, when it gives one: missing, wrong or right. */
  plan?: string;
}

interface Finding {
  bug: string;
  quote: string;
  claim: string;
  at?: string;
  failedAt: string;
  test: Test;
  printed: string;
}

const ASK_MS = 3 * 60_000;
const ASK_BYTES = 8 * 1024 * 1024;
/**
 * Code given to the judge, in characters. The judge was tested with the whole of a small program,
 * so it gets every source file that fits; a program above this is filled with the changed files
 * first, then the ones connected to them.
 */
const CODE_LIMIT = 200_000;
const IN_PLAN: Record<string, string> = { missing: "no", right: "yes", wrong: "wrong" };
const ROLES = ".planning/orch/roles";

/** The text that was tested on known findings before it was put here. */
const BRIEF = `You check the findings of a code review. You get what the person asked for, the code that was
reviewed, and the findings. Each finding is a sentence that the reviewer says the code breaks, a test
that fails on this code, and the test's output.

A failing test is not proof. It may demand something that nobody asked for, use the code in a way
that the request does not allow or imply, or need input that no real user or caller would produce.
Read the code and decide for yourself.

For each finding give exactly one verdict:
- real: a user or caller doing something the request allows or implies gets a result that the request says is wrong.
- far-fetched: the code does behave as the test shows, but only with input or use that would not happen in practice.
- wrong: the request does not require what the test demands, or the test itself is mistaken.

Judge each finding on its own. All of them may be real, and none of them may be.

Answer with JSON only, no other text:
{"verdicts": [{"finding": 1, "verdict": "real" | "far-fetched" | "wrong", "why": "one line"}]}`;

const run = (file: string, args: string[], options: { cwd?: string; input?: string; env?: NodeJS.ProcessEnv; timeout?: number } = {}) =>
  new Promise<{ code: number; stdout: string; stderr: string }>((done) => {
    const { input, ...rest } = options;
    const child = execFile(file, args, { ...rest, encoding: "utf8", maxBuffer: ASK_BYTES }, (error, stdout, stderr) => {
      const code = !error ? 0 : typeof error.code === "number" ? error.code : 1;
      done({ code, stdout, stderr: stderr || (error?.message ?? "") });
    });
    // A child that left early closes its end; its exit code says what happened.
    child.stdin?.on("error", () => {});
    child.stdin?.end(input ?? "");
  });

/** One headless Pi turn with no tools, in an empty folder, so the model has the prompt and nothing else. */
const askPi: Ask = async ({ provider, model, thinking }, prompt) => {
  // Without these, the call would count as part of this session or of its pane.
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !/^(PI_SESSION|PI_PROVIDER|PI_MODEL|PI_REASONING|HERDR_)/.test(key)));
  const cwd = mkdtempSync(join(tmpdir(), "bm-judge-"));
  try {
    const args = ["--print", "--model", `${provider}/${model}`, "--no-tools", "--no-session", "--no-skills", "--no-context-files"];
    if (thinking) args.push("--thinking", thinking);
    const res = await run("pi", args, { cwd, env, input: prompt, timeout: ASK_MS });
    if (res.code !== 0) throw new Error(`pi exited ${res.code}: ${res.stderr.trim().slice(0, 300)}`);
    return res.stdout;
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
};

/** The judge's route, or null when models.yaml assigns none. */
async function judgeRoute(repo: string): Promise<Route | null> {
  const lookup = async (what: string) => {
    const res = await run("python3", [join(repo, ROLES, "routing_lookup.py"), join(repo, ROLES, "models.yaml"), what]);
    if (res.code !== 0) throw new Error(res.stderr.trim());
    return res.stdout.trim();
  };
  if (!(await lookup("--roles")).split(/\s+/).includes("judge")) return null;
  const [provider, model, thinking] = (await lookup("judge")).split(" ");
  return { provider, model, thinking };
}

/** A case as it was run: its command and the reviewer's files behind it. */
interface Test {
  command: string;
  files: { name: string; text: string }[];
}

const written = ({ command, files }: Test) => [`run: ${command}`, ...files.map(({ name, text }) => `# review_cases/${name}\n${text.trimEnd()}`)].join("\n\n");

/** Comments and docstrings hold the reviewer's argument; the judge was tested without them. */
const STRIP = `
import ast, sys
tree = ast.parse(sys.stdin.read())
for node in ast.walk(tree):
    body = getattr(node, "body", None)
    if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        node.body = body[1:] or [ast.Pass()]
print(ast.unparse(tree))
`;

async function forJudge({ command, files }: Test): Promise<string> {
  const bare = [];
  for (const file of files) {
    const stripped = file.name.endsWith(".py") ? await run("python3", ["-c", STRIP], { input: file.text }) : null;
    // A file Python cannot read is shown as it is.
    bare.push(stripped?.code === 0 ? { ...file, text: stripped.stdout } : file);
  }
  return written({ command, files: bare });
}

/**
 * What was run: the command, and the test files it names with the helpers beside them. A command
 * that names no file of the reviewer is a test by itself.
 */
function testOf({ folder, run: command }: Case): Test | null {
  const all = existsSync(folder)
    ? (readdirSync(folder, { recursive: true, withFileTypes: true }) as import("node:fs").Dirent[])
        .filter((entry) => entry.isFile() && !entry.parentPath.includes("__pycache__"))
        .map((entry) => relative(folder, join(entry.parentPath, entry.name)))
        .sort()
    : [];
  const named = all.filter((file) => command.includes(`review_cases/${file}`));
  const helpers = all.filter((file) => !/(^|\/)test_[^/]*$|[._]test\.[^/]*$/.test(file));
  let wanted = all.filter((file) => named.includes(file) || helpers.includes(file));
  if (named.length === 0) wanted = command.includes("review_cases") ? all : [];
  // Files that are gone would leave a bug nobody can run again.
  if (command.includes("review_cases") && wanted.length === 0) return null;
  return { command, files: wanted.map((name) => ({ name, text: readFileSync(join(folder, name), "utf8") })) };
}

interface Package {
  id: string;
  /** Why its record could not be read. */
  problem?: string;
  base: string | null;
  findings: Finding[];
  saved: number;
}

const lastLine = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean).at(-1) ?? "";
const oneLine = (text: string) => text.replace(/\s+/g, " ").trim();

/** Save the proven bugs of every merged package, and return those still without a verdict. */
function harvest(repo: string, date: string): Package[] {
  const ledger = join(repo, ".planning", "ledger");
  if (!existsSync(ledger)) return [];
  const seen = new Map<string, string>();
  const found: Package[] = [];
  for (const file of readdirSync(ledger).filter((name) => name.endsWith(".checks.json")).sort()) {
    const id = file.slice(0, -".checks.json".length);
    const state = join(ledger, `${id}.md`);
    const text = existsSync(state) ? readFileSync(state, "utf8") : "";
    if (!/^## INTEGRATED\b/m.test(text)) continue;
    let failed: Case[];
    try {
      failed = JSON.parse(readFileSync(join(ledger, file), "utf8")).review?.failed ?? [];
    } catch (error) {
      found.push({ id, base: null, findings: [], saved: 0, problem: (error as Error).message });
      continue;
    }
    const merge = /^## INTEGRATED\b[^]*?^commit: ([0-9a-f]{7})/m.exec(text)?.[1];
    const pkg: Package = { id, base: /^base: \S+ at ([0-9a-f]+)/m.exec(text)?.[1] ?? null, findings: [], saved: 0 };
    for (const failure of failed) {
      // A failure recorded before this step existed has neither, and is left alone.
      if (!failure.failed_at || failure.printed === undefined) continue;
      const test = testOf(failure);
      if (!test) continue;
      const { bug, saved } = keep(
        repo,
        {
          test: written(test),
          should_have: oneLine(failure.quote),
          did: oneLine(`its test failed: ${lastLine(failure.printed) || "no output"}`),
          fix: `merged${merge ? ` in ${merge}` : ""} (${id})`,
          in_plan: IN_PLAN[failure.plan ?? ""] ?? "unknown",
        },
        date,
      );
      if (saved) pkg.saved += 1;
      // One test may stand behind several sentences: each is judged, within the package that brought it first.
      const first = seen.get(bug) ?? id;
      if (first !== id || verdictOn(repo, bug) || pkg.findings.some((other) => other.bug === bug && other.quote === failure.quote)) continue;
      seen.set(bug, id);
      pkg.findings.push({ bug, quote: failure.quote, claim: failure.claim, at: failure.at, failedAt: failure.failed_at, test, printed: failure.printed });
    }
    found.push(pkg);
  }
  return found;
}

/** Not part of the program: tests, as in the test of the judge, and files nobody reads. */
const LEFT_OUT = /(^|\/)(tests?|__tests__|fixtures|node_modules|vendor|dist)\/|(^|\/)test_[^/]*$|[._](test|spec)\.[^/]*$|(^|\/)(package-lock\.json|[^/]*\.lock|[^/]*-lock\.yaml)$/;
const stem = (file: string) => file.replace(/^.*\//, "").replace(/\..*$/, "");

/** The text of many files at a commit, from one Git process. A file that is not there is left out. */
function contents(repo: string, commit: string, files: string[]): Promise<Map<string, string>> {
  return new Promise((done, fail) => {
    const child = execFile("git", ["-C", repo, "cat-file", "--batch"], { encoding: "buffer", maxBuffer: 4 * ASK_BYTES }, (error, out) => {
      if (error) return fail(new Error(`cannot read the reviewed code: ${error.message}`));
      const found = new Map<string, string>();
      let at = 0;
      for (const file of files) {
        const end = out.indexOf(10, at);
        const head = out.subarray(at, end).toString("utf8");
        at = end + 1;
        const size = / blob (\d+)$/.exec(head)?.[1];
        if (size === undefined) continue;
        found.set(file, out.subarray(at, at + Number(size)).toString("utf8"));
        at += Number(size) + 1;
      }
      done(found);
    });
    child.stdin?.end(files.map((file) => `${commit}:${file}\n`).join(""));
  });
}

/** The program as it was when the review failed: what the package changed comes first. */
async function codeAt(repo: string, base: string, commit: string, more: string[]): Promise<string> {
  const git = async (...args: string[]) => {
    // Paths are wanted as they are, also outside ASCII.
    const res = await run("git", ["-C", repo, "-c", "core.quotepath=off", ...args]);
    // git grep exits 1 when nothing matches.
    if (res.code !== 0 && !(args[0] === "grep" && res.code === 1)) throw new Error(`cannot read the reviewed code: ${res.stderr.trim()}`);
    return res.stdout.split("\n").filter(Boolean);
  };
  const mine = (file: string) => !file.startsWith(".planning/") && !LEFT_OUT.test(file);
  const sizes = new Map<string, number>();
  for (const line of await git("ls-tree", "-r", "-l", commit)) {
    const [head, file] = line.split("\t");
    sizes.set(file, Number(head.split(/ +/)[3]));
  }
  const changed = [...new Set([...more, ...(await git("diff", "--name-only", `${base}...${commit}`)).filter(mine)])];
  // Connected: it names a changed file, or a changed file names it.
  const words = changed.map(stem).filter((word) => word.length > 2);
  const naming = words.length ? await git("grep", "-l", "-w", "-F", ...words.flatMap((word) => ["-e", word]), commit) : [];
  const connected = new Set(naming.map((line) => line.slice(line.indexOf(":") + 1)));
  const fits = changed.filter((file) => (sizes.get(file) ?? 0) <= CODE_LIMIT);
  const ownText = [...(await contents(repo, commit, fits)).values()].join("\n");
  const rank = (file: string) => (connected.has(file) || (stem(file).length > 2 && ownText.includes(stem(file))) ? 0 : 1) * 2 + (file.endsWith(".md") ? 1 : 0);
  const rest = [...sizes.keys()].filter((file) => mine(file) && !changed.includes(file)).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));

  // Picked by size before any file is read, so a large repository costs no more than a small one.
  const picked: string[] = [];
  let size = 0;
  let left = 0;
  for (const file of [...changed, ...rest]) {
    const bytes = sizes.get(file) ?? 0;
    if (size + bytes > CODE_LIMIT) left += 1;
    else {
      size += bytes;
      picked.push(file);
    }
  }
  const texts = await contents(repo, commit, picked);
  const parts = picked.flatMap((file) => {
    const text = texts.get(file);
    if (text === undefined) return sizes.has(file) ? [] : [`## ${file}\n\n(removed by the change)`];
    return text.includes("\0") ? [] : [`## ${file}\n\n\`\`\`\n${text}\`\`\``];
  });
  if (left > 0) parts.push(`(${left} more ${left === 1 ? "file is" : "files are"} not shown, to keep this short enough to read)`);
  return parts.join("\n\n");
}

async function promptFor(repo: string, { id, base, findings }: Package): Promise<string> {
  const request = readRequest(repo, id);
  if (!request?.length) throw new Error(`the request of ${id} is not on record`);
  if (!base) throw new Error(`the ledger of ${id} does not say which commit it started from`);
  const commits = [...new Set(findings.map(({ failedAt }) => failedAt))];
  const code = [];
  for (const commit of commits) {
    const lines = findings.filter(({ failedAt, at }) => failedAt === commit && at).map(({ at }) => at!.replace(/:\d+$/, ""));
    code.push(`# The code${commits.length > 1 ? ` at ${commit.slice(0, 7)}` : ""}`, await codeAt(repo, base, commit, lines));
  }
  // A rule of the repository binds like the request, so the judge has to see it.
  const spec = join(repo, "docs", "SPEC.md");
  const rules = findings.some(({ claim }) => /^R\d+$/.test(claim)) && existsSync(spec) ? [`# Rules of this repository, which every change must keep like the request\n\n${readFileSync(spec, "utf8")}`] : [];
  const tests = [];
  for (const { test } of findings) tests.push(await forJudge(test));
  const listed = findings.map(({ quote, claim, at, failedAt, printed }, n) =>
    [
      `## Finding ${n + 1}`,
      `Sentence the reviewer says is broken${/^R\d+$/.test(claim) ? ` (rule ${claim}${at ? `, at ${at}` : ""})` : ""}:`,
      `> ${quote.replaceAll("\n", "\n> ")}`,
      `${commits.length > 1 ? `Failed at ${failedAt.slice(0, 7)}. ` : ""}Test:\n\`\`\`\n${tests[n]}\n\`\`\``,
      `Output:\n\`\`\`\n${printed}\n\`\`\``,
    ].join("\n\n"),
  );
  return [BRIEF, `# What the person asked for\n\n${request.join("\n\n")}`, ...rules, ...code, "# The findings", ...listed, `Give one verdict for each of the ${findings.length} findings.\n`].join("\n\n");
}

/** One verdict per finding in order, or an error: half an answer records nothing. */
function parse(answer: string, count: number): { verdict: string; why: string }[] {
  let given: unknown;
  try {
    given = JSON.parse(answer.slice(answer.indexOf("{"), answer.lastIndexOf("}") + 1)).verdicts;
  } catch {
    throw new Error("the answer is not the JSON that was asked for");
  }
  return Array.from({ length: count }, (_, n) => {
    const one = Array.isArray(given) ? given.find((entry) => Number(entry?.finding) === n + 1) : undefined;
    if (!one || !VERDICTS.includes(one.verdict)) throw new Error(`the answer gives no verdict for finding ${n + 1}`);
    return { verdict: one.verdict, why: String(one.why ?? "") };
  });
}

const count = (n: number, what: string) => `${n} ${what}${n === 1 ? "" : "s"}`;

/**
 * Save the proven bugs of the merged packages and have the unjudged ones judged. Returns what
 * to tell the caller: nothing when there was nothing to do.
 */
export async function collect(repo: string, { ask = askPi, date = new Date().toISOString().slice(0, 10) } = {}): Promise<string[]> {
  try {
    const packages = harvest(repo, date);
    const saved = packages.reduce((sum, pkg) => sum + pkg.saved, 0);
    const open = packages.filter((pkg) => pkg.findings.length > 0);
    const notes: string[] = packages.filter((pkg) => pkg.problem).map((pkg) => `lessons: the record of ${pkg.id} cannot be read: ${pkg.problem}`);
    if (open.length === 0) return notes;
    const route = await judgeRoute(repo);
    let real = 0;
    let rejected = 0;
    if (!route) {
      const waiting = new Set(open.flatMap((pkg) => pkg.findings.map(({ bug }) => bug))).size;
      notes.push(`lessons: ${count(waiting, "bug")} saved and not judged, because ${ROLES}/models.yaml assigns no judge. Add a \`judge\` role with provider, model and thinking.`);
      return notes;
    }
    for (const pkg of open) {
      let reached = false;
      try {
        const prompt = await promptFor(repo, pkg);
        const answer = await ask(route, prompt).catch((error) => {
          reached = true;
          throw error;
        });
        const verdicts = parse(answer, pkg.findings.length);
        for (const bug of new Set(pkg.findings.map((finding) => finding.bug))) {
          const own = verdicts.filter((_, n) => pkg.findings[n].bug === bug);
          // Real on any of its sentences is real.
          const verdict = own.find((one) => one.verdict === "real") ?? own[0];
          recordVerdict(repo, bug, { ...verdict, model: `${route.provider}/${route.model}` }, date);
          if (verdict.verdict === "real") real += 1;
          else rejected += 1;
        }
      } catch (error) {
        notes.push(`lessons: the bugs of ${pkg.id} are saved but not judged, and are tried again with the next package: ${(error as Error).message}`);
        // A model that cannot be reached would cost the same wait for every package still open.
        if (reached) break;
      }
    }
    if (real + rejected > 0) notes.unshift(`lessons: ${count(saved, "new bug")} saved; the judge called ${real} real and rejected ${rejected}.`);
    return notes;
  } catch (error) {
    return [`lessons: the proven bugs could not be saved: ${(error as Error).message}`];
  }
}
