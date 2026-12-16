# Editing a scientific abstract

Start with `run` in [abstract_loop.orc](abstract_loop.orc). The workflow
checks the [author's draft](seed.txt), tries a minimal repair if necessary,
then compares proposals with the best draft so far and the original. Two
rounds without improvement end the search. The default limit is six rounds.

- `assess` calls [words.py](words.py) for the word count and formatting
  checks. An overlength proposal or synthesis gets one chance to fit the
  150-word limit. The revised text goes through the checks again.
- `correction` passes the writer only the necessary factual correction.
  The evidence stays in the result for inspection.
- `panel` gives the editors opposite A/B orders. Both must approve on
  prose and argument. Only a minimal repair of the original may replace
  it on a tie across both criteria.

The [drafting guide](../../../docs/lisp_workflow_drafting_guide.md#comparing-two-abstracts)
walks through an editorial vote. The brief and all four prompts are inline
at the end of the workflow.

## Try it offline

From the agent-orchestration root, run

```sh
python -m orchestrator compile workflows/examples/abstract_loop/abstract_loop.orc
python workflows/examples/abstract_loop/run.py --dry-run
python workflows/examples/abstract_loop/check_loop.py
```

The last command runs 11 scenarios in temporary directories with scripted
provider replies, including the [rejected draft](v10-regression.txt).
These checks need neither a manuscript nor provider credentials.

## Run with live editors

The example uses Pi with access to `gpt-6.3-astra` and `gemini-4-neon`.
The [launcher](run.py) runs in this directory and puts [bin/pi](bin/pi)
first on PATH to route Gemini to Google AI Ultra. Install and authenticate
Pi separately.

Supply the PDF and four writing guides under the ignored `manuscript/`
directory. With a sibling checkout of `ptycho-2026`, these commands
extract the reference PDF and guides from Git into a new directory.
Run them from the agent-orchestration root.

```sh
(
  set -eu
  dest=workflows/examples/abstract_loop/manuscript
  mkdir "$dest"
  git -C ../ptycho-2026 show df55ef9d99:manuscript.pdf > "$dest/manuscript.pdf"
  git -C ../ptycho-2026 archive 9ed6716 ABSTRACT-STYLE-GUIDE.md PROSE-EDITING.md \
    TERMS.md prompts/scientific-writing-agent.md | tar -x -C "$dest"
)
```

Start a live run with `python workflows/examples/abstract_loop/run.py`.
For a `SELECTED` result, read `workflow_outputs.best.abstract` in the run's
`state.json`. A `NEEDS_EDIT` result has no eligible winner. The workflow
leaves the manuscript unchanged.

## Source and sample result

This example adapts `ptycho-2026` commit `9ed6716` to use local paths.
Run `20261216T000057Z-4j1tr5` started with the 152-word seed in
[inputs.json](inputs.json) and selected the [149-word draft](v11-selected.txt).
That version (`856e3e3`) predates the refactor and the extra trimming
attempt for overlength candidates.
