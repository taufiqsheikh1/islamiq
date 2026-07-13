---
description: Compile design.yaml to production_plan.json
agent: build
---
Compile design.yaml for project $ARGUMENTS:
```
python -m core.tree_plan $ARGUMENTS
```
After compilation, immediately run `/review $ARGUMENTS` and report any issues found.
