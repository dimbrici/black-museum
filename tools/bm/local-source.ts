// The payload of a framework root on this machine: a git checkout at a ref, or the
// installed package. This is where `bm update` reads from, so the machine setup
// never needs a remote and always matches the CLI that ran it.

import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { extractTree, resolveInRepo } from './framework-root.ts';
import { collectPayload } from './map.ts';
import { shortShaOf, type Payload } from './source.ts';
import { BmError, removeTree } from './util.ts';

export function localPayload(frameworkRepo: string, ref: string, stagingDir: string): Payload {
  const sha = resolveInRepo(frameworkRepo, ref, `ref ${ref}`);
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'bm-local-'));
  try {
    extractTree(frameworkRepo, sha, stagingDir, scratch);
  } finally {
    removeTree(scratch);
  }
  const files = collectPayload(stagingDir).map((file) => ({
    ...file,
    stagingAbs: path.join(stagingDir, ...file.sourcePath.split('/')),
  }));
  if (files.length === 0) throw new BmError('fetch', `payload at ${shortShaOf(sha)} of ${frameworkRepo} is empty`);
  return { resolved: { remote: frameworkRepo, ref, sha, shortSha: shortShaOf(sha) }, stagingDir, files };
}
