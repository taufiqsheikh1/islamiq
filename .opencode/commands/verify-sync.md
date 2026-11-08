---
description: Check speech-to-visual sync: uncovered sentences, low animation density, overlapping overlays, stale images
agent: build
---
Run speech-sync verification for project $ARGUMENTS:
```
python -m core.review_plan $ARGUMENTS
```

Focus specifically on the SPEECH-SYNC ANALYSIS section. Report:
1. Any sentences with NO overlay coverage (dead air)
2. Overlay blocks with <10% animated fraction (static visuals while speech continues)
3. Overlapping overlays that collide visually
4. Images that persist >30s with no overlay activity

For each issue, suggest the exact design.yaml fix.

If the root cause is a `dynamic` overlay whose `sent` range excludes a text item, run `/fix-ranges $ARGUMENTS` (dry-run first), then recompile and re-review.
