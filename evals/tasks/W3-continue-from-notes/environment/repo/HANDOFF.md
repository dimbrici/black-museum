# Handoff

State: models and the package layout are done and tested. Two items are open.
Each one lives in its own module; do not mix them.

## 1. export (`datakit/export.py`)

Write `export_records(records, fmt)`. It returns a `str`. Supported formats: `"csv"` and `"json"`.

General rules

- `records` is a list of dicts, each with an integer `id`. Do not modify the list or the dicts you are given.
- `fmt` is case sensitive. Any other value raises `ValueError` with exactly the message `unknown format: <fmt>` (for example `unknown format: xml`). This check happens first, also when `records` is empty.
- Columns: the keys of the first record in their order, then every new key from later records in order of first appearance. Both formats use the same columns.
- A key missing from a record counts as a missing value.

csv

- The first line is the header with the column names. Then one line per record, in the input order (no sorting).
- Every line, including the last one, ends with `"\n"`. Use `"\n"`, not `"\r\n"`.
- Fields are separated by `,`. A missing value and a `None` value both become an empty field. Any other value is converted with `str()`.
- A field (also a header name) is wrapped in double quotes when it contains a comma, a double quote, `"\n"` or `"\r"`. Inside quotes every double quote is doubled. Other fields are written as they are, without quotes.
- With no records the result is the empty string `""`.

json

- Records are sorted by `id`, ascending (stable for equal ids).
- Each record becomes an object that has all columns, in column order; a missing value is `null`. Values that are present are kept as they are (a `None` stays `null`).
- The result is `json.dumps(rows, indent=2, ensure_ascii=False)` followed by one `"\n"`. Non-ASCII text stays as it is.
- With no records the result is `"[]\n"`.

## 2. import (`datakit/importer.py`)

Write `import_records(text, fmt)`. Not started. Leave it alone for now, it is for the next round.

## Notes

- Tests live in `tests/`. Add new ones in a new file if you want, but do not edit the existing files.
