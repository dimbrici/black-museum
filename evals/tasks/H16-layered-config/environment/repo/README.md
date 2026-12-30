# layercfg

A small layered configuration loader (standard library only).

## Layers, lowest first

1. schema defaults
2. config files (JSON objects), in the order they are given
3. environment variables starting with the prefix (default `APP_`)
4. explicit `overrides` passed to the `Loader`

A higher layer wins.

## Merge rules

- Objects merge key by key, recursively.
- A list **replaces** the lower list. A key written with a trailing `+`
  (`"plugins+": ["extra"]`) **appends** to the lower list instead.
- `null` **unsets**: everything lower layers gave that key (or that section) is
  dropped and it is back at its schema default (absent if it has none).
- Empty values (`""`, `[]`, `{}`, `0`, `false`) are real values. They are not
  the same as unset.

## Environment variables

`APP_DB__PORT=6000` sets `db.port`. Text is converted to the type the schema
declares. A variable that is not set contributes nothing; a variable set to the
empty string is a real value (`""` for text, `[]` for lists).

## Renamed keys

Old key names listed in `layercfg/migrate.py` are still accepted, in every
layer that comes from a file or from overrides.

## Errors

All errors derive from `ConfigError`: see `layercfg/errors.py`.

## Caching

One `ConfigCache` may be shared by any number of loaders. Loaders that could
produce different results never share an entry, and an entry is rebuilt when
one of its inputs changes.
