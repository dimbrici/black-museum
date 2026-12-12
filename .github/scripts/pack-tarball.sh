#!/usr/bin/env bash
# Packs @dimbrici/bm into the release tarball and checks what it carries.
#
# Usage: .github/scripts/pack-tarball.sh
#
# Run from the repository root after `npm ci`. `npm pack` runs prepack (build
# dist/ and write the marker) and postpack (remove the marker again). The script
# leaves two identical files in the current directory:
#   bm.tgz                    the stable name behind releases/latest/download/bm.tgz
#   dimbrici-bm-<version>.tgz the versioned name npm gives the tarball
# It prints the versioned file name on stdout and, inside GitHub Actions, also
# writes it to $GITHUB_OUTPUT as `versioned`.
set -euo pipefail

STABLE_NAME=bm.tgz
REQUIRED_FILES=(dist/bm.js .bm-framework.json package.json LICENSE THIRD_PARTY_NOTICES.md)

pack_json="$(mktemp)"
trap 'rm -f "$pack_json"' EXIT

# The build's own output precedes the JSON on stdout; keep only the JSON array.
# stderr stays visible, so a failing build or marker step says why.
npm pack --json --loglevel=error | sed -n '/^\[/,$p' >"$pack_json"

versioned="$(
  node - "$pack_json" "${REQUIRED_FILES[@]}" <<'NODE'
const fs = require('node:fs');
const [packJson, ...required] = process.argv.slice(2);
const [info] = JSON.parse(fs.readFileSync(packJson, 'utf8'));
const packed = new Set(info.files.map((f) => f.path));
const missing = required.filter((f) => !packed.has(f));
if (missing.length > 0) {
  console.error(`missing from tarball: ${missing.join(', ')}`);
  process.exit(1);
}
process.stdout.write(info.filename);
NODE
)"

cp "$versioned" "$STABLE_NAME"
echo "packed $versioned and $STABLE_NAME" >&2

if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  echo "versioned=$versioned" >>"$GITHUB_OUTPUT"
fi
echo "$versioned"
