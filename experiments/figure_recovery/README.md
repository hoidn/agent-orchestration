# Reproduce the paper’s split figures

This CPU workflow follows literal `\input`, `\include` and `\includegraphics` references from
`manuscript.tex`. It renders each included figure supported by PtychoPINN’s
`cross_model_split_figure.FIGURES` using the variant in the paper’s accepted provenance.
An ordinary match goes straight into the handoff. On mismatch the workflow retries with
the Liberation Sans recipe in the paper’s `FIGURES-HANDOFF.md`. When the current generator’s
SHA-256 differs, that retry retrieves the single generator module from the recorded local
Git commit and checks its SHA-256 before loading it. All scientific inputs and imported
helper modules still come from the live checkout.

From the orchestration repository root, stage the job in a fresh private workspace.
For a long-running invocation, use a tmux session with the `ptycho311` environment active.

```bash
source /home/ollie/miniconda3/etc/profile.d/conda.sh
conda activate ptycho311
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
stage=$(mktemp -d)
cp experiments/figure_recovery/{commands.json,recover.orc,recover.py} "$stage/"
cd "$stage"
python -B -m orchestrator run recover.orc --dry-run
python -B -m orchestrator run recover.orc
```

The defaults read `/home/ollie/Documents/ptycho-2026` and `/home/ollie/Documents/PtychoPINN`.
To use another snapshot, put both absolute paths in `binding.json` as `paper` and `science`.
The renderer needs its scientific input stores and the recorded absolute scientific paths.
The comparators require Pillow and Poppler’s `pdftoppm`.

Each run creates `figure-batch-*/` in the workspace. Pick up approved files from
`accepted/<figure>/`. A `withheld` result records the failed attempt and publishes no files
for the affected figure. Each attempt directory holds the rendered exports and a
`receipt.json` with the recipe and comparison. A successful comparison requires identical
decoded PNG pixels, all PDF pages rasterized with the same Poppler at 150 dpi, identical
generated caption bytes, the same set of scientific paths and SHA-256 digests, and matching
generator, caption and provenance metadata. The comparison resolves the caption’s old output
directory and the recovered generator’s staging path by their roles. The recorded Git HEAD
can differ when the generator bytes match. Generated provenance still refers to the attempt
directory, so retain the whole batch with its accepted exports.
