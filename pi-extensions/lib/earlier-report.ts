/**
 * The package report across fix cycles.
 *
 * A fixing worker writes only about its fix. Its report has to answer every claim all the same,
 * so the report from before the fix is set aside when the worker starts and put back under the
 * new text when it hands in. Setting it aside also means that a worker which writes nothing
 * cannot hand in the old report as its own.
 */

import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";

const asidePath = (report: string, cycle: number) => `${report.replace(/\.md$/, "")}-before-fix${cycle}.md`;

/** Once per cycle: what a second worker finds in the report is a half-done fix, not the earlier report. */
export function setAside(report: string, cycle: number): void {
  const aside = asidePath(report, cycle);
  if (existsSync(report) && !existsSync(aside)) renameSync(report, aside);
}

/** Safe to repeat: a report that already ends with the earlier one stays as it is. */
export function putBack(report: string, cycle: number): void {
  const aside = asidePath(report, cycle);
  if (!existsSync(report) || !existsSync(aside)) return;
  const text = readFileSync(report, "utf8");
  const earlier = `\n# Report before fix cycle ${cycle}\n\nKept as it was. Where the two differ, the text above is newer.\n\n${readFileSync(aside, "utf8")}`;
  if (!text.endsWith(earlier)) writeFileSync(report, text + earlier, "utf8");
}
