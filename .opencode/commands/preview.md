---
description: Generate placeholder images and prepare Remotion preview
agent: build
---
Prepare preview for project $ARGUMENTS. First ensure production_plan.json is compiled and synced:

Check if production_plan.json exists:
```
ls "projects/$ARGUMENTS/production_plan.json" 2>&1
```

If missing: the project needs `/compile` and `/sync` first.

If exists:
```
python run.py preview --project $ARGUMENTS --no-studio
```

Then stage:
```
python -m core.plan_tools $ARGUMENTS stage
```

Report readiness. Open Remotion Studio in an external terminal — never launch it inline:
```
powershell -File scripts/launch_studio.ps1
```
Use `-Port 3001` if a stale zoom/preview size persists (Remotion stores it per browser origin).
