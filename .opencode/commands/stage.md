---
description: Stage assets (images, audio, plan) to render-engine/public/
agent: build
---
Stage assets for project $ARGUMENTS:
```
python -m core.plan_tools $ARGUMENTS stage
```
Report what was staged (image count, whether real images were found or placeholders are being used).
