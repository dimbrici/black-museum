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
import { statSync } from "node:fs";
import { Type } from "typebox";

import {
  ALL_OUTCOMES,
  NUDGE,
  checkReport,
  settleStep,
  noReportResult,
  writeResult,
} from "./lib/orch-report.mjs";

const RESULT_SUFFIX = ".result.json";

function git(cwd: string, args: string[]): string | null {
  try {
    return execFileSync("git", ["-C", cwd, ...args], { encoding: "utf8", timeout: 15000, stdio: ["ignore", "pipe", "ignore"] }).trim();
  } catch {
    return null;
  }
}

function reportExists(resultPath: string): boolean {
  const report = resultPath.endsWith(RESULT_SUFFIX) ? resultPath.slice(0, -RESULT_SUFFIX.length) : "";
  try {
    return !!report && statSync(report).size > 0;
  } catch {
    return false;
  }
}

/** The text of the newest assistant message in the run, for a no_report summary. */
function lastAssistantText(event: any): string {
  const messages: any[] = event?.context?.messages ?? event?.messages ?? [];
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
    pi.registerTool({
      name: "orch_report",
      label: "Report to the Orchestrator",
      description:
        "Finish your assignment: hand your outcome to the Orchestrator. Write your report file first. " +
        "This is the only way the Orchestrator learns that you finished; it does not read your final message for that.",
      promptSnippet: "Finish the assignment by reporting the outcome to the Orchestrator",
      promptGuidelines: [
        "When your assigned work is finished, or you cannot finish it, call orch_report as your last action.",
        "Write the report file before you call orch_report.",
      ],
      parameters: Type.Object({
        outcome: Type.Union(ALL_OUTCOMES.map((o: string) => Type.Literal(o)), {
          description:
            "implementation: ready | blocked | brief_rejected; review: pass | fail | insufficient; " +
            "readback: match | mismatch | insufficient; other work: done | blocked",
        }),
        head_sha: Type.Optional(Type.String({ description: "Implementation only: the commit to review (HEAD, at least 7 characters)" })),
        reason: Type.Optional(Type.String({ description: "Why, for blocked, brief_rejected or insufficient" })),
        summary: Type.String({ description: "Two or three sentences for the Orchestrator" }),
      }),
      async execute(_id: string, params: any, _signal: any, _onUpdate: any, ctx: any) {
        const cwd = ctx?.cwd ?? process.cwd();
        const needsGit = kind === "implementation" && params.outcome === "ready";
        const facts = {
          reportExists: reportExists(resultPath),
          head: needsGit ? git(cwd, ["rev-parse", "HEAD"]) : null,
          clean: needsGit ? git(cwd, ["status", "--porcelain"]) === "" : false,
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

  // A new run (the Orchestrator prompted again) must report again.
  pi.on("agent_start", async () => {
    reported = false;
    nudged = false;
  });

  pi.on("agent_before_settle", async (event: any) => {
    if (!resultPath) return undefined;
    const step = settleStep({ reported, nudged });
    if (step === "nudge") {
      nudged = true;
      return {
        entries: [...(event?.entries ?? []), { type: "custom_message", customType: "orch-report-reminder", content: NUDGE, display: true }],
        continue: true,
      };
    }
    if (step === "no_report") {
      writeResult(resultPath, noReportResult(kind, lastAssistantText(event)));
      reported = true;
    }
    return undefined;
  });
}
