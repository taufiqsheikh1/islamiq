---
description: Full pipeline from TTS through render for a project
agent: build
---
Run full pipeline for project $ARGUMENTS. Execute each step and report results:

1. Check project state:
```
ls projects/$ARGUMENTS/
```

2. If no sentence_map.json, run TTS or generate from SRT:
```
python -m core.sentence_map "projects/$ARGUMENTS/script.srt" "projects/$ARGUMENTS/sentence_map.json" 2>&1 || echo "need TTS first"
```

3. Read the script and sentence_map, then load the video-director skill and design the video. Write design.yaml.

4. Compile and review:
```
python -m core.tree_plan $ARGUMENTS
python -m core.review_plan $ARGUMENTS
```

5. Fix any issues in design.yaml. If a `dynamic` overlay's item timing starts late or stays silent, run `python -m core.fix_overlay_ranges $ARGUMENTS --dry-run`, inspect, then apply and recompile/re-review. Repeat until clean.

6. Preview:
```
python run.py preview --project $ARGUMENTS --no-studio
python -m core.plan_tools $ARGUMENTS stage
powershell -File scripts/launch_studio.ps1
```

7. Remind user to review in Remotion Studio. After approval, continue with `/images $ARGUMENTS` and `/render $ARGUMENTS` (Render SOP — use the launcher, never inline render).
