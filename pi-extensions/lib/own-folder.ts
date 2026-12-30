/**
 * Where the Orchestrator may edit: only in the folder of a package it does itself.
 *
 * Reads the disk, so guard.mjs stays pure. Links are followed first, because a link inside the
 * folder can lead back into the main tree.
 */

import { lstatSync, realpathSync } from "node:fs";
import { basename, dirname, join, relative, resolve, sep } from "node:path";
import { ownFolders } from "./lanes.ts";

/** The file a write to `path` would really change. Throws on a link that leads nowhere. */
export function landing(path: string): string {
  if (lstatSync(path, { throwIfNoEntry: false })) return realpathSync(path);
  const parent = dirname(path);
  return parent === path ? path : join(landing(parent), basename(path));
}

export function inOwnFolder(cwd: string, path: string): boolean {
  if (!path) return false;
  try {
    const target = landing(resolve(cwd, path));
    return ownFolders(cwd).some((folder) => {
      const parts = relative(realpathSync(folder), target).split(sep);
      // `.git` links the folder to its branch, which only code moves.
      return parts[0] !== "" && parts[0] !== ".." && !parts.includes(".git");
    });
  } catch {
    return false;
  }
}
