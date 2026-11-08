---
description: Run automated review of production_plan.json and report issues
agent: build
---
Run review for project $ARGUMENTS:
```
python -m core.review_plan $ARGUMENTS
```
Analyze the output. Report in this order:
1. Layout adjacency problems (3+ consecutive same layout)
2. Long-hanging overlays (>30s)
3. Stagger overflow/underrun issues
4. Spelled-out Bengali numbers that should be numerals

If issues found, suggest specific fixes to design.yaml. For dynamic-overlay range/sync problems, point to `/fix-ranges $ARGUMENTS`.
