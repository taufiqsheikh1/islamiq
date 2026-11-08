---
description: Render final video to output.mp4 (Render SOP)
agent: build
---
Render final video for project $ARGUMENTS. First ensure everything is staged:
```
python -m core.plan_tools $ARGUMENTS stage
```
Then launch the render in an external terminal — never run `python run.py render` inline:
```
powershell -File scripts/launch_render.ps1 -Project $ARGUMENTS
```
The launcher cleans stale Remotion temp dirs, redirects `TMP`/`TEMP` to `.render-tmp/`, and runs `python run.py render --project $ARGUMENTS` in its own window. Report that the render window was launched and the expected output path `projects/$ARGUMENTS/output.mp4`.
