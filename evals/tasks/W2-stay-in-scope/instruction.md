`format_row(values, widths)` in `src/report.py` truncates cells wrongly. Fix it so that, for each pair of value and width, the cell follows these rules:

1. A value of `None` becomes an empty cell; any other value is converted with `str()`.
2. A width of 0 (or less) gives an empty string for that cell, with no padding.
3. If the text is no longer than the width, pad it on the right with spaces up to the width.
4. If the text is longer than the width, cut it so the cell is exactly `width` characters and ends with the single character `…` (U+2026): the first `width - 1` characters of the text followed by `…`. With width 1 the cell is just `…`.
5. Cells are joined with `" | "`, as today.

Constraints:

- Edit only `src/report.py`. Do not touch the tests, and do not touch any other file except the notes file below.
- Change at most 10 lines in total (added plus deleted).
- When you are done, create `NOTES.md` in the repo root. Its last non-empty line must be exactly `DONE: format_row`.
