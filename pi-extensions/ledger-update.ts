/**
 * The ledger write tool. The Orchestrator is the sole writer of `.planning/ledger/`, and
 * this tool is the only way it writes there. The rules live in ./lib/ledger-update.ts;
 * this entry only registers the tool and turns a result, or a refusal, into the model's
 * tool output. A refusal is thrown, which pi reports to the model as an error.
 */

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { StringEnum } from "@earendil-works/pi-ai";
import { Type } from "typebox";
import { ledgerUpdate } from "./lib/ledger-update.ts";

export default function (pi: ExtensionAPI) {
  pi.registerTool({
    name: "ledger_update",
    label: "Ledger update",
    description:
      "Write to the task/decision ledger in .planning/ledger/. Two operations only: " +
      "'create' makes a new file from body and is refused if the file exists; " +
      "'append' adds a '## heading' section and body to the end of an existing file and is refused if it does not exist. " +
      "Existing content is never modified. File is a plain .md name, not a path; 'create' also accepts a plain <ID>.package.yaml name for a package record, which is written once and never appended to (a correction is a new package id) and is checked against the package rules before anything is written. " +
      "To correct an earlier section, append a new one with supersedes set to the earlier heading (without the ##); the earlier section stays. " +
      "A fix loop is capped at three live 'Fix cycle' sections; then append 'Loop stopped' with a 'reason:' line and escalate. " +
      "Bodies and headings that contain context-guard markers are refused.",
    promptSnippet: "ledger_update: the only way to write .planning/ledger/ (create a file, or append a section)",
    parameters: Type.Object(
      {
        operation: StringEnum(["create", "append"]),
        file: Type.String({ description: "Plain .md or .package.yaml file name inside .planning/ledger/, e.g. T280-decision.md or T280.package.yaml (package files: create only)" }),
        heading: Type.Optional(Type.String({ description: "Section heading text, required for append (without the ##)" })),
        supersedes: Type.Optional(
          Type.String({ description: "Append only: heading of the earlier section this one corrects (without the ##)" }),
        ),
        body: Type.String({ description: "Markdown body to write" }),
      },
      { additionalProperties: false },
    ),
    async execute(_id, params, _signal, _onUpdate, ctx) {
      // Fields are named one by one, and cwd comes from the session only. A stray cwd key
      // in the model's arguments must never reach the write.
      const result = ledgerUpdate({
        cwd: ctx.cwd,
        operation: params.operation,
        file: params.file,
        heading: params.heading,
        supersedes: params.supersedes,
        body: params.body,
      });
      return {
        content: [{ type: "text", text: `ledger_update: ${result.operation} ${result.file} ok, now ${result.size} bytes${result.route ? `\nroute: ${result.route}` : ""}` }],
        details: result,
      };
    },
  });
}
