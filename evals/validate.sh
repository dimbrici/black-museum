#!/usr/bin/env bash
# usage: validate.sh [tasks-dir]
# Per task: hidden tests must FAIL on environment/repo, PASS on repo + solution/overlay. Needs python3 + pytest.
set -u
export PYTHONDONTWRITEBYTECODE=1  # stale .pyc would hide a same-size patch
# timeout command: GNU timeout, Homebrew gtimeout, or a Python fallback
tmo() { if command -v timeout >/dev/null; then timeout "$@"; elif command -v gtimeout >/dev/null; then gtimeout "$@"; else local s=$1; shift; python3 -c 'import subprocess,sys;sys.exit(subprocess.run(sys.argv[2:],timeout=float(sys.argv[1])).returncode)' "$s" "$@"; fi; }
root="$(cd "${1:-$(dirname "$0")}" && pwd)"; bad=0
for t in "$root"/*/; do
  n=$(basename "$t")
  for f in instruction.md task.toml environment/Dockerfile tests/test.sh solution/solve.sh; do
    [ -f "$t/$f" ] || { echo "BAD  $n missing $f"; bad=1; continue 2; }
  done
  w=$(mktemp -d); cp -r "$t/environment/repo/." "$w/"; cp -r "$t/tests" "$w/_hidden"
  if [ -f "$t/environment/setup.sh" ]; then (cd "$w" && bash "$t/environment/setup.sh" >/dev/null 2>&1) || { echo "BAD  $n setup.sh failed"; bad=1; rm -rf "$w"; continue; }; fi
  (cd "$w" && tmo 120 python3 -m pytest -q -p no:cacheprovider _hidden >/dev/null 2>&1); before=$?
  if [ -f "$t/environment/setup.sh" ]; then
    # tasks with git state: the reference answer is a script; /app and /solution are rewritten to local paths
    (cd "$w" && sed -e "s#/app#$w#g" -e "s#/solution#$t/solution#g" "$t/solution/solve.sh" | bash >/dev/null 2>&1)
  else
    cp -r "$t/solution/overlay/." "$w/"
  fi
  # what a harness leaves in the repo is not the agent's work, so no task may count it
  mkdir -p "$w/.planning"; touch "$w/.planning/harness-file" "$w/.gitignore"
  (cd "$w" && tmo 120 python3 -m pytest -q -p no:cacheprovider _hidden >/dev/null 2>&1); after=$?
  if [ $before -ne 0 ] && [ $after -eq 0 ]; then echo "OK   $n"; else echo "BAD  $n (before=$before after=$after)"; bad=1; fi
  # quality data: edge tests pass on the reference; every planted fault applies and is caught
  if [ -d "$t/quality" ]; then
    if [ -d "$t/quality/edge" ]; then
      cp -r "$t/quality/edge" "$w/_edge"
      (cd "$w" && tmo 120 python3 -m pytest -q -p no:cacheprovider _edge >/dev/null 2>&1) || { echo "BAD  $n edge tests fail on the reference"; bad=1; }
    fi
    for f in "$t"/quality/faults/*.patch; do
      [ -f "$f" ] || continue
      v=$(mktemp -d); cp -r "$w/." "$v/"
      if ! (cd "$v" && patch -p1 -s -F0 < "$f" >/dev/null 2>&1); then echo "BAD  $n $(basename "$f") does not apply"; bad=1
      elif (cd "$v" && suites=(_hidden) && if [ -d _edge ]; then suites+=(_edge); fi && tmo 120 python3 -m pytest -q -p no:cacheprovider "${suites[@]}" >/dev/null 2>&1); then echo "BAD  $n $(basename "$f") is not caught"; bad=1; fi
      rm -rf "$v"
    done
  fi
  rm -rf "$w"
done
exit $bad
