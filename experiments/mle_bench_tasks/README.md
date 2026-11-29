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
| `rehearse.sh`, `rehearse.py` | The zero-spend rehearsal of the screen on containers (Task 9; this page) |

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
- **The images' name: `mle-bench.invalid/<name>@sha256:<digest>`** (`IMG` in `qualify.sh`; plan M4's first form:
  a local image by its store digest, never pulled). Harbor's `DockerEnvironment.stop` runs
  `compose down --rmi local --volumes --remove-orphans` whenever a trial runs without `keep_containers`, and
  `harbor trial regrade`, which the launcher runs, always does. podman-compose 1.6.0's `compose_down` then
  force-removes every service image that `is_local()` matches: a name starting with `localhost/`. On 2026-11-26 that
  deleted the verifier image at the first regrade. A `mle-bench.invalid/` name does not match, and `.invalid` never
  resolves, so a reference missing from the store fails at once with no pull. `wrap.py packages` and `screen.py`
  refuse a `localhost/…` image (`removed_by_teardown`).

  This holds for this machine's versions (Harbor 0.25.0, podman-compose 1.6.0, Podman 4.9.3) and is rechecked by the
  `regrade` fixture check. With `--remove-orphans`, the images of a project's leftover containers are removed
  whatever their names; no run has shown that, and only reloading each image from an archive before an attempt
  would cover it. A removed image is restored only by rebuilding, and builds are not reproducible by digest: a
  rebuild needs a new withholding check and a new package. Never rebuild under a name a recorded package uses.
- **Room:** the check refuses under 60 GB free on `/home` or 20 GB on `/`. The fixture's images take about 1 GB.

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

1. Builds three images with no network: the verifier's base (the base image, the pinned wheels installed with no
   index, the benchmark's source under `/opt/mle-bench`), then `wrap.py`'s agent and verifier contexts. Each is
   named `mle-bench.invalid/<name>@sha256:<digest>`, the digest Podman's store reports for it, and the packages name
   both by that reference.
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
   Harbor's teardown runs `compose down --rmi local`, which removes none of these images (see the images' name under
   Setup; the plan's ledger rows of 2026-11-26).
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

### The fixture's seven checks (`FIXTURE_CHECKS=1`)

After the ten lines, one `check <name>: ok|FAIL …` line each (plan Task 7; `regrade` added on 2026-11-26):

| Check | Is ok when |
| --- | --- |
| `digest-start` | every leg's containers ran the two images the packages name (their image ids, recorded in `ran.txt` before the containers are removed), every leg got a reward, both images are still in the store, and `podman pull` of either reference fails (`mle-bench.invalid` does not resolve), so no trial pulled them |
| `tag-refused` | `wrap.py packages` with the agent image's tag in place of its digest exits 2 with `unpinned_image` and writes nothing |
| `rebuilt-image` | after the agent image is rebuilt under the same name with the answers planted in `/home/data/`, the tag names the new digest, and the package's trial does not run on it. The rebuild takes the name off the original image, so `<name>@<original digest>` no longer resolves in the store, Podman tries a pull, and the pull fails: the trial does not start. A trial that did start and saw no planted file would also pass |
| `withholding` | the check passed on the real agent image and names its digest, and fails on the rebuilt one with the planted file as a `private_hash` finding |
| `symlink` | a submission that is a symbolic link to the answers' path inside the verifier earns reward 0, not valid. The record does not say whether Harbor's upload dropped the link or the verifier refused it; either gives this outcome |
| `relay` | a probe verifier image (the verifier image with another `test.sh`) cannot resolve `relay`, while the agent's container of the same trial can |
| `regrade` | the `answers 1` trial regraded with `harbor trial regrade` exactly as `ladder._regrade_once` runs it (its arguments, its environment, no `keep_containers`) earns reward 1; then a further trial of the same package earns reward 1 on the same image ids, and both images are still in the store: no rebuild, no pull, no repair |

The probe images (the planted image and the relay probe) are removed at the end; the competition's three images
are kept, because the tranche's `tasks.json` names them by digest. To remove the fixture's after a check:

```
podman rmi mle-bench.invalid/tiny-tabular-agent:qualify mle-bench.invalid/tiny-tabular-verifier:qualify \
  mle-bench.invalid/verifier-base:qualify
```

### Outputs

Under `OUT`: `qualify.log` (every step, the harness's exit codes, the load at each start), `images.txt` (each
image's reference and size), `contexts.json` and `packages.json` (`wrap.py`'s records), `withholding.json`,
`controls/`, `outcomes.json` (the rewards of every trial by label), `jobs/<label>/` (Harbor's trial directories),
`run/<label>/` (the overlaid package each trial ran), `ran.txt` (each trial's containers and their image ids),
and `regrade/` (the regrade's record).

With `FIXTURE_CHECKS=1` the check lines are also written to `checks.txt`.

## The zero-spend rehearsal (plan Task 9)

`rehearse.sh` runs the screen's whole path on containers with nothing spent: the fixture's images and packages, the
real pinned CLI in the agent's container, the relay, the egress sidecar, the benchmark's grader in the verifier, and
the launcher through this kit's wrapper in rehearsal mode (`LH_REHEARSAL`). The passthrough runs with its rehearsal
switch, in front of the ladder's stand-in API: it opens no token file and holds a canary of a token's shape, so no
request can reach the vendor. It reads no credential and needs none set; it refuses to start while a spend or
credential variable is set.

```
PY=/home/ollie/miniconda3/bin/python experiments/mle_bench_tasks/rehearse.sh <run>
```

`<run>` is a new name of 1 to 9 lower-case letters and digits; everything is recorded under
`~/mle-cache/rehearsal/<run>/`. Run it in tmux, with `nohup`, or `setsid`: it must outlive the shell that starts it.
The run of 2026-11-26 (`d4`) took 4 hours 10 minutes. About three of them are the launcher's six round reads, each
26 to 31 minutes, because the launcher's read of the whole file set includes the agents' transcript directory
(`~/.claude/projects`, 15.0 GB by `du -sb` on 2026-11-29), read with one worker per CPU; 18 minutes are the session
that waits out the shortened limit. A round read runs a worker on every CPU, so a start after one may wait at the
load gate. The rehearsal's read covers the small kit copy in place of the repository's main worktree, so it is not
the time of a live launch's read: the main worktree held another 16.1 GB in 318,229 files on 2026-11-29, about twice
the bytes, and the plan's Task 10c times that read before the first paid tranche. Keep it out of the hours when the
ladder's launcher or another rehearsal runs: it takes the ladder's launcher lock. It needs about 3 GB under `~/mle-cache/rehearsal/<run>/`
(the stand-in's request log, `stub.jsonl`, was 2.2 GB, almost all of it the 5,400 requests of the `timeout`
session) and about 0.7 GB of images (three, the verifier sharing its base's layers). What it does, in order
(the script's header has the detail):

1. **Images:** `qualify.sh` on the fixture under the task name `rh-<run>`: the images, the withholding result and
   the ten lines (`qualify/`). `IMAGES_FROM=<an earlier run's qualify directory>` reuses images still in the store.
2. **Packages:** the fixture's attempt package under the names `rh-a` and `rh-b`, both on those images, in
   `~/mle-cache/packages/<name>/x`, where the launcher reads them.
3. **The kit copy:** both kits copied to `main/`, a git repository of its own, by `rehearse.py prepare`: its
   `screen-cpu` tranche holds `rh-a` and `rh-b`, runs one attempt at a time, and multiplies the agent's limit by
   `MULTIPLIER` (0.0125: 1,080 s). The launcher runs from `co/`, a detached worktree of it, so the round reads scan
   the copy and not this repository's checkouts.
4. **Stage one** (`s1/`): the canary test (the passthrough's canary planted in `s1/plant-before/`, found there, and
   found nowhere in the state, `~/mle-cache/recordings`, the copy and its worktree, the run's logs, the stand-in's
   log and `qualify/`; the transcript directory is left to the launcher's round reads, whose `round_scan` events
   in `state/passthrough/tranche.jsonl` give their exits), then launches until the schedule is done. `rehearse.py watch` sets the
   stand-in's scenario for each start (`PLAN1`): the smoke ends with a submission and is graded (`submit`, a
   scenario `rehearse.py stub` adds to the ladder's stub), the pilot runs to the dollar cap (`budget`), the next
   start is cut by the stand-in's usage limit and its slot runs again after the reset, one runs past the shortened
   limit (`timeout`), and during one the launcher is killed (SIGKILL) and the next launch reconciles it. The reads
   the launcher waits for go into `s1/ledger.md` as a person writes them: the smoke read after the ladder's smoke
   checks (`rehearse.py smoke`, `s1/smoke-checks.txt`), the pilot's stand-in figures and read, the round-one read,
   and a ruling for the planned cuts threshold (`rehearse.py rule`). The killed launch exits 137 in `rehearse.log`
   (`launch <n>: exit 137`) and needs no row: the next launch's reconcile stops the harness and tears the attempt
   down (on 2026-11-26 its verifier had not run, so the reconcile's regrade, case 1, gave its reward). Any other
   stop or pause ends the run with exit 1; the stage's records stay, and a rerun needs a new run name.
5. **Stage two** (`s2/`): `make_criterion.py stage-two cpu` from stage one's export (`s1/export.json`), committed
   in the copy, then run as stage one with `submit` for every start.
6. **The checks after:** the canary test of each stage again, the smoke checks of stage two, the export of an agent
   container with `EXPORT_MB` written (2,048) into `token_scan.py`, timed (`export-time.txt`), and the screen
   readout of both stages (`readout.txt`), then `rehearse.py verify` (`verify.txt`): each start served its planned
   scenario and ended on that scenario's row, the cut slot ran again, and the one planned kill is the only launch
   that exited 137. On d4 its twenty lines are all ok.

It exits 0 when both stages end with the schedule done and every check passes. The evidence that nothing reached
the vendor: every request in each stage's `state/passthrough/requests.jsonl` has `credential` `rehearsal`; the
stand-in's `stub.jsonl` holds every request the passthrough forwarded; each attempt's egress log
(`state/slots/<attempt>/egress-*.log`) shows connections to `relay` only, and the agent's own curl to the vendor's
API host refused (`submit`'s first command). The CLI itself is installed at the agent's setup from the vendor's
download host, on the open network, as in every attempt; that is no request to the model API.

Each stage's `tranche.jsonl` ends with a `close_starts` event, `passthrough down`, written after `end.json` when the
script stops that stage's passthrough; it holds nothing back. The main records, per stage: `ledger.md` (the reads
and rulings), `watch.log` (each start's scenario and the kill), `launch-<n>.out`, `smoke-checks.txt`,
`canary-before.txt`, `canary-after.txt`, `export.json`, and the launcher's `state/` (`slots/<attempt>/` with
`slot.json`, `settled.json`, `podman.jsonl`, the egress logs and Harbor's trial). `stage-two.json` holds the
derivation of stage two; `rehearse.log` the run's steps.

After a run, the images it built and the two packages are removed by hand (they are named after the run; with
`IMAGES_FROM` the images are the earlier run's):

```
podman rmi mle-bench.invalid/rh-<run>-agent:qualify mle-bench.invalid/rh-<run>-verifier:qualify \
  mle-bench.invalid/verifier-base:qualify
rm -r ~/mle-cache/packages/rh-a ~/mle-cache/packages/rh-b
```

That is three images (the agent's, 130 MB; the verifier's and its base, 562 MB each, the verifier built on the
base) and the two packages `rh-a` and `rh-b` that step 2 put under `~/mle-cache/packages`. The verifier's base is
the name every `qualify.sh` run builds; remove it only when no other run's verifier image is wanted.

```
podman images | grep mle-bench.invalid    # what is left
```

## Tests

No container, network or provider; the grader is a stand-in with the fixture's grade function, and the rehearsal's
pieces run against the ladder's stand-in API and hand-written launcher records:

```
pytest -q -n 4 tests/experiments/test_mle_bench_qualify.py tests/experiments/test_mle_bench_rehearse.py
```
