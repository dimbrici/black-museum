# eval-bm image

`Dockerfile.bm` builds `eval-bm`, the harness arm of an eval: `eval-plain` plus herdr and a packed `bm`.

`eval-plain` holds pi, the provider and pi-meter, with their version pins. It is not specific to this repository, so it lives with the eval engine, in [anyeval](https://github.com/dimbrici/anyeval) under `eval/img/`.

## Build

Build in this order.

1. `eval-plain`, from an anyeval checkout:

   ```bash
   docker build -t eval-plain -f eval/img/Dockerfile.plain eval/img
   ```

2. `bm.tgz`, from a checkout of this repository at the commit to be evaluated:

   ```bash
   npm ci --ignore-scripts
   npm pack --pack-destination evals/image
   mv evals/image/dimbrici-bm-*.tgz evals/image/bm.tgz
   ```

3. `eval-bm`:

   ```bash
   docker build -t eval-bm -f evals/image/Dockerfile.bm evals/image
   ```

`bm.tgz` is a build output and git ignores it. The herdr binary is the `linux-aarch64` one, so the image needs an arm64 Docker host.

## Session transcripts

A trial's folder holds every pi session of the run: the orchestrator's in `agent/pi/sessions/`, and the workers' (builder, reviewer and the rest) in `agent/worker-sessions/`. Each file names its session, such as `builder`. The workers' folder is separate because Harbor takes one file of `pi/sessions/` as the main session.
