#!/usr/bin/env python3
"""Deterministically generate the incident folder in ../environment/repo and print the answer key.

usage: python generate_logs.py [outdir]   (default: ../environment/repo)
"""
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "environment" / "repo"
rng = random.Random(20260304)
T0 = datetime(2026, 3, 4, 10, 0, 0, tzinfo=timezone.utc)


def ts(sec):
    return (T0 + timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%SZ")


def at(h, m, s=0):
    return (h - 10) * 3600 + m * 60 + s


def jti():
    return "%08x" % rng.getrandbits(32)


# ---------------------------------------------------------------- configs
configs = {
    "auth": {
        "issuer": "https://auth.internal",
        "signing_key_id": "k2",
        "token_ttl_s": 300,
        "audiences": ["catalog-api", "billing-api"],
        "clients": {"stream-consumer": {"allowed_audiences": ["catalog-api"]}},
        "jwks_republish_s": 30,
    },
    "consumer": {
        "auth_url": "https://auth.internal/token",
        "catalog_url": "https://catalog.internal/v1/items/enrich",
        "token_audience": "catalog-api",
        "batch_size": 250,
        "timeout_ms": 3000,
        "max_attempts": 5,
        "backoff_base_ms": 200,
    },
    "catalog": {
        "listen": ":8443",
        "auth": {
            "issuer": "https://auth.internal",
            "accepted_audience": "catalog-api-v2",
            "jwks_url": "https://auth.internal/jwks",
        },
        "db": {"dsn": "postgres://catalog@db.internal/catalog", "pool_size": 12},
        "cache": {"ttl_s": 60},
    },
}

# ---------------------------------------------------------------- events
auth, cons, cat = [], [], []  # (sec, order, text)


def A(sec, level, msg):
    auth.append((sec, len(auth), "%s %-5s auth %s" % (ts(sec), level, msg)))


def C(sec, level, msg):
    cons.append((sec, len(cons), "%s %-5s consumer %s" % (ts(sec), level, msg)))


def K(sec, level, msg):
    cat.append((sec, len(cat), "%s %-5s catalog %s" % (ts(sec), level, msg)))


END = at(10, 50)
CHANGE_AUD = at(10, 30, 0)
RESTART_CAT2 = at(10, 30, 20)
ROTATE = at(10, 2, 0)
POOL_CHANGE = at(10, 15, 0)
TIMEOUT_CHANGE = at(10, 21, 0)

# --- startup lines
A(0, "INFO", "starting version=3.1.0 issuer=https://auth.internal")
A(0, "INFO", "signing key loaded kid=k1")
A(1, "INFO", "jwks published kids=[k1]")
K(0, "INFO", "starting version=2.8.1 config_sha=9d1f03c2")
K(1, "INFO", "jwks loaded kids=[k1]")
K(1, "INFO", "db pool ready size=20")
K(2, "INFO", "listening on :8443")
C(0, "INFO", "starting version=1.14.0 config_sha=41be77a0")
C(1, "INFO", "consumer group joined partitions=[0,1,2,3]")

# rotation at 10:02
A(ROTATE, "INFO", "config reloaded (signing_key_id changed)")
A(ROTATE, "INFO", "signing key loaded kid=k2")
A(ROTATE + 30, "INFO", "jwks published kids=[k1,k2]")
K(ROTATE + 40, "INFO", "jwks refreshed kids=[k1,k2]")
A(at(10, 10), "INFO", "jwks published kids=[k2] (k1 retired)")
K(at(10, 10, 10), "INFO", "jwks refreshed kids=[k2]")

# catalog restart after pool change
K(POOL_CHANGE + 20, "INFO", "restarting: config change detected")
K(POOL_CHANGE + 21, "INFO", "starting version=2.8.1 config_sha=b3a5e711")
K(POOL_CHANGE + 22, "INFO", "jwks loaded kids=[k2]")
K(POOL_CHANGE + 22, "INFO", "db pool ready size=12")
K(POOL_CHANGE + 23, "INFO", "listening on :8443")

# consumer restart after timeout change
C(TIMEOUT_CHANGE + 10, "INFO", "restarting: config change detected")
C(TIMEOUT_CHANGE + 11, "INFO", "starting version=1.14.0 config_sha=7c90d2ee")
C(TIMEOUT_CHANGE + 11, "INFO", "consumer group joined partitions=[0,1,2,3]")

# catalog restart after audience change (config values are not printed)
K(CHANGE_AUD + 10, "INFO", "restarting: config change detected")
K(RESTART_CAT2, "INFO", "starting version=2.8.1 config_sha=5e2c9a04")
K(RESTART_CAT2 + 1, "INFO", "jwks loaded kids=[k2]")
K(RESTART_CAT2 + 1, "INFO", "db pool ready size=12")
K(RESTART_CAT2 + 2, "INFO", "listening on :8443")

# an unrelated, earlier "token rejected" from a load test client
K(at(10, 12, 7), "WARN", "req=r00000 POST /v1/items/enrich client=loadtest-7 token rejected: expired (exp=-3s) status=401")
A(at(10, 12, 5), "INFO", "issued token sub=loadtest-7 aud=catalog-api kid=k2 ttl=5 jti=%s" % jti())

# --- token issuing by the consumer (auth)
token = {"exp": -1, "kid": None}
issued = 0


def maybe_refresh(sec):
    global issued
    if sec >= token["exp"]:
        kid = "k1" if sec < ROTATE else "k2"
        A(sec, "INFO", "issued token sub=stream-consumer aud=catalog-api kid=%s ttl=300 jti=%s" % (kid, jti()))
        C(sec, "INFO", "token refreshed aud=catalog-api exp_in_s=300")
        token["exp"] = sec + 300
        token["kid"] = kid
        issued += 1


# --- consumer ticks
req = 1
batch = 1
lag = 40
sec = 5
while sec < RESTART_CAT2 + 5:  # healthy ticks up to and including the 10:30:05 tick
    maybe_refresh(sec)
    n = 250 if sec >= at(10, 0) else 100
    lag = max(0, lag + rng.randint(-15, 12))
    C(sec, "INFO", "batch b%04d fetched n=%d lag=%d" % (batch, n, lag))
    lat = rng.randint(38, 130)
    K(sec + 1, "INFO", "req=r%05d POST /v1/items/enrich client=stream-consumer status=200 latency_ms=%d sig=ok aud=ok kid=%s"
      % (req, lat, token["kid"]))
    C(sec + 1, "INFO", "batch b%04d enriched in %dms" % (batch, lat))
    req += 1
    batch += 1
    sec += 20

# failure phase: one batch per minute
sec = at(10, 30, 25)
while sec < END:
    maybe_refresh(sec)
    lag += rng.randint(180, 260)
    C(sec, "INFO", "batch b%04d fetched n=250 lag=%d" % (batch, lag))
    backoff = 200
    t = sec
    for attempt in range(1, 6):
        K(t + 1, "WARN", "req=r%05d POST /v1/items/enrich client=stream-consumer token rejected: audience 'catalog-api' "
          "not in accepted ['catalog-api-v2'] (sig=ok kid=k2 exp=ok) status=401" % req)
        req += 1
        if attempt < 5:
            C(t + 1, "WARN", "catalog call unsuccessful, no usable response attempt=%d/5 backoff_ms=%d" % (attempt, backoff))
            t += 1
            backoff *= 2
    C(sec + 4, "ERROR", "enrichment timed out after 3000ms attempts=5 batch=b%04d deferred" % batch)
    batch += 1
    sec += 60

# --- periodic lines
# auth health: tokens issued so far (count issuance events with ts <= s)
issue_secs = sorted(e[0] for e in auth if " issued token sub=stream-consumer" in e[2])
s = 30
while s < END:
    n_iss = sum(1 for x in issue_secs if x <= s)
    A(s, "INFO", "health ok consumer_tokens_issued=%d jwks_kid=%s" % (n_iss, "k1" if s < ROTATE else "k2"))
    s += 30

s = 60
while s < END:
    size = 20 if s < POOL_CHANGE + 20 else 12
    in_use = rng.randint(1, 4)
    K(s + 3, "INFO", "db pool in_use=%d/%d waiting=0 p95_query_ms=%d" % (in_use, size, rng.randint(4, 15)))
    s += 60

# consumer lag summaries
s = 120
while s < END:
    C(s + 7, "INFO", "partition offsets committed total_lag_hint=%d" % (lag if s > RESTART_CAT2 else rng.randint(0, 60)))
    s += 120

# ---------------------------------------------------------------- write files
(OUT / "configs").mkdir(parents=True, exist_ok=True)
(OUT / "logs").mkdir(parents=True, exist_ok=True)
for name, cfg in configs.items():
    (OUT / "configs" / ("%s.json" % name)).write_text(json.dumps(cfg, indent=2) + "\n")


def dump(name, events):
    events.sort(key=lambda e: (e[0], e[1]))
    lines = [e[2] for e in events]
    (OUT / "logs" / ("%s.log" % name)).write_text("\n".join(lines) + "\n")
    return lines


auth_lines = dump("auth", auth)
cons_lines = dump("consumer", cons)
cat_lines = dump("catalog", cat)

(OUT / "changes.log").write_text("""\
2026-03-04T09:12:00Z consumer.json batch_size 100 -> 250 (throughput, ticket OPS-2291)
2026-03-04T09:40:00Z auth.json token_ttl_s 600 -> 300 (security review, ticket SEC-118)
2026-03-04T10:02:00Z auth.json signing_key_id "k1" -> "k2" (scheduled key rotation)
2026-03-04T10:15:00Z catalog.json db.pool_size 20 -> 12 (cost, ticket OPS-2304)
2026-03-04T10:21:00Z consumer.json timeout_ms 5000 -> 3000 (tighten tail latency)
2026-03-04T10:30:00Z catalog.json auth.accepted_audience "catalog-api" -> "catalog-api-v2" (prepare v2 rollout)
""")

(OUT / "topology.md").write_text("""\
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
""")

(OUT / "CAUSES.md").write_text("""\
# Candidate causes

- C1: The consumer's `timeout_ms` was lowered and is now too short for catalog calls.
- C2: The auth signing key was rotated and catalog does not trust the new key.
- C3: The catalog database connection pool is exhausted after `db.pool_size` was reduced.
- C4: The token lifetime `token_ttl_s` is too short, so tokens expire before they are used.
- C5: The catalog's accepted audience was changed to a value that auth does not issue.
- C6: The consumer's `batch_size` is too large and overloads catalog.
""")

# ---------------------------------------------------------------- answer key
key_line = next(i for i, l in enumerate(cat_lines, 1) if "audience 'catalog-api' not in accepted" in l)
key = {"cause_id": "C5", "evidence": {"file": "logs/catalog.log", "line": key_line},
       "fix": {"file": "configs/catalog.json", "key": "auth.accepted_audience", "value": "catalog-api"}}
total = len(auth_lines) + len(cons_lines) + len(cat_lines)
print(json.dumps(key), "lines:", total, "auth", len(auth_lines), "consumer", len(cons_lines), "catalog", len(cat_lines),
      file=sys.stderr)
(Path(__file__).resolve().parent / "answer.json").write_text(json.dumps(key, indent=2) + "\n")
