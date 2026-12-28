/**
 * The write rules for `.planning/ledger/`, with no pi dependency so they run anywhere
 * Node does. The tool entry (../ledger-update.ts) only registers the tool and calls this.
 *
 * Two operations, and no others:
 *   create  a new .md file with the given body; refused if the file already exists.
 *   append  a `## <heading>` section and body at the end of an existing file; refused if
 *           the file does not exist. Existing bytes are never touched.
 * There is no rewrite, edit or delete, so a ledger file can only grow. Every appended section
 * ends with a `recorded:` line from the clock, because a model does not know the date.
 * Package files are not written here: orch_open writes them (open-package.ts).
 *
 * Corrections: an append may name, in `supersedes`, the heading of an earlier section in
 * the same file. The new section then opens with a `Supersedes: <heading>` line, and the
 * earlier section stays as it was. The heading must match a whole `## ` line in the file.
 *
 * Fix loop: a section headed `Fix cycle ...` records one correction cycle, and at most three
 * may be live (not superseded). A section headed `Loop stopped ...` carries a `reason: <r>`
 * line. A closing state section (ACCEPTED and the like) is refused while a live fix cycle
 * has no `Loop stopped` after it.
 *
 * Context-guard markers are refused. A context-guard trim replaces old tool output with a
 * placeholder that names a retrieval id; a model that copied such a placeholder into a
 * write once overwrote real files. A refusal writes nothing and says what to do instead.
 */

import { appendFileSync, existsSync, lstatSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export type LedgerOperation = "create" | "append";

export interface LedgerRequest {
  cwd: string;
  operation: LedgerOperation;
  file: string;
  heading?: string;
  supersedes?: string;
  body: string;
}

export interface LedgerResult {
  file: string;
  operation: LedgerOperation;
  size: number;
}

/** A refusal: the write did not happen, and the message says what to do instead. */
export class LedgerRefusal extends Error {
  constructor(message: string) {
    super(`ledger_update refused: ${message} Nothing was written.`);
    this.name = "LedgerRefusal";
  }
}

const LEDGER_DIR = [".planning", "ledger"];

const MARKERS = [/context_retrieve id=[0-9a-f]{10}/, /chars hidden here by a client-side trim/];

// Control characters, including NUL and newline: a file name carrying one is never a
// plain name, and a newline would split the name across two lines in any listing.
const CONTROL = /[\x00-\x1f\x7f]/;

function checkFileName(file: string): void {
  const plain =
    file.endsWith(".md") &&
    !file.startsWith(".") &&
    !/[/\\]/.test(file) &&
    !CONTROL.test(file) &&
    !file.includes("..");
  if (!plain) {
    throw new LedgerRefusal(
      `"${JSON.stringify(file).slice(1, -1)}" is not a plain .md file name. Use a name such as T280-decision.md: no path separators, no "..", no leading dot, no control characters.`,
    );
  }
}

function checkNoMarker(field: string, text: string): void {
  if (MARKERS.some((marker) => marker.test(text))) {
    throw new LedgerRefusal(
      `the ${field} contains a context-guard marker ("context_retrieve id=..." or "chars hidden here by a client-side trim"). ` +
        `That is a placeholder for text that was trimmed from your view, not content. Re-read the source file and write the real text.`,
    );
  }
}

/** Checks a single-line, marker-free value of a named field and returns it trimmed. */
function singleLine(field: string, value: string): string {
  if (value.trim() === "") throw new LedgerRefusal(`${field} must not be empty.`);
  if (/[\r\n]/.test(value)) throw new LedgerRefusal(`${field} must be a single line.`);
  checkNoMarker(field, value);
  return value.trim();
}

const MAX_FIX_CYCLES = 3;
const STOP_REASONS = ["completed", "max_cycles", "no_progress", "disagreement", "scope_change", "escalated"];
// State sections that close or hand off the work; each needs the fix loop explained first.
const CLOSING_STATES = ["ACCEPTED", "AWAITING_INTEGRATION", "INTEGRATED", "BLOCKED", "ESCALATED"];

interface Section {
  heading: string;
  body: string[];
}

function parseSections(text: string): Section[] {
  const sections: Section[] = [];
  for (const line of text.split(/\r?\n/)) {
    const match = /^## (.*)$/.exec(line);
    if (match) sections.push({ heading: match[1].trimEnd(), body: [] });
    else if (sections.length > 0) sections[sections.length - 1].body.push(line);
  }
  return sections;
}

/** The heading a section supersedes: its first non-empty body line, `Supersedes: <heading>`. */
function supersededHeading(section: Section): string | undefined {
  const first = section.body.find((line) => line.trim() !== "");
  const match = first === undefined ? undefined : /^Supersedes: (.*)$/.exec(first.trimEnd());
  return match?.[1];
}

/** Sections that no later section supersedes, in file order. */
function liveSections(sections: Section[]): Section[] {
  return sections.filter((section, i) =>
    !sections.slice(i + 1).some((later) => supersededHeading(later) === section.heading),
  );
}

const isFixCycle = (heading: string) => heading.startsWith("Fix cycle");
const isLoopStopped = (heading: string) => heading.startsWith("Loop stopped");
const isState = (heading: string, words: string[]) =>
  words.some((word) => heading === word || heading.startsWith(`${word} `));

export interface FixLoop {
  /** The fix cycles that still count. */
  cycles: number;
  /** No 'Loop stopped' after the last one. */
  open: boolean;
  /** The last cycle's `commit:` line, the commit whose review failed, and its `findings:` file. */
  commit: string | null;
  findings: string | null;
}

export function fixLoop(text: string): FixLoop {
  const sections = liveSections(parseSections(text));
  const last = sections.findLastIndex((s) => isFixCycle(s.heading));
  const line = (key: string) => (last < 0 ? null : fieldOf(sections[last], key));
  return {
    cycles: sections.filter((s) => isFixCycle(s.heading)).length,
    open: last >= 0 && !sections.slice(last + 1).some((s) => isLoopStopped(s.heading)),
    commit: line("commit"),
    findings: line("findings"),
  };
}

/** The value of a `key: value` line in a section, or null. */
function fieldOf(section: Section, key: string): string | null {
  const line = section.body.find((l) => l.startsWith(`${key}: `));
  return line ? line.slice(key.length + 2).trim() || null : null;
}

/** Whether the last `Plan checked` section says the read-back matched or was corrected, as build_brief.py reads it. */
export function planChecked(text: string): boolean {
  const last = parseSections(text).findLast((s) => s.heading.startsWith("Plan checked"));
  return last?.body.some((l) => ["result: match", "result: corrected"].includes(l.trim())) ?? false;
}

function checkFixLoop(current: string, title: string, replaced: string | undefined, body: string): void {
  if (isLoopStopped(title)) {
    const reason = /^\s*reason:\s*(\S+)\s*$/m.exec(body)?.[1];
    if (reason === undefined || !STOP_REASONS.includes(reason)) {
      throw new LedgerRefusal(
        `a 'Loop stopped' section needs a line "reason: <r>" in its body, with r one of ${STOP_REASONS.join(", ")}.`,
      );
    }
    return;
  }
  const loop = fixLoop(current);
  if (isFixCycle(title)) {
    // A section that replaces a fix cycle swaps one for another and adds none.
    const swaps = replaced !== undefined && isFixCycle(replaced);
    if (!swaps && loop.cycles >= MAX_FIX_CYCLES) {
      throw new LedgerRefusal(
        `the loop is capped at three fix cycles; append a 'Loop stopped' section with reason: max_cycles and escalate to the human.`,
      );
    }
    return;
  }
  if (isState(title, CLOSING_STATES) && loop.open) {
    throw new LedgerRefusal(
      `record why the fix loop stopped first: append a 'Loop stopped' section with reason: <${STOP_REASONS.join(" | ")}>.`,
    );
  }
}

export function ledgerUpdate({ cwd, operation, file, heading, supersedes, body }: LedgerRequest): LedgerResult {
  if (operation !== "create" && operation !== "append") {
    throw new LedgerRefusal(`unknown operation "${String(operation)}". Use "create" or "append"; nothing else writes the ledger.`);
  }
  if (file.endsWith(".package.yaml")) {
    throw new LedgerRefusal(`${file} is a package file, and orch_open writes those. To correct one, call orch_open with replaces set to its id and the fields that change.`);
  }
  checkFileName(file);
  if (body.trim() === "") throw new LedgerRefusal("the body is empty or only whitespace.");
  checkNoMarker("body", body);

  const dir = join(cwd, ...LEDGER_DIR);
  const path = join(dir, file);

  if (operation === "create") {
    if (supersedes !== undefined) {
      throw new LedgerRefusal(`supersedes works only with append: a new file has no earlier section to replace.`);
    }
    mkdirSync(dir, { recursive: true });
    try {
      // flag "wx" fails if anything already sits at the path, a symlink included.
      writeFileSync(path, `${body.trimEnd()}\n`, { flag: "wx" });
    } catch (error) {
      if ((error as { code?: string }).code === "EEXIST") {
        throw new LedgerRefusal(
          `${file} already exists, and create never overwrites. To add to it, use operation "append" with a heading.`,
        );
      }
      throw error;
    }
  } else {
    // operation is "append" here: the check at the top refused everything else.
    if ((heading ?? "").trim() === "") throw new LedgerRefusal("append needs a non-empty heading.");
    const title = singleLine("the heading", heading ?? "");
    const replaced = supersedes === undefined ? undefined : singleLine("supersedes", supersedes);

    let stat;
    try {
      stat = lstatSync(path);
    } catch {
      throw new LedgerRefusal(`${file} does not exist in .planning/ledger/. Use operation "create" to make it first.`);
    }
    if (!stat.isFile()) {
      throw new LedgerRefusal(`${file} is not a regular file (a symlink or a directory is refused), so it will not be appended to.`);
    }

    const current = readFileSync(path, "utf8");
    if (replaced !== undefined && !current.split(/\r?\n/).some((line) => line.trimEnd() === `## ${replaced}`)) {
      throw new LedgerRefusal(
        `${file} has no section headed "## ${replaced}". supersedes must name an existing section heading exactly, without the ##.`,
      );
    }
    checkFixLoop(current, title, replaced, body);
    const note = replaced === undefined ? "" : `Supersedes: ${replaced}\n\n`;
    const separator = current === "" || current.endsWith("\n\n") ? "" : current.endsWith("\n") ? "\n" : "\n\n";
    appendFileSync(path, `${separator}## ${title}\n\n${note}${body.trimEnd()}\nrecorded: ${new Date().toISOString()}\n`);
  }

  return { file, operation, size: statSync(path).size };
}

/** One package's ledger, `<ID>.md`, made when its first section is written. */
export function packageLedger(cwd: string, id: string) {
  const file = `${id}.md`;
  const path = join(cwd, ...LEDGER_DIR, file);
  return {
    read: () => (existsSync(path) ? readFileSync(path, "utf8") : ""),
    append(heading: string, body: string) {
      if (!existsSync(path)) ledgerUpdate({ cwd, operation: "create", file, body: `# ${id}` });
      ledgerUpdate({ cwd, operation: "append", file, heading, body });
    },
  };
}
