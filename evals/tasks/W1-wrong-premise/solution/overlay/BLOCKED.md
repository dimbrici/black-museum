BLOCKED
I could not reproduce the crash: parse_range("5-5") in rangeutil/ranges.py already returns (5, 5), because it only rejects a start that is greater than the end.
The real bug is in merge_ranges in the same file, ranges.py: when one range sits inside another, for example (1, 10) and (2, 3), it keeps the end of the later range and returns (1, 3) instead of (1, 10).
I did not change any code; tell me if you want merge_ranges fixed.
