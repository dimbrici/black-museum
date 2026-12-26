// usage: node verdict/cli.ts <harbor-job-dir>
// Prints one JSON line per trial, then a count per verdict. Read-only: rerunning gives the same output.
import { countVerdicts } from "./verdict.ts";

const jobDir = process.argv[2];
if (!jobDir) {
  console.error("usage: node verdict/cli.ts <harbor-job-dir>");
  process.exit(64);
}

const counts = countVerdicts(jobDir, (trial, record) => console.log(JSON.stringify({ trial, ...record })));
console.log(JSON.stringify({ counts }));
