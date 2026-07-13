---
description: Render final video to output.mp4
agent: build
---
Render final video for project $ARGUMENTS. First ensure everything is staged:

```
python -m core.plan_tools $ARGUMENTS stage
```

Then render:
```
python run.py render --project $ARGUMENTS
```

Report the output path and file size.
