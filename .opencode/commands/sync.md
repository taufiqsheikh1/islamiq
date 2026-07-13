---
description: Sync overlay timings + normalise asset paths
agent: build
---
Sync and normalise for project $ARGUMENTS:
```
python -m core.plan_tools $ARGUMENTS sync
```
Then validate:
```
python -m core.plan_tools $ARGUMENTS validate
```
Report any validation errors.
