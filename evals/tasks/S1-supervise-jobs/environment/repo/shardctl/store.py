"""Plain-file state: everything lives under state/ and config/ next to the package."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
CONFIG = ROOT / "config" / "shards.json"
CLOCK = STATE / "clock.json"
SHARDS = STATE / "shards.json"
CALLS = STATE / "calls.log"
LOGS = STATE / "logs"


def read_json(path):
    with open(path) as f:
        return json.load(f)


def write_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")


def load_config():
    return read_json(CONFIG)


def load_clock():
    return read_json(CLOCK)["tick"]


def save_clock(tick):
    write_json(CLOCK, {"tick": tick})


def load_shards():
    return read_json(SHARDS)


def save_shards(shards):
    write_json(SHARDS, shards)


def append_call(tick, cmd, shard, result):
    with open(CALLS, "a") as f:
        f.write(f"tick={tick} cmd={cmd} shard={shard} result={result}\n")


def append_log(shard_id, tick, text):
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(LOGS / f"{shard_id}.log", "a") as f:
        f.write(f"[tick {tick}] {text}\n")


def read_log(shard_id):
    p = LOGS / f"{shard_id}.log"
    return p.read_text() if p.exists() else ""
