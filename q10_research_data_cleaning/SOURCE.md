# Q10 public package

## Version

R11 ABC2.

## Function

A dictionary-driven workflow for cleaning published research aggregate tables. It records field semantics, unit and dimension conversions, missing-value categories, duplicate and conflict decisions, source bindings, quality ledgers, and reversible logical-value patches.

## Use

Read `skill/SKILL.md`, then use `skill/desk.py` to plan and run a work order. Bind the original tables, task, data dictionary, rules, and output contract before delivery. Use `skill/verify.py` with the original input root to replay the run.

## Limits

The workflow only applies rules supported by the supplied dictionary, work order, or source evidence. It does not impute missing or invalid source values or infer population statistics. Unknown units and unresolved conflicts remain marked or isolated. Rollback restores logical values and row order read by the workflow; it does not recreate workbook formatting, formulas, merged cells, or original bytes.
