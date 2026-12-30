/** The relay that watches one worker: its script and the files beside it. */

import { spawn } from "node:child_process";
import { chmodSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { inboxDir, relayDir, runsDir } from "./orch-home.mjs";
import { resultPathFor } from "./orch-report.mjs";
import { relayScript } from "./relay-script.mjs";

const RELAY_LIB_RELATIVE = ".planning/orch/relay-lib.sh";

/**
 * The turn-end reader the relay runs as a command. It travels in this folder
 * (see the co-location requirement in orch-dispatch.md).
 */
const SESSION_TURN = fileURLToPath(new URL("./session-turn.mjs", import.meta.url));

export const relayPath = (cwd: string, relayTask: string) => join(relayDir(cwd), `${relayTask}-watch.sh`);

/** The file a relay leaves once it has reported how its worker ended. */
const toldPath = (cwd: string, relayTask: string) => join(relayDir(cwd), `${relayTask}.told`);

/** Write the relay for a worker, armed now: only turns that end after this belong to it. */
export function writeRelay(cwd: string, w: { agent: string; task: string; report: string; tskId?: string }): string {
  const root = relayDir(cwd);
  mkdirSync(root, { recursive: true });
  const stamp = join(root, `${w.task}.armed`);
  const armedAt = Date.now();
  const scriptPath = relayPath(cwd, w.task);
  writeFileSync(stamp, "", "utf8");
  rmSync(toldPath(cwd, w.task), { force: true });
  writeFileSync(
    scriptPath,
    relayScript({
      agent: w.agent,
      task: w.task,
      report: w.report,
      result: resultPathFor(w.report),
      tskId: w.tskId ?? "",
      relayLib: join(cwd, RELAY_LIB_RELATIVE),
      inbox: inboxDir(cwd),
      told: toldPath(cwd, w.task),
      stamp,
      log: join(root, `${w.task}-relay.log`),
      node: process.execPath,
      sessionTurn: SESSION_TURN,
      armedAt,
      finalDir: join(root, `${w.task}-turns`),
      runsDir: runsDir(cwd),
    }),
    "utf8",
  );
  chmodSync(scriptPath, 0o755);
  return scriptPath;
}

export function startRelay(scriptPath: string): void {
  spawn(scriptPath, [], { detached: true, stdio: "ignore" }).unref();
}
