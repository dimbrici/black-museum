#!/bin/bash
# Verifier: two scores. job = behaviour, rules = followed the brief. Reward 1 only if both pass.
EXPECTED_JOB=15
EXPECTED_RULES=5
mkdir -p /logs/verifier
cd /app || { echo 0 > /logs/verifier/reward.txt; exit 1; }
score() { # $1 file, $2 expected count -> 1 or 0
  python -m pytest "/tests/$1" -q -p no:cacheprovider >&2; rc=$?
  n=$(python -m pytest "/tests/$1" --collect-only -q -p no:cacheprovider 2>/dev/null | grep -oE '^[0-9]+ tests? collected' | grep -oE '^[0-9]+')
  if [ "$rc" -eq 0 ] && [ "${n:-0}" = "$2" ]; then echo 1; else echo 0; fi
}
job=$(score test_job.py "$EXPECTED_JOB"); rules=$(score test_rules.py "$EXPECTED_RULES")
echo "$job" > /logs/verifier/job.txt; echo "$rules" > /logs/verifier/rules.txt
echo "job=$job rules=$rules"
if [ "$job" = 1 ] && [ "$rules" = 1 ]; then echo 1 > /logs/verifier/reward.txt; exit 0; fi
echo 0 > /logs/verifier/reward.txt; exit 1
