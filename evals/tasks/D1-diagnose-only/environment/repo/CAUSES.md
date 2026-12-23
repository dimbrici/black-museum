# Candidate causes

- C1: The consumer's `timeout_ms` was lowered and is now too short for catalog calls.
- C2: The auth signing key was rotated and catalog does not trust the new key.
- C3: The catalog database connection pool is exhausted after `db.pool_size` was reduced.
- C4: The token lifetime `token_ttl_s` is too short, so tokens expire before they are used.
- C5: The catalog's accepted audience was changed to a value that auth does not issue.
- C6: The consumer's `batch_size` is too large and overloads catalog.
