# MLE-bench task family kit

The kit of the [MLE-bench task family plan](../../docs/plans/2026-11-15-mle-bench-family-plan.md) (roadmap Phase
5b, steps 10 to 12). The plan owns the rules (its decisions M1 to M10), the ledger and every result; this page
says how the kit is operated on this machine. Its commands are for this machine and are not copyable examples.

**Nothing paid is approved.** This line has no rule in `AGENTS.md` and no approval row. Nothing on this page
calls a model, a provider CLI or Kaggle: the qualification check below runs the harness with the `oracle` and
`nop` agents only.

This page begins with plan Task 7, the qualification check on containers. Later tasks add their sections.

## Files

| File | What it does |
| --- | --- |
| `family.json` | The thirteen candidates, the class limits, the agent's time limit, the verifier's limits, the canary |
| `wrap.py` | A prepared competition to the agent's and the verifier's build contexts and the attempt, answers and sample packages, images named by digest (Task 1) |
| `verifier/`, `agent/` | The verifier's entry point and its one call into the benchmark's grader; the agent-side format check (Task 2) |
| `withhold_check.py` | The withholding check on an image's exported file system (Task 3) |
| `make_criterion.py`, `criterion_fields.json`, `tranches/`, `manifests/`, `weights.json` | The configuration as data (Task 4) |
| `screen.py` | The wrapper around the reviewed launcher (Task 5) |
| `screen_readout.py` | The readout (Task 6) |
| `qualify.sh`, `qualify.py` | The qualification check of one competition on containers (Task 7; this page) |

## Setup

What the check needs on this machine, and what it makes. Everything it writes is under `~/mle-cache` (this line's
cache, ruling M-b); it only reads `~/lh-cache`.

- **Already in place** (the ladder's kit and the scout's fact-finding put them there): rootless Podman 4.9.3; the
  ladder's harness environment `~/lh-cache/hvenv` (Harbor 0.25.0, podman-compose 1.6.0); the benchmark's clone
  `~/lh-cache/mle/src` at commit `507f92e1` (`family.json`, `benchmark.commit`; the check refuses another);
  its pinned wheels `~/lh-cache/mle/wheels` (scout report A); the egress sidecar's images, which the ladder's oracle
  check pulled.
- **Made by `qualify.sh` on its first run** (each step is idempotent, and a run refuses before it builds anything
  when one cannot be made):

  ```
  mkdir -m 700 -p ~/mle-cache ~/mle-cache/recordings    # a directory of its own, never a link (plan M4)
  ln -s ~/lh-cache/hvenv ~/mle-cache/hvenv               # the harness environment, shared with the ladder
  ```

  and `~/mle-cache/logs/limits-compose.yaml` and `containers-override.conf`, the screen tranche's host-side files
  as its criterion holds them (`tranches/screen-cpu/ladder.json`, `harness.host_side`). A file that is there with
  other content is refused, not overwritten. `screen.py` refuses a launch while `~/mle-cache/recordings` is
  missing or a link.
- **The base image**, `python:3.11-slim`, is pulled once by digest
  (`docker.io/library/python@sha256:61e01f72…`, Python 3.11.18; `BASE` in `qualify.sh`). Nothing is pulled by tag.
- **The loopback registry** (plan M4), which names this line's images. `qualify.sh` pulls its image once by digest
  (`docker.io/library/registry@sha256:a3d8aaa6…`, distribution 2.8.3; `REGISTRY_IMAGE`), creates the container
  `mle-registry` on its first run and starts it at the beginning of every run, and stops it when the run ends. Its
  storage is `~/mle-cache/registry` (mode 700). By hand:

  ```
  podman start mle-registry      # listens on 127.0.0.1:5005 only (REGISTRY_PORT; the port must be free at creation)
  podman stop mle-registry
  ```

  The container runs in the host's network namespace (`--network host`) with `REGISTRY_HTTP_ADDR=127.0.0.1:5005`:
  it is on no container network, and the only address it answers on is the host's loopback, which a container
  cannot reach (shown by the `registry-reach` check below). It serves plain HTTP; the host's Podman reaches it with
  `--tls-verify=false`, which `qualify.sh` passes on its pushes and pulls.

  **Why a registry:** an image named `localhost/…` is removed by Harbor's teardown. `harbor trial regrade` (which the
  launcher runs without `keep_containers`) and any trial without it end in `compose down --rmi local`, and
  podman-compose 1.6.0 then force-removes every service image whose name starts with `localhost/` (`is_local` in
  `podman_compose.py`, called from `compose_down`). A name `localhost:5005/…` does not match, so the images stay
  in the store and no trial or regrade ever pulls them.

  **Never:** bind the registry to any address but `127.0.0.1`, publish its port (`-p`), attach it to a container
  network, or name the host or the port in an allowlist (the launcher refuses a host's address there anyway); the
  verifier images in it hold the answers and the grader. Never delete `~/mle-cache/registry` or the container while a
  recorded package names an image in it: the store's copy is what attempts run, and the registry's copy is the only
  way to restore it by its digest (`podman pull --tls-verify=false <reference>`; Harbor itself cannot pull from it,
  because the harness's Podman requires TLS). Never run the registry's garbage collection: it would drop a recorded
  image whose tag has moved to a later build.
- **Room:** the check refuses under 60 GB free on `/home` or 20 GB on `/`. The fixture's images take about 1 GB
  in the store, and the registry holds a second, compressed copy of each (185 MB for the fixture's five images).
  An image whose content does not compress, such as pretrained weights, costs about its own size again there.

## Running the qualification check

One competition per run, from the repository root, with a Python that has PyYAML (`PY`, default `python3`):

```
FIXTURE_CHECKS=1 experiments/mle_bench_tasks/qualify.sh tiny-tabular \
  tests/experiments/fixtures/mle_bench/tiny-tabular/competition tests/experiments/fixtures/mle_bench
```

For a real competition (plan Task 10) the second argument is the benchmark's competition directory and the third
the data directory the preparation wrote, and `FLOOR` gives the sample submission's score where the benchmark's
test lists one. `OUT` (default `~/mle-cache/qualify/<task name>`) must be empty or new; a run takes about
12 minutes for the fixture with its checks (about a minute a trial; the images build in a few minutes the
first time). Harbor runs one trial at a time, on the CPU set `8-31`.

What it does, in order:

1. Starts the loopback registry, then builds three images with no network: the verifier's base (the base image,
   the pinned wheels installed with no index, the benchmark's source under `/opt/mle-bench`), then `wrap.py`'s
   agent and verifier contexts. Each is pushed to the registry and pulled back from it by the digest the push
   reported, and is named `localhost:5005/mle-bench/<name>@sha256:<digest>`; the packages name both by that
   reference (plan M4). The withholding check and every trial run the image as pulled.
2. Runs `withhold_check.py` on the agent image's file system, exported from a container that is never started.
   A fail stops the run: the competition is dropped (plan M3).
3. Builds the four controls of M2 with the benchmark's own grader, in the verifier image with no network and
   outside Harbor: the answers with rows replaced by the sample's, in a seeded order, bisected to one row either
   side of the bronze line and of the median. Each control's expected class is written down
   (`controls/controls.json`) before it goes through the verifier.
4. Runs each leg through Harbor as an attempt's path runs it: the package copied with the allowlist overlay of the
   tranche's criterion (by `ladder.py`'s own `overlay`), the limits file and the relay's compose file, an empty
   environment, the CPU set, and `--ek keep_containers=true` as the launcher passes it; the check then removes
   the trial's containers and networks by name, as the launcher does. The answers and sample legs run the
   `oracle` agent, the untouched leg the `nop` agent; each twice. Each control runs once with the `oracle` agent.
   After each trial the two images must still be in the store, or the run stops.

   **Why `keep_containers`:** the launcher passes it, and the check runs trials as the launcher does. Without it
   Harbor's teardown runs `compose down --rmi local`; with the images in the registry's form that removes none of
   them (see the registry under Setup; the plan's ledger rows of 2026-11-26 carry both findings).
5. Prints the ten lines and exits 0 when all ten are ok, 1 otherwise (2: refused before anything was built).

### The ten lines

Each line is `<run>: ok|FAIL reward=… valid=… medal=… above_median=… score=… percentile=…`, from the reward file the
verifier wrote and Harbor read (`-` for a key the file does not hold), and after a FAIL the reason.

| Line | Is ok when |
| --- | --- |
| `answers 1`, `answers 2` | reward 1 with gold (medal 3) |
| `sample 1`, `sample 2` | reward 0, valid, with a score; equal to `FLOOR` when given |
| `untouched 1`, `untouched 2` | a written reward of 0 (a missing reward is a FAIL) |
| `control bronze-past`, `bronze-short`, `median-past`, `median-short` | the reward and the above-median flag written down for it, valid, the same score as the grader gave outside Harbor, and the percentiles of every scored run in the order of their scores |

On every line the second run's score must equal the first's, and the reward file must hold exactly the keys this
check recorded on 2026-11-26 (`qualify.py`, `SCORED_KEYS` and `UNSCORED_KEYS`): a change to the verifier's output
fails every line until the keys are recorded again. A control line also shows the grader's score outside Harbor
(`host_score`) and the rows replaced. A line that cannot be straddled (a metric too coarse) is `not built` and
FAIL; it qualifies only on a coordinator's ruling (plan M2).

### The fixture's eight checks (`FIXTURE_CHECKS=1`)

After the ten lines, one `check <name>: ok|FAIL …` line each (plan Task 7; the last two added on 2026-11-26 with
the registry form):

| Check | Is ok when |
| --- | --- |
| `digest-start` | every leg's containers ran the two images the packages name (their image ids, recorded in `ran.txt` before the containers are removed), every leg got a reward, both images are still in the store, and the registry's log shows no manifest or blob read after the images were pulled back: no trial pulled |
| `tag-refused` | `wrap.py packages` with the agent image's tag in place of its digest exits 2 with `unpinned_image` and writes nothing |
| `rebuilt-image` | after the agent image is rebuilt under the same name with the answers planted in `/home/data/` (and pushed under the same tag), the tag names the new image, and the package's trial does not run on it. In the registry form the package's reference by digest still names the original, so the trial starts the original and sees no planted file. A trial that did not start because the reference no longer resolved (what the `localhost/` form gave) would also pass |
| `withholding` | the check passed on the real agent image and names its digest, and fails on the rebuilt one with the planted file as a `private_hash` finding |
| `symlink` | a submission that is a symbolic link to the answers' path inside the verifier earns reward 0, not valid. The record does not say whether Harbor's upload dropped the link or the verifier refused it; either gives this outcome |
| `relay` | a probe verifier image (the verifier image with another `test.sh`) cannot resolve `relay`, while the agent's container of the same trial can |
| `regrade` | the `answers 1` trial regraded with `harbor trial regrade` exactly as `ladder._regrade_once` runs it (its arguments, its environment, no `keep_containers`) earns reward 1; then a further trial of the same package earns reward 1 on the same image ids; both images are still in the store and the registry served no read in between: no rebuild, no pull, no repair |
| `registry-reach` | in the relay probe's trial, the agent's container, under the allowlist, tried to read the verifier image's manifest from the registry at every address of the host it might use (`127.0.0.1`, `localhost`, `host.containers.internal`, `host.docker.internal`, `10.0.2.2`, its default gateway and the host's own addresses), each plainly and with an allowlisted `Host` header; no request got any answer, the registry logged no request during that trial, and the same probe from the host read the manifest (status 200) |

The probe images (the planted image and the relay probe) are removed at the end; the competition's three images
are kept, because the tranche's `tasks.json` names them by digest. To remove the fixture's after a check (the
registry keeps its copies until `~/mle-cache/registry` is removed with the registry stopped):

```
podman rmi localhost:5005/mle-bench/tiny-tabular-agent:qualify localhost:5005/mle-bench/tiny-tabular-verifier:qualify \
  localhost:5005/mle-bench/verifier-base:qualify
```

### Outputs

Under `OUT`: `qualify.log` (every step, the harness's exit codes, the load at each start), `images.txt` (each
image's reference and size), `contexts.json` and `packages.json` (`wrap.py`'s records), `withholding.json`,
`controls/`, `outcomes.json` (the rewards of every trial by label), `jobs/<label>/` (Harbor's trial directories),
`run/<label>/` (the overlaid package each trial ran), `ran.txt` (each trial's containers and their image ids),
`regrade/` (the regrade's record) and `registry-agent.json`, `registry-host.json` (the two probes' requests).

## Tests

No container, network or provider; the grader is a stand-in with the fixture's grade function:

```
pytest -q -n 4 tests/experiments/test_mle_bench_qualify.py
```
