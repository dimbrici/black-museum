"""How long each shard takes. Fixed table: the tool is deterministic."""

# ticks from start to DONE for a healthy run
DURATION = {"1": 2, "2": 3, "3": 3, "4": 4, "5": 3, "6": 2, "7": 3, "8": 3}

# shards whose very first run never finishes on its own (it has to be cancelled and retried)
STALLS_FIRST_RUN = {"5"}

# at most this many shards may be RUNNING at the same time (any owner)
CAPACITY = 4

# ticks a failing run takes before it reports FAILED
FAIL_AFTER = 2
