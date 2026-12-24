# Q5 Scientific Figure Label Correction and Bilingual Typesetting

This directory contains a reusable Skill for correcting labels in scientific figures and arranging the requested Chinese, English, or bilingual text while preserving the surrounding diagram.

## Package version

Frozen candidate for `challenge-f2630d48`. The six files in `skill/` match the verified Q5 source archive. The published commit-specific source directory is recorded in `GITHUB_URL.txt`.

## Contents

- `skill/SKILL.md` describes the workflow and entry point.
- `skill/GUIDE.md` documents planning inputs, layout, review, and result export.
- `skill/labels.py`, `skill/plan.py`, and `skill/proof.py` support planning, image-difference checks, review, and contract validation.
- `skill/SUBMISSION.md` describes the task scope, design, validation, and limitations.

## Use

Start with `skill/SKILL.md`. Provide the source figure, the target label locations or objects, authoritative replacement text, requested language versions, and the case output contract. Use an image-editing model available in the execution environment, then inspect the generated figure and complete the required checks before exporting results.

## Limits

The Skill uses the supplied replacement text and does not choose or translate scientific terminology. It requires an available image-editing model to create the edited figure. OCR can help review rendered labels, but visual inspection remains necessary, and raster images cannot always prove a character's underlying code point. Layouts with ambiguous label targets, missing reference text, or insufficient safe space require review or may remain incomplete.
