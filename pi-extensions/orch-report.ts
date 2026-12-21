/**
 * The worker's result: an orchestrated worker finishes by calling `orch_report`.
 *
 * orch_dispatch starts each worker with `--orch-result <report>.result.json` and
 * `--orch-kind <implementation|review|readback|other>`. Only then does this extension
 * register the tool; every other pi session sees nothing. The tool's arguments are a JSON
 * schema pi validates, the rules in ./lib/orch-report.mjs check them against the report
 * file and git, and the accepted result is written to the result file. The run then ends
 * (`terminate: true`). The relay and the handoff and review checks read that file, so no
 * model ever has to type a marker line.
 *
 * If a run is about to stop without a result, the `agent_before_settle` hook adds one
 * reminder and asks for one more turn. If it still stops without one, the hook writes an
 * outcome of `no_report`, so the Orchestrator always hears back.
 */

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

import { execFileSync } from "node:child_process";
import { readFileSync, rmSync, statSync } from "node:fs";
import { Type } from "typebox";

import {
  ALL_OUTCOMES,
  STATUS_PATHSPEC,
  NUDGE,
  OPEN_OUTCOMES,
  OUTCOMES,
  checkReport,
  noReportResult,
  readResult,
  reportPathFor,
  settleStep,
  writeResult,
} from "./lib/orch-report.mjs";

function git(cwd: string, args: string[]): string | null {
  try {
    return execFileSync("git", ["-C", cwd, ...args], { encoding: "utf8", timeout: 15000, stdio: ["ignore", "pipe", "ignore"] }).trim();
  } catch {
    return null;
  }
}

function reportExists(resultPath: string): boolean {
  const report = reportPathFor(resultPath);
  if (!report) return false;
  try {
    return statSync(report).isFile() && readFileSync(report, "utf8").trim().length > 0;
  } catch {
    return false;
  }
}

/** The text of the newest assistant message in the run, for a no_report summary. */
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
  pi.registerFlag("orch-kind", {
    description: "What the orchestrated worker was dispatched to do: implementation, review, readback or other",
    type: "string",
    default: "",
  });

  const flag = (name: string) => {
    const value = pi.getFlag(name);
    return typeof value === "string" ? value.trim() : "";
  };

  let resultPath = "";
  let kind = "";
  let reported = false;
  let nudged = false;

  pi.on("session_start", async () => {
    resultPath = flag("orch-result");
    kind = flag("orch-kind") || "other";
    if (!resultPath) return;
    const allowedOutcomes: readonly string[] = OUTCOMES[kind as keyof typeof OUTCOMES] ?? ALL_OUTCOMES;
    pi.registerTool({
      name: "orch_report",
      label: "Report to the Orchestrator",
      description:
        "Finish your assignment: hand your outcome to the Orchestrator. Write your report file first. " +
        "This is the only way the Orchestrator learns that you finished; it does not read your final message for that.",
      promptSnippet: "Finish the assignment by reporting the outcome to the Orchestrator",
      promptGuidelines: [
        "When your assigned work is finished, or you cannot finish it, call orch_report as your last action.",
        "Write the report file before you call orch_report (outcome question needs no report file yet).",
      ],
      parameters: Type.Object({
        outcome: Type.Union(allowedOutcomes.map((o: string) => Type.Literal(o)), {
          description: `One of: ${allowedOutcomes.join(" | ")}`,
        }),
        head_sha: Type.Optional(Type.String({ description: "Implementation only: the commit to review (HEAD, at least 7 characters)" })),
        reason: Type.Optional(Type.String({ description: "Why (for blocked, brief_rejected or insufficient), or the question itself (for question)" })),
        summary: Type.String({ description: "Two or three sentences for the Orchestrator" }),
      }),
      async execute(_id: string, params: any, _signal: any, _onUpdate: any, ctx: any) {
        const cwd = ctx?.cwd ?? process.cwd();
        const needsGit = kind === "implementation" && params.outcome === "ready";
        const facts = {
          reportExists: reportExists(resultPath),
          head: needsGit ? git(cwd, ["rev-parse", "HEAD"]) : null,
          clean: needsGit ? git(cwd, ["status", "--porcelain", ...STATUS_PATHSPEC]) === "" : false,
        };
        const checked = checkReport(kind, params, facts);
        if (!checked.ok) throw new Error(`orch_report refused: ${checked.problem}`);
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

  // A new top-level prompt (the Orchestrator prompted again) must report again. Use
  // `before_agent_start` (fired once per prompt) rather than `agent_start` (which Pi also
  // fires on `agent.continue()` after a nudge, which would wipe `nudged` and loop forever).
  // Clear any prior open result (question or no_report) so it cannot shadow this run's turn end.
  pi.on("before_agent_start", async () => {
    reported = false;
    nudged = false;
    if (resultPath) {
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

  pi.on("agent_before_settle", async (event: any) => {
    if (!resultPath) return undefined;
    // Never nudge into a provider error or abort; let the relay report STOP=error/aborted.
    if (event?.outcome === "error" || event?.outcome === "aborted") return undefined;
    const step = settleStep({ reported, nudged });
    if (step === "nudge") {
      nudged = true;
      return {
        entries: [...(event?.entries ?? []), { type: "custom_message", customType: "orch-report-reminder", content: NUDGE, display: true }],
        continue: true,
      };
    }
    if (step === "no_report") {
      try {
        writeResult(resultPath, noReportResult(kind, lastAssistantText(event)));
      } catch {
        // Never crash settle if the path is unwritable; the relay's turn_ended/idle watchdog still fires.
      }
      reported = true;
    }
    return undefined;
  });
}
