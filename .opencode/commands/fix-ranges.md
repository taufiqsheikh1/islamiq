---
description: Expand dynamic overlay sentence ranges to match spoken text items
agent: build
---
Fix overlay ranges for project $ARGUMENTS:
```
python -m core.fix_overlay_ranges $ARGUMENTS --dry-run
```
Review the proposed range changes and the coverage/order notes (`OVERLAP`, `GAP`, `LEADING/TRAILING UNCOVERED`). If the changes look correct, apply:
```
python -m core.fix_overlay_ranges $ARGUMENTS
```
Then recompile and re-review:
```
python -m core.tree_plan $ARGUMENTS
python -m core.review_plan $ARGUMENTS
```
Report what changed and any remaining coverage gaps that need manual attention. The tool expands `dynamic` overlay `sent` ranges only — it never narrows them and never touches `verse_card`.
