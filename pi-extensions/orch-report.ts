/**
 * How an orchestrated worker hands its work back.
 *
 * orch_run and orch_dispatch start each worker with `--orch-result <report>.result.json` and
 * `--orch-kind <implementation|review|goldfish|other>`. Only then does this extension do
 * anything; every other pi session sees nothing.
 *
 * When the worker stops, the `agent_before_settle` hook decides what that means
 * (judgeStop in ./lib/orch-report.mjs). An implementation is ready when its report is written
 * and its work committed; a plan or decision is done when its report is written. If something is missing the worker is told once what, and goes on;
 * if it stops again the hook records `no_report` with what is missing, so the Orchestrator
 * always hears back. A provider error or an abort is not a stop: the relay reports it. Neither is
 * a turn that ends while the worker's own run_command still runs: the knock wakes it, and the
 * work is judged at its next stop.
 *
 * A review's fail comes with a failing case for each finding. The tool runs them in a clean copy
 * of the branch (review_cases.py) and refuses a verdict they do not bear out, while the reviewer
 * is still there to add or correct one. orch_run runs them again before it records the verdict.
 *
 * The goldfish, which reads a high-risk plan before the code, has a time limit: it is told when
 * its time is up, and stopped a minute later, so a slow one never holds a package up.
 *
 * The `orch_report` tool is for what code cannot know: a verdict, a question, a block. It
 * writes the same result file and ends the run (`terminate: true`).
 */

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

import { execFileSync } from "node:child_process";
import { readFileSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";
import { Type } from "typebox";

import {
  OPEN_OUTCOMES,
  TOOL_OUTCOMES,
  checkReport,
  isVerdict,
  judgeStop,
  readResult,
  reportPathFor,
  writeResult,
} from "./lib/orch-report.mjs";
import { KNOCK_PREFIX, awaitsCommand, commandRuns } from "./lib/run-store.mjs";

const REVIEW_CASES_RELATIVE = ".planning/orch/roles/review_cases.py";
const REVIEW_CASES_MS = 60 * 60_000;

const CASES = Type.Array(
  Type.Object({
    claim: Type.String({ description: "The contract id this case is about, such as C1; request, when it is about the human's words and no row says it; or the id of a rule it shows to be broken, such as R3" }),
    quote: Type.String({ description: "The sentence it tests, copied exactly from the human's words, the contract, a cited spec section or the rule" }),
    run: Type.String({
      description:
        "Command that exits 0 when the sentence holds. It runs at the root of a clean copy of the branch, with your <report>.cases folder there as review_cases/",
    }),
    at: Type.Optional(Type.String({ description: "For a rule: the path:line that breaks it" })),
    plan: Type.Optional(
      Type.Union([Type.Literal("missing"), Type.Literal("wrong"), Type.Literal("right")], {
        description: "What the plan did about it: missing (it does not mention this case), wrong (code that follows it has the bug) or right (it had it right and the coder missed it). It never changes the verdict",
      }),
    ),
  }),
  { description: "For a fail: one case for each finding, which fails. A pass needs none" },
);

const FINDINGS = Type.Array(
  Type.Object({
    plan: Type.Union([Type.Literal("missing"), Type.Literal("wrong")], { description: "missing: the plan gives no answer; wrong: it gives one that goes against the request" }),
    case: Type.String({ description: "The concrete steps or input, with the file or function" }),
    leads_to: Type.String({ description: "The result when the developer follows the plan" }),
    quote: Type.String({ description: "The sentence it goes against, copied from the human's words or a cited spec section" }),
  }),
  { description: "The most harmful first; leave it out when you found nothing" },
);

/** The goldfish is asked to finish at the first and stopped at the second. */
const GOLDFISH_ASK_MS = 3 * 60_000;
const GOLDFISH_STOP_MS = 4 * 60_000;

function git(cwd: string, args: string[]): string | null {
  try {
    return execFileSync("git", ["-C", cwd, ...args], { encoding: "utf8", timeout: 15000, stdio: ["ignore", "pipe", "ignore"] }).trim();
  } catch {
    return null;
  }
}

/** When the report was last written, in ms; null when it is missing or empty. */
function reportWrittenAt(resultPath: string): number | null {
  const report = reportPathFor(resultPath);
  if (!report) return null;
  try {
    const stat = statSync(report);
    return stat.isFile() && readFileSync(report, "utf8").trim().length > 0 ? stat.mtimeMs : null;
  } catch {
    return null;
  }
}

/** Uncommitted and untracked paths, without the Orchestrator's .planning; null when git cannot tell. */
function dirtyPaths(cwd: string): string[] | null {
  const status = git(cwd, ["status", "--porcelain", "--untracked-files=all", "--", ".", ":(exclude).planning"]);
  // Porcelain lines are "XY path"; git() trims the first line, so match instead of slicing.
  return status === null ? null : status.split("\n").filter(Boolean).map((line) => line.trim().replace(/^\S+\s+/, ""));
}

/** The text of the newest assistant message in the run, for the result's summary. */
function lastAssistantText(event: any): string {
  const messages: any[] =
    event?.context?.contextMessages ??
    event?.context?.llmMessages ??
    event?.context?.messages ??
    event?.messages ??
    [];
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m?.role !== "assistant") continue;
    const parts = Array.isArray(m.content) ? m.content : [];
    return parts.filter((p: any) => p?.type === "text").map((p: any) => p.text).join("").slice(0, 2000);
  }
  return "";
}

export default function (pi: ExtensionAPI) {
  pi.registerFlag("orch-result", {
    description: "Where an orchestrated worker's result goes; turns on the orch_report tool",
    type: "string",
    default: "",
  });
  pi.registerFlag("orch-package", {
    description: "The package an orchestrated reviewer judges",
    type: "string",
    default: "",
  });
  pi.registerFlag("orch-kind", {
    description: "What the orchestrated worker was dispatched to do: implementation, review, goldfish or other",
    type: "string",
    default: "",
  });

  const flag = (name: string) => {
    const value = pi.getFlag(name);
    return typeof value === "string" ? value.trim() : "";
  };

  /** Throws what the reviewer has to change before its verdict counts. */
  async function casesAgree(cwd: string, result: object): Promise<void> {
    const args = [join(cwd, REVIEW_CASES_RELATIVE), cwd, flag("orch-package"), reportPathFor(resultPath), JSON.stringify(result)];
    const res = await pi.exec("python3", args, { timeout: REVIEW_CASES_MS });
    if (res.code !== 0) throw new Error(`orch_report refused: your cases do not bear out this verdict.\n${(res.stdout + res.stderr).trim()}`);
  }

  let resultPath = "";
  let kind = "";
  let reported = false;
  let reminded = false;
  /** Where the work stood at the last prompt, so old work is not taken for new. */
  let prompted: { at: number; head: string | null } = { at: 0, head: null };

  pi.on("session_start", async () => {
    resultPath = flag("orch-result");
    kind = flag("orch-kind") || "other";
    if (!resultPath) return;
    if (!(kind in TOOL_OUTCOMES)) kind = "other";
    if (kind === "review") {
      const existing = process.env.PYTEST_ADDOPTS?.trim();
      process.env.PYTEST_ADDOPTS = existing ? `${existing} --ignore=review_cases` : "--ignore=review_cases";
    }
    const allowedOutcomes: readonly string[] = TOOL_OUTCOMES[kind as keyof typeof TOOL_OUTCOMES];
    const stopIsEnough = kind === "implementation" || kind === "other";
    pi.registerTool({
      name: "orch_report",
      label: "Report to the Orchestrator",
      description:
        stopIsEnough
          ? "Tell the Orchestrator that you cannot finish, or ask it a question. Finished work needs no call: write your report, commit any code, and stop."
          : kind === "goldfish"
            ? "Finish your assignment: hand what you found in the plan to the Orchestrator. You write no file."
            : "Finish your assignment: hand your outcome to the Orchestrator. Write your report file first. It does not read the outcome from your final message.",
      promptSnippet: stopIsEnough ? "Report a block or a question to the Orchestrator" : "Finish the assignment by reporting the outcome to the Orchestrator",
      promptGuidelines: [
        stopIsEnough
          ? "Call orch_report only when you cannot finish or have a question. When the work is finished and reported, and any code committed, just stop."
          : "When your assigned work is finished, or you cannot finish it, call orch_report as your last action.",
        ...(kind === "goldfish" ? [] : ["Write the report file before you call orch_report (outcome question needs no report file yet)."]),
      ],
      parameters: Type.Object({
        outcome: Type.Union(allowedOutcomes.map((o: string) => Type.Literal(o)), {
          description: `One of: ${allowedOutcomes.join(" | ")}`,
        }),
        reason: Type.Optional(Type.String({ description: "Why (for blocked, brief_rejected or insufficient), or the question itself (for question)" })),
        summary: Type.String({ description: "Two or three sentences for the Orchestrator" }),
        ...(kind === "review" ? { cases: Type.Optional(CASES) } : {}),
        ...(kind === "goldfish" ? { findings: Type.Optional(FINDINGS) } : {}),
      }),
      async execute(_id: string, params: any, _signal: any, _onUpdate: any, ctx: any) {
        const checked = checkReport(kind, params, { reportExists: reportWrittenAt(resultPath) !== null });
        if (!checked.ok) throw new Error(`orch_report refused: ${checked.problem}`);
        if (isVerdict(kind, params.outcome) && commandRuns(ctx?.sessionManager?.getSessionFile?.())) {
          throw new Error("orch_report refused: your own command still runs. End your turn and report when it wakes you, or stop it with run_command stop.");
        }
        if (isVerdict(kind, params.outcome)) await casesAgree(ctx.cwd, checked.result);
        writeResult(resultPath, checked.result);
        reported = true;
        return {
          content: [{ type: "text", text: `Reported ${checked.result.outcome}. Your work is handed over; stop here.` }],
          details: checked.result,
          terminate: true,
        };
      },
    } as any);
  });

  let clocks: ReturnType<typeof setTimeout>[] | null = null;

  /** Starts with the brief, once: a goldfish has one round. */
  function startClock(ctx: any): void {
    if (clocks) return;
    const ask = setTimeout(() => {
      if (!reported) pi.sendUserMessage("The time is up. Call orch_report now with what you have found so far.", { deliverAs: "steer" });
    }, GOLDFISH_ASK_MS);
    const stop = setTimeout(() => {
      if (reported) return;
      reported = true;
      writeResult(resultPath, { kind, outcome: "timeout", head_sha: null, reason: "the time was up", summary: "", by: "clock" });
      ctx.abort();
    }, GOLDFISH_STOP_MS);
    clocks = [ask, stop];
  }
  pi.on("session_shutdown", async () => clocks?.forEach(clearTimeout));

  // A new top-level prompt (the Orchestrator prompted again) must report again. Use
  // `before_agent_start` (fired once per prompt) rather than `agent_start` (which Pi also
  // fires on `agent.continue()` after a reminder, which would wipe `reminded` and loop forever).
  // Clear any prior open result (question or no_report) so it cannot shadow this run's turn end.
  // A knock from the worker's own command is not a new prompt: the same work goes on.
  pi.on("before_agent_start", async (event: any, ctx: any) => {
    if (event?.prompt?.startsWith(KNOCK_PREFIX)) return;
    reported = false;
    reminded = false;
    if (kind === "goldfish") startClock(ctx);
    if (resultPath) {
      prompted = { at: Date.now(), head: git(ctx?.cwd ?? process.cwd(), ["rev-parse", "HEAD"]) };
      const prior = readResult(resultPath);
      if (prior && OPEN_OUTCOMES.includes(prior.outcome)) {
        try {
          rmSync(resultPath, { force: true });
        } catch {
          // Best effort: the next orch_report or settle_hook write will still replace it.
        }
      }
    }
  });

  pi.on("agent_before_settle", async (event: any, ctx: any) => {
    if (!resultPath || reported) return undefined;
    // Never judge or remind after a provider error or abort; let the relay report STOP=error/aborted.
    if (event?.outcome === "error" || event?.outcome === "aborted") return undefined;
    // Without a watcher nothing wakes the worker, but the relay then reports this turn.
    const session = ctx?.sessionManager?.getSessionFile?.();
    if (commandRuns(session) || awaitsCommand(session)) return undefined;
    const cwd = ctx?.cwd ?? process.cwd();
    const writtenAt = reportWrittenAt(resultPath);
    const head = git(cwd, ["rev-parse", "HEAD"]);
    const facts = {
      report: reportPathFor(resultPath),
      reportExists: writtenAt !== null,
      head,
      dirty: dirtyPaths(cwd),
      changed: (kind === "implementation" && head !== prompted.head) || (writtenAt ?? 0) > prompted.at,
      finalText: lastAssistantText(event),
    };
    const verdict = judgeStop(kind, facts, reminded);
    if ("remind" in verdict) {
      reminded = true;
      return {
        entries: [...(event?.entries ?? []), { type: "custom_message", customType: "orch-report-reminder", content: verdict.remind, display: true }],
        continue: true,
      };
    }
    try {
      writeResult(resultPath, verdict.result);
    } catch {
      // Never crash settle if the path is unwritable; the relay's turn_ended/idle watchdog still fires.
    }
    reported = true;
    return undefined;
  });
}
