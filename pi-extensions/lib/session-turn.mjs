// "Has the worker reported, and if not, has it ended its turn and what did it say?"
//
// A worker's session writes its result when it stops, or when it calls `orch_report`: `<report>.result.json`
// (lib/orch-report.mjs). That file, written after the relay was armed, is the only thing
// that settles a lane: nothing here parses the model's text for a marker. When there is no
// result yet, the worker's final message is read out of its own pi session file and saved,
// so the Orchestrator can see why it stopped.
//
// A turn has ended when the NEWEST message entry is an assistant message whose
// stopReason is not `toolUse` (stop, error, aborted) and which was written after the
// relay was armed. Anything else -- a pending tool call, a tool result, a prompt not yet
// answered -- is a turn in progress. Non-message entries (custom, compaction,
// model_change, ...) are metadata and never decide.
//
// Node built-ins only (and the siblings orch-report.mjs and run-store.mjs): the generated relay runs this
// file directly as a command.

import {
  closeSync,
  existsSync,
  fstatSync,
  openSync,
  readdirSync,
  readFileSync,
  readSync,
  renameSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { readResult } from "./orch-report.mjs";
import { awaitsCommand } from "./run-store.mjs";

/** How much of the session file's end is read. A final message larger than this is not seen. */
export const TAIL_BYTES = 1_048_576;
const EXCERPT_CHARS = 200;

function entryTime(entry) {
  const iso = Date.parse(entry?.timestamp);
  if (Number.isFinite(iso)) return iso;
  const ms = entry?.message?.timestamp;
  return typeof ms === "number" ? ms : NaN;
}

/**
 * The newest turn end in `text` (JSONL) written after `armedAtMs`, as
 * `{ id, text, stopReason }`, or null. Never throws: unreadable lines are skipped.
 */
export function lastTurnEnd(text, armedAtMs) {
  const lines = String(text ?? "").split("\n");
  for (let i = lines.length - 1; i >= 0; i -= 1) {
    let entry;
    try {
      entry = JSON.parse(lines[i]);
    } catch {
      continue;
    }
    if (!entry || entry.type !== "message") continue;
    const message = entry.message ?? {};
    if (message.role !== "assistant" || message.stopReason === "toolUse") return null;
    if (!(entryTime(entry) > armedAtMs)) return null;
    const parts = Array.isArray(message.content) ? message.content : [];
    return {
      id: String(entry.id ?? ""),
      text: parts
        .filter((part) => part?.type === "text" && typeof part.text === "string")
        .map((part) => part.text)
        .join(""),
      stopReason: String(message.stopReason ?? "stop"),
    };
  }
  return null;
}

/**
 * The worker's result at `resultPath` if it was written after the relay was armed, as
 * `{ result, mtimeMs }`, else null. The result comes from the worker's session
 * (lib/orch-report.mjs); this is the only thing that settles a lane. Never throws.
 */
export function freshResult(resultPath, armedAtMs) {
  try {
    const mtimeMs = statSync(resultPath).mtimeMs;
    if (!(mtimeMs > armedAtMs)) return null;
    const result = readResult(resultPath);
    return result ? { result, mtimeMs } : null;
  } catch {
    return null;
  }
}

/**
 * What a fresh result means for the lane: `settled` (the work is handed over), `question`
 * (the worker waits for an answer; the lane stays open), or `turn_ended` (the settle hook
 * wrote no_report, so read the final message).
 */
export function resultStatus(result) {
  if (!result || result.outcome === "no_report") return "turn_ended";
  return result.outcome === "question" ? "question" : "settled";
}

/**
 * The last `bytes` of a file, starting at a line boundary: a line cut by the read is
 * dropped, a line that starts exactly at the boundary is kept.
 */
export function readSessionTail(path, bytes = TAIL_BYTES) {
  const fd = openSync(path, "r");
  try {
    const size = fstatSync(fd).size;
    const start = Math.max(0, size - bytes);
    // One byte before the window tells whether the window starts on a line boundary.
    const from = start > 0 ? start - 1 : 0;
    const buffer = Buffer.alloc(size - from);
    const read = readSync(fd, buffer, 0, buffer.length, from);
    const text = buffer.subarray(0, read).toString("utf8");
    if (start === 0) return text;
    const newline = text.indexOf("\n");
    return newline === -1 ? "" : text.slice(newline + 1);
  } finally {
    closeSync(fd);
  }
}

const nameSafe = (value) => String(value).replace(/[^A-Za-z0-9._-]/g, "-").replace(/^-+|-+$/g, "") || "none";
const field = (value) => String(value).replace(/\s+/g, " ").trim() || "-";

/**
 * The newest saved turn of `task` in `finalDir` (as main() names them), read back:
 * `{ file, savedAt, excerpt }`, or null when there is none or it cannot be read. Newest by
 * mtime, ties broken by name. Never throws.
 */
export function lastSavedTurn(finalDir, task) {
  try {
    const prefix = `${nameSafe(task)}-turn-`;
    let newest = null;
    for (const name of readdirSync(finalDir)) {
      if (!name.startsWith(prefix) || !name.endsWith(".md")) continue;
      const file = join(finalDir, name);
      let mtimeMs;
      try {
        mtimeMs = statSync(file).mtimeMs;
      } catch {
        continue;
      }
      if (
        !newest ||
        mtimeMs > newest.mtimeMs ||
        (mtimeMs === newest.mtimeMs && name > newest.name)
      ) {
        newest = { name, file, mtimeMs };
      }
    }
    if (!newest) return null;
    const text = readFileSync(newest.file, "utf8");
    return {
      file: newest.file,
      savedAt: new Date(newest.mtimeMs).toISOString(),
      excerpt: text.replace(/\s+/g, " ").trim().slice(0, EXCERPT_CHARS),
    };
  } catch {
    return null;
  }
}

function resultId(fresh) {
  return nameSafe(`result-${Math.round(fresh.mtimeMs)}-${fresh.result.outcome}-${fresh.result.at ?? ""}`);
}

/**
 * Command line for the relay:
 *   node session-turn.mjs <sessionFile> <armedAtMs> <resultPath> <outDir> <task> <runsDir>
 * A result written after the arm time settles the lane, or asks a question: it prints
 *   result-<mtime>-<outcome>-<at> <settled|question> <resultPath> orch_report <summary|question> <outcome>
 * (a worker that called orch_report ends its run on that tool call, so there may be no
 * final message at all). Otherwise, on a turn end it saves the final message to
 * <outDir>/<task>-turn-<id>.md (once per turn) and prints
 *   <id> turn_ended <savedFile|-> <stopReason> <excerpt> <outcome|none>
 * A worker that stopped while its own run_command still runs has not ended its work: it prints
 *   <id> waiting - run_command - none
 * If a fresh `no_report` result exists but the session file has no readable turn end,
 * it still prints `turn_ended` from the result so the lane does not stall until idle grace.
 * Six tab-separated, never-empty fields; nothing when there is neither. It always exits 0:
 * a reading problem is "nothing seen", which the relay's idle watchdog still covers.
 */
function main([sessionFile, armedAt, resultPath, outDir, task, runsDir]) {
  const armedAtMs = Number(armedAt);
  const fresh = freshResult(resultPath, armedAtMs);
  const status = resultStatus(fresh?.result);
  if (status !== "turn_ended") {
    const said = status === "question" ? fresh.result.reason : fresh.result.summary;
    const fields = [resultId(fresh), status, resultPath, "orch_report", String(said ?? "").slice(0, EXCERPT_CHARS), fresh.result.outcome];
    process.stdout.write(`${fields.map(field).join("\t")}\n`);
    return;
  }
  let end = null;
  try {
    end = lastTurnEnd(readSessionTail(sessionFile), armedAtMs);
  } catch {
    end = null;
  }
  if (!end) {
    if (fresh?.result.outcome === "no_report") {
      const fields = [resultId(fresh), "turn_ended", "-", "settle_hook", String(fresh.result.summary ?? "").slice(0, EXCERPT_CHARS), "no_report"];
      process.stdout.write(`${fields.map(field).join("\t")}\n`);
    }
    return;
  }
  const id = nameSafe(end.id);
  if (!fresh && end.stopReason === "stop" && runsDir && awaitsCommand(sessionFile, runsDir)) {
    process.stdout.write(`${[id, "waiting", "-", "run_command", "-", "none"].join("\t")}\n`);
    return;
  }
  let saved = "-";
  try {
    saved = join(outDir, `${nameSafe(task)}-turn-${id}.md`);
    // Written once per turn, through a temporary file, so a reader never sees it empty
    // or half-written and a later check never rewrites what was already read.
    if (!existsSync(saved)) {
      const temp = `${saved}.${process.pid}.tmp`;
      writeFileSync(temp, end.text, "utf8");
      renameSync(temp, saved);
    }
  } catch (error) {
    saved = "-";
    process.stderr.write(`session-turn: could not save the final message: ${error?.message ?? error}\n`);
  }
  const fields = [id, "turn_ended", saved, nameSafe(end.stopReason), end.text.slice(0, EXCERPT_CHARS), fresh?.result.outcome ?? "none"];
  process.stdout.write(`${fields.map(field).join("\t")}\n`);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2));
}
