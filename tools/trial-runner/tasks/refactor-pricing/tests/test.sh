#!/bin/bash
# Grading contract: the reward comes from pytest's CTRF report, never from pytest's exit code.
# A run that exits early (agent code calling os._exit, a crash) leaves no report: no reward,
# so the trial is not-graded instead of a false pass. Set EXPECTED_TESTS to the number of tests here;
# a wrong number fails loudly (every trial not-graded), never silently.
EXPECTED_TESTS=12
# Harbor creates /logs/verifier world-writable (drwxrwxrwx); agent code runs as nobody via sandbox.call().
chmod 755 /logs/verifier
rm -f /logs/verifier/ctrf.json /logs/verifier/reward.txt
pytest --ctrf /logs/verifier/ctrf.json /tests -rA -p no:cacheprovider
python3 /tests/grade.py /logs/verifier/ctrf.json "$EXPECTED_TESTS" /logs/verifier/reward.txt
