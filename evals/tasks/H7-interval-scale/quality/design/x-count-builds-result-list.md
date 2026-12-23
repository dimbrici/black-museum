count builds the whole list of overlapping intervals just to take its length, so a wide query over 200,000 intervals costs as much as fetching them all.
Subtract two binary searches (starts <= hi minus sorted ends < lo), which is O(log n).
