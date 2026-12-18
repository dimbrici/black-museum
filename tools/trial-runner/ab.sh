#!/bin/sh
# A/B run: for each model and task, one control job and one skill job through run.sh, then the
# verdict table. Arms run one after the other, never in parallel, because run.sh creates and deletes
# the same key file. The order alternates per (task, model) pair so provider drift hits both arms alike.
# Each job's manifest line goes to jobs/<name>.ab.tsv; reprint the table with verdict/compare.ts.
#
# usage: [MODELS="<model> ..."] [TASKS="<task> ..."] [K=5] [UNPINNED=1] ./ab.sh <name> <skill-dir> [extra harbor args...]
#   MODELS: default "deepseek/deepseek-v4.1-flash z-ai/glm-5.3-flash"; "mock" runs the scripted mock model, no cost.
#   TASKS:  default "refactor-pricing refactor-report refactor-status"; each must be pinned (pin-images.sh).
#   UNPINNED=1 skips the pin check; the arms may then start from different images.
set -e
name="$1"
skilldir="$2"
[ -n "$name" ] && [ -n "$skilldir" ] || { echo "usage: [MODELS=...] [TASKS=...] [K=5] ./ab.sh <name> <skill-dir> [extra harbor args...]" >&2; exit 64; }
shift 2
# Resolve the skill dir before the cd below: a relative path means the caller's directory.
[ -f "$skilldir/SKILL.md" ] || { echo "no SKILL.md in skill dir: $skilldir" >&2; exit 64; }
skilldir=$(cd "$skilldir" && pwd)
cd "$(dirname "$0")"

models=${MODELS:-"deepseek/deepseek-v4.1-flash z-ai/glm-5.3-flash"}
tasks=${TASKS:-"refactor-pricing refactor-report refactor-status"}
k=${K:-5}
manifest="jobs/$name.ab.tsv"

# A task is pinned when its task.toml has docker_image in both [environment] and [verifier.environment].
is_pinned() {
  awk '
    /^\[/ { section = $0 }
    /^docker_image = / && section == "[environment]" { agent = 1 }
    /^docker_image = / && section == "[verifier.environment]" { verifier = 1 }
    END { exit !(agent && verifier) }
  ' "$1"
}

status=0
[ ! -e "$manifest" ] || { echo "$manifest already exists: job names must be new" >&2; exit 64; }
for task in $tasks; do
  if [ ! -f "tasks/$task/task.toml" ]; then
    echo "no such task: tasks/$task" >&2
    status=64
  elif [ "${UNPINNED:-0}" = 1 ]; then
    echo "warning: UNPINNED=1, the arms of $task may start from different images" >&2
  elif ! is_pinned "tasks/$task/task.toml"; then
    echo "task $task is not pinned: run ./pin-images.sh $task" >&2
    status=64
  fi
done
for model in $models; do
  slug=$(printf '%s' "$model" | sed 's/[^A-Za-z0-9.]/-/g')
  for task in $tasks; do
    for arm in control skill; do
      job="$name-$slug-$task-$arm"
      [ ! -e "jobs/$job" ] || { echo "jobs/$job already exists: job names must be new" >&2; status=64; }
    done
  done
done
[ "$status" = 0 ] || exit 64

# Runs one arm. MODEL is unset for the mock model, which run.sh reads as the scripted mock.
run_arm() {  # <job> <skill-dir or empty> [extra harbor args...]
  job=$1; skill=$2; shift 2
  if [ -n "$skill" ]; then set -- --skill "$skill" "$@"; fi
  if [ "$model" = mock ]; then
    unset MODEL
    TASK="$task" ./run.sh "$job" -k "$k" "$@"
  else
    TASK="$task" MODEL="$model" ./run.sh "$job" -k "$k" "$@"
  fi
}

pair=0
for model in $models; do
  slug=$(printf '%s' "$model" | sed 's/[^A-Za-z0-9.]/-/g')
  for task in $tasks; do
    pair=$((pair + 1))
    # Odd pairs run control first, even pairs skill first.
    if [ $((pair % 2)) -eq 1 ]; then order="control skill"; else order="skill control"; fi
    for arm in $order; do
      if [ "$arm" = control ]; then
        job="$name-$slug-$task-control"
        run_arm "$job" "" "$@"
      else
        job="$name-$slug-$task-skill"
        run_arm "$job" "$skilldir" "$@"
      fi
      mkdir -p jobs
      printf '%s\t%s\t%s\tjobs/%s\n' "$model" "$task" "$arm" "$job" >> "$manifest"
    done
  done
done

printf '\nA/B %s: skill %s\n' "$name" "$skilldir"
node verdict/compare.ts "$manifest"
echo "reprint: node verdict/compare.ts $manifest"
