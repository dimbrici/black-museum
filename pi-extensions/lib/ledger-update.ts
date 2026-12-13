/**
 * The write rules for `.planning/ledger/`, with no pi dependency so they run anywhere
 * Node does. The tool entry (../ledger-update.ts) only registers the tool and calls this.
 *
 * Two operations, and no others:
 *   create  a new file with the given body; refused if the file already exists. Besides
 *           .md files, a plain `<ID>.package.yaml` package record may be created; it is
 *           never appended to.
 *   append  a `## <heading>` section and body at the end of an existing file; refused if
 *           the file does not exist. Existing bytes are never touched.
 * There is no rewrite, edit or delete, so a ledger file can only grow.
 *
 * Corrections: an append may name, in `supersedes`, the heading of an earlier section in
 * the same file. The new section then opens with a `Supersedes: <heading>` line, and the
 * earlier section stays as it was. The heading must match a whole `## ` line in the file.
 *
 * Context-guard markers are refused. A context-guard trim replaces old tool output with a
 * placeholder that names a retrieval id; a model that copied such a placeholder into a
 * write once overwrote real files. A refusal writes nothing and says what to do instead.
 */

import { appendFileSync, lstatSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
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
    (file.endsWith(".md") || file.endsWith(".package.yaml")) &&
    !file.startsWith(".") &&
    !/[/\\]/.test(file) &&
    !CONTROL.test(file) &&
    !file.includes("..");
  if (!plain) {
    throw new LedgerRefusal(
      `"${JSON.stringify(file).slice(1, -1)}" is not a plain .md or .package.yaml file name. Use a name such as T280-decision.md or T280.package.yaml: no path separators, no "..", no leading dot, no control characters.`,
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

export function ledgerUpdate({ cwd, operation, file, heading, supersedes, body }: LedgerRequest): LedgerResult {
  if (operation !== "create" && operation !== "append") {
    throw new LedgerRefusal(`unknown operation "${String(operation)}". Use "create" or "append"; nothing else writes the ledger.`);
  }
  checkFileName(file);
  if (operation === "append" && file.endsWith(".package.yaml")) {
    throw new LedgerRefusal(
      `${file} is a package file, which is written once with create. A correction is a new package id with its own file.`,
    );
  }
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
    const note = replaced === undefined ? "" : `Supersedes: ${replaced}\n\n`;
    const separator = current === "" || current.endsWith("\n\n") ? "" : current.endsWith("\n") ? "\n" : "\n\n";
    appendFileSync(path, `${separator}## ${title}\n\n${note}${body.trimEnd()}\n`);
  }

  return { file, operation, size: statSync(path).size };
}
