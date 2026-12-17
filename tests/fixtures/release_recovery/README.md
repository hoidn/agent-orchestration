# Frozen release recovery runs

These are synthetic command-only runs recorded on Linux x86-64 with Python
3.11.13. The recorded run files and dispatch logs are byte-for-byte copies
from the source revisions below.

| Fixture | Source revision | Target | Capture outcome |
| --- | --- | --- | --- |
| `completed` | `430af599c0d295c0598b120e39cbe47d7c5c5344` (0.4.0) | 2.40 | Exit 0 with value 12 |
| `interrupted` | `430af599c0d295c0598b120e39cbe47d7c5c5344` (0.4.0) | 2.40 | SIGTERM after `seed` committed and `finish` started, exit 143 |
| `failed` | `430af599c0d295c0598b120e39cbe47d7c5c5344` (0.4.0) | 2.40 | `finish` exited 17, CLI exited 1 |
| `2.35` through `2.39` | `b8ad856ff70e6b007721e42fbd1156748ac8040b` (tag `v0.2.1`) | 2.35 through 2.39, respectively | Exit 0 with value 12 at each target |

The 0.4.0 revision is the roadmap's pre-change build. Capture used a
separate `git archive` of each source revision, with the archived package
on `PYTHONPATH` and the CLI launched from a disposable workspace under
`/tmp/orc-release-recovery-capture`. Only the interpreter directory,
`/usr/bin` and `/bin` were on `PATH`, and `HOME` pointed into the capture
directory. The workflow uses `/bin/sh` with a checked workspace-local
script, so its run header has no host-specific interpreter pin. There
are no provider calls, private inputs or production paths. The absolute
paths in headers and source spans are from the synthetic capture tree.

Each capture used a separate copy of `source/` as a workspace. The
command was:

```sh
python -m orchestrator run recovery.orc --command-boundaries-file commands.json \
  --input scenario=completed
```

For the other 2.40 cases the scenario was `failed` or `interrupted`.
For `interrupted`, the capture driver waited for the `finish attempt-1`
line in `dispatches.txt` and sent SIGTERM to the CLI process. The cached
view still says `running`. The checked report reads it as `interrupted`. For the
retired targets the capture changed only the source header's target and
used `scenario=completed`. The retired tag's package metadata reports
0.2.0.

The fixture retains each run directory under `runs/` and its workspace
dispatch log. Compile caches and workspace locks are disposable. The
test restores the recorded `.orchestrate/runs/<id>` layout in a temporary
workspace. It checks that the CLI can still read all eight runs, can
continue the two retryable 2.40 runs without repeating their first
command, returns the completed terminal without rewriting it, and
refuses unapproved edits and writes at retired targets.

Keep the recorded run bytes frozen. A test of a future identity change
must use a capture from before that change.
