// Provider overrides: settings pi needs for a model that the model's own entry
// does not carry (for example Copilot Haiku rejects strict tool schemas). They are
// declared in the `bm.providerOverrides` table of this package's package.json and
// merged into the user's `~/.pi/agent/models.json`, which the user also edits, so a
// key the user already set is never replaced and nothing else in the file moves.

import * as path from 'node:path';
import { BmError, readTextIfExists, writeFileAtomic } from './util.ts';

export type ProviderOverride = { provider: string; model: string; compat: Record<string, unknown> };

const asObject = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};

export function readProviderOverrides(manifest: unknown): ProviderOverride[] {
  const table = asObject(manifest).bm;
  const raw = asObject(table).providerOverrides;
  if (raw === undefined) return [];
  if (!Array.isArray(raw)) throw new BmError('internal', 'package.json bm.providerOverrides must be an array');
  return raw.map((entry, index) => {
    const { provider, model, compat } = asObject(entry);
    if (typeof provider !== 'string' || typeof model !== 'string' || Object.keys(asObject(compat)).length === 0) {
      throw new BmError('internal', `package.json bm.providerOverrides[${index}] needs provider, model and compat`);
    }
    return { provider, model, compat: asObject(compat) };
  });
}

export function modelsJsonPath(home: string): string {
  return path.join(path.resolve(home), '.pi', 'agent', 'models.json');
}

// Adds every missing key; returns the path when the file changed, else null.
export function applyProviderOverrides(home: string, overrides: ProviderOverride[]): string | null {
  if (overrides.length === 0) return null;
  const target = modelsJsonPath(home);
  const text = readTextIfExists(target);
  let doc: Record<string, unknown> = {};
  if (text !== null && text.trim() !== '') {
    try {
      doc = asObject(JSON.parse(text));
    } catch {
      throw new BmError('foreign', `${target} is not valid JSON; fix it and run bm update again`);
    }
  }
  let changed = false;
  const providers = asObject(doc.providers);
  for (const { provider, model, compat } of overrides) {
    const entry = asObject(providers[provider]);
    const modelOverrides = asObject(entry.modelOverrides);
    const modelEntry = asObject(modelOverrides[model]);
    const merged = asObject(modelEntry.compat);
    for (const [key, value] of Object.entries(compat)) {
      if (key in merged) continue;
      merged[key] = value;
      changed = true;
    }
    modelEntry.compat = merged;
    modelOverrides[model] = modelEntry;
    entry.modelOverrides = modelOverrides;
    providers[provider] = entry;
  }
  if (!changed) return null;
  doc.providers = providers;
  writeFileAtomic(target, `${JSON.stringify(doc, null, 2)}\n`, 0o644);
  return target;
}
