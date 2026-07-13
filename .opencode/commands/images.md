---
description: Generate real AI images via Pollinations.AI
agent: build
---
Generate real images for project $ARGUMENTS:
```
python run.py images --project $ARGUMENTS --workers 1
```
After generation completes, run:
```
python -m core.plan_tools $ARGUMENTS stage
```
to stage the real images. Report the count of generated images.
