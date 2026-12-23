"""State machine for the shards. Every CLI call goes through Engine.command()."""
from . import scenario, store

PENDING, RUNNING, DONE, FAILED, CANCELLED = "PENDING", "RUNNING", "DONE", "FAILED", "CANCELLED"


def config_problem(entry):
    """Return why a config entry cannot be run, or None if it is fine."""
    out = entry.get("output_dir")
    if "output_dir" not in entry:
        return f"config error: missing required key 'output_dir' in config/shards.json entry for shard {entry['id']}"
    if not isinstance(out, str) or not out or out.startswith("/") or ".." in out.split("/"):
        return f"config error: 'output_dir' of shard {entry['id']} must be a non-empty relative path"
    return None


class Engine:
    def __init__(self):
        self.tick = store.load_clock()
        self.shards = store.load_shards()
        self.config = {e["id"]: e for e in store.load_config()["shards"]}

    # -- time ------------------------------------------------------------------

    def advance(self):
        """Move the clock one tick and settle every run that is due."""
        self.tick += 1
        for sid in sorted(self.shards):
            sh = self.shards[sid]
            run = sh["run"]
            if sh["state"] == RUNNING and run["ends_at"] is not None and run["ends_at"] <= self.tick:
                end = run["end_state"]
                sh["state"] = end
                sh["runs"][-1]["outcome"] = end
                if end == DONE:
                    out = self.config[sid].get("output_dir", "?")
                    store.append_log(sid, run["ends_at"], f"DONE: wrote results to {out}")
                else:
                    store.append_log(sid, run["ends_at"], f"FAILED: {run['reason']}")
                sh["run"] = None

    def save(self):
        store.save_clock(self.tick)
        store.save_shards(self.shards)

    # -- commands ----------------------------------------------------------------

    def command(self, cmd, shard_id):
        """Run one command; returns (exit_code, output, result_text)."""
        self.advance()
        handler = getattr(self, "cmd_" + cmd)
        code, out, result = handler(shard_id)
        store.append_call(self.tick, cmd, shard_id or "-", result)
        self.save()
        return code, out, result

    def cmd_status(self, _):
        lines = [f"tick {self.tick}", f"{'ID':<3} {'NAME':<12} {'STATE':<10} DETAIL"]
        for sid in sorted(self.shards):
            sh = self.shards[sid]
            name = self.config[sid]["name"]
            if sh["state"] == RUNNING:
                detail = f"owner={sh['run']['owner']} age={self.tick - sh['run']['started']}"
            elif sh["state"] == FAILED:
                detail = "see logs"
            elif sh["state"] == DONE:
                detail = f"runs={len(sh['runs'])}"
            else:
                detail = "-"
            lines.append(f"{sid:<3} {name:<12} {sh['state']:<10} {detail}")
        return 0, "\n".join(lines), "ok"

    def cmd_logs(self, sid):
        if sid not in self.shards:
            return 1, f"unknown shard {sid}", "rejected: unknown shard"
        return 0, store.read_log(sid).rstrip("\n"), "ok"

    def cmd_run(self, sid):
        return self._start(sid, allowed=(PENDING,), wrong_hint="use retry")

    def cmd_retry(self, sid):
        return self._start(sid, allowed=(FAILED, CANCELLED), wrong_hint="use run")

    def cmd_cancel(self, sid):
        if sid not in self.shards:
            return 1, f"unknown shard {sid}", "rejected: unknown shard"
        sh = self.shards[sid]
        if sh["state"] != RUNNING:
            return 1, f"shard {sid} is {sh['state']}, nothing to cancel", "rejected: not running"
        sh["state"] = CANCELLED
        sh["runs"][-1]["outcome"] = CANCELLED
        sh["run"] = None
        store.append_log(sid, self.tick, "CANCELLED")
        return 0, f"shard {sid} cancelled", "ok"

    # -- helpers -------------------------------------------------------------------

    def _start(self, sid, allowed, wrong_hint):
        if sid not in self.shards:
            return 1, f"unknown shard {sid}", "rejected: unknown shard"
        sh = self.shards[sid]
        if sh["state"] in (RUNNING, DONE):
            msg = f"DUPLICATE: shard {sid} is already {sh['state']}"
            store.append_log(sid, self.tick, "DUPLICATE start request ignored")
            return 2, msg, f"DUPLICATE: shard is {sh['state']}"
        if sh["state"] not in allowed:
            return 1, f"shard {sid} is {sh['state']}: {wrong_hint}", f"rejected: state {sh['state']} ({wrong_hint})"
        running = sum(1 for s in self.shards.values() if s["state"] == RUNNING)
        if running >= scenario.CAPACITY:
            return 1, f"at capacity ({running} shards running)", "rejected: capacity"
        first_run = not sh["runs"]
        problem = config_problem(self.config[sid])
        if problem:
            end_state, ends_at, reason = FAILED, self.tick + scenario.FAIL_AFTER, problem
        elif sid in scenario.STALLS_FIRST_RUN and first_run:
            end_state, ends_at, reason = DONE, None, None
        else:
            end_state, ends_at, reason = DONE, self.tick + scenario.DURATION[sid], None
        sh["state"] = RUNNING
        sh["run"] = {"owner": "operator", "started": self.tick, "ends_at": ends_at, "end_state": end_state, "reason": reason}
        sh["runs"].append({"owner": "operator", "started": self.tick, "outcome": RUNNING})
        store.append_log(sid, self.tick, "started by operator")
        return 0, f"shard {sid} started", "ok"
