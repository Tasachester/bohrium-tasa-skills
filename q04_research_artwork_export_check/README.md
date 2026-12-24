# Q4 Research Artwork Export and File Check

This directory contains a reusable Skill for exporting an existing Matplotlib `make_figure()` function to a journal-style TIFF, PDF, or EPS file from a JSON specification, then checking the saved file and writing `preflight.json` and `result.json`.

## Package version

Frozen source for `challenge-aa714625`. The ten files under `skill/` are copied byte for byte from the verified local candidate source and its preserved submission archive. The commit-specific source directory is recorded in `GITHUB_URL.txt`.

## Use

Read `skill/SKILL.md` first. The runtime entry point is:

```sh
python -B skill/export_artwork.py REQUIREMENTS.json PLOT.py OUTPUT_DIR
```

Use `--case CASE.json` when an output contract is provided, `--review REVIEW_DIR` for rendered comparison material, and `--verify-only` to recheck existing output bytes. The supplied plot module must expose `make_figure()`.

## Limits

The Skill measures the saved file and records values that its available readers can observe. It does not change scientific data, restore detail that was absent from a raster source, or certify compatibility with an external application that was not actually run. PDF and EPS rendering checks depend on the readers and interpreters installed in the execution environment. Complex transparency, fonts, ICC profiles, nested graphics, and task-specific output contracts may require additional review.
