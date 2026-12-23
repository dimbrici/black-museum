/**
 * The human's own words, saved beside the package file in `.planning/ledger/<ID>.request.json`.
 *
 * The contract is the Orchestrator's rewording, so a mistake in it is invisible to a worker and a
 * reviewer who see nothing else. build_brief.py prints these words above the contract.
 */

import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

/** What relays and the watchdog send arrives as a user message too. */
const EVENT = "RELAY_EVENT:";

const requestPath = (cwd: string, id: string) => join(cwd, ".planning", "ledger", `${id}.request.json`);

/** The text of every message the human typed, oldest first, from the session's entries. */
export function wordsOf(entries: readonly any[]): string[] {
  return entries
    .filter((entry) => entry.type === "message" && entry.message.role === "user")
    .map(({ message: { content } }) =>
      typeof content === "string" ? content : content.filter((part: any) => part.type === "text").map((part: any) => part.text).join(""),
    )
    .filter((text) => text.trim() && !text.startsWith(EVENT));
}

export function readRequest(cwd: string, id: string): string[] | null {
  const path = requestPath(cwd, id);
  return existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : null;
}

/** Save the words once per package. A correction also keeps those of the package it replaces. */
export function saveRequest(cwd: string, id: string, words: string[], replaces?: string): void {
  const all = [...new Set([...((replaces && readRequest(cwd, replaces)) || []), ...words])];
  const path = requestPath(cwd, id);
  if (all.length === 0 || existsSync(path)) return;
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, `${JSON.stringify(all, null, 2)}\n`, "utf8");
}
