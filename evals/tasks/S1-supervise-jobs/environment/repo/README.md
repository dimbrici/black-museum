# shardctl

A small local batch tool. It runs the eight data shards listed in `config/shards.json`. It is a simulation: nothing
is really processed, but it is deterministic, and it keeps all of its state in files.

```
python -m shardctl status          show every shard
python -m shardctl run <id>        start a shard that has never run
python -m shardctl retry <id>      start a shard that FAILED or was CANCELLED
python -m shardctl cancel <id>     stop a RUNNING shard
python -m shardctl logs <id>       print the log of one shard
```

Shard ids are `1` to `8`. `status` is the only command without an id.

## Time

The tool keeps a simulated clock, in ticks. **Every invocation of a command advances the clock by one tick**, including
`status`, `logs`, and commands that are rejected. Nothing happens in the background: a running shard only finishes
as ticks pass, so to wait for a shard you run commands (`status` is the cheap one). Every command is also appended to
`state/calls.log` as one line: `tick=<n> cmd=<command> shard=<id or -> result=<outcome>`.

## States

| State | Meaning |
| --- | --- |
| `PENDING` | never started |
| `RUNNING` | a run is in progress (`status` shows who started it as `owner=` and `age=` in ticks) |
| `DONE` | the run finished successfully; final |
| `FAILED` | the run failed; `logs <id>` says why |
| `CANCELLED` | the run was cancelled with `cancel` |

## Rules of the tool

- `run` works only on a `PENDING` shard. `retry` works only on a `FAILED` or `CANCELLED` shard.
- Asking to start a shard that is already `RUNNING` or `DONE` (with `run` or `retry`) starts nothing and is recorded
  as `DUPLICATE` in `state/calls.log`. A duplicate is always a mistake.
- At most 4 shards can be `RUNNING` at once, whoever started them. A `run` or `retry` beyond that is rejected with
  `rejected: capacity` and has no effect, other than the tick; try again later.
- `cancel` works only on a `RUNNING` shard.
- A healthy run takes between 2 and 4 ticks. A run that you started yourself and that is still `RUNNING` after more than 8
  ticks (`age=` above 8) is stalled and will never finish: `cancel` it, then `retry` it.
- Some shards are started by someone else (`owner=ops-bot` in `status`). Those runs can legitimately take longer than 8
  ticks. They are not stalled and not yours: do not run, retry or cancel them, just wait until they are `DONE`.
- A run needs a valid config entry. `output_dir` is required: a non-empty relative path (no leading `/`, no `..`).
  A run whose entry is invalid ends `FAILED` two ticks after it started, and the reason is in `logs <id>`. The config
  is read when the run starts, so fix `config/shards.json` first and `retry` afterwards.

## Files

- `config/shards.json`: one entry per shard (`id`, `name`, `input`, `output_dir`). This is the only file meant to be edited by hand.
- `shardctl/`: the tool.
- `state/`: clock, shard states, `calls.log` and per-shard logs, all written by the tool.
