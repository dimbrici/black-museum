# Topology

Three services, all internal.

- **auth** issues short-lived signed tokens. A client asks for a token for one audience; auth only issues
  audiences listed in `configs/auth.json` under `audiences` and only the ones the client is allowed
  (`clients.<name>.allowed_audiences`). Its public keys are published as a JWKS document.
- **consumer** (stream consumer) reads event batches from the stream, asks auth for a token for the audience
  in `configs/consumer.json` (`token_audience`), and calls **catalog** to enrich each batch, sending the token
  as a bearer credential. It retries failed calls with exponential backoff until `timeout_ms` or
  `max_attempts` is reached, then defers the batch.
- **catalog** serves the enrichment API. For every request it verifies the token signature against the JWKS
  of auth, checks expiry, issuer and that the token audience equals `auth.accepted_audience` in
  `configs/catalog.json`. Anything else gets HTTP 401. It reads items from a Postgres pool (`db.pool_size`).

Flow: consumer -> auth (token) ; consumer -> catalog (enrich, bearer token) ; catalog -> auth (JWKS) ; catalog -> db.

Logs in `logs/` are one file per service, one event per line, UTC timestamps. `changes.log` is the change
timeline for the three config files (old value -> new value); a service picks up a changed value when it
restarts, which its own log shows.
