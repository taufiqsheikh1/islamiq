---
description: Rebuild sentence_map.json (and audio + SRT) via the canonical timeline
agent: build
---
Rebuild sentence_map.json for project $ARGUMENTS via the canonical timeline:
```
python run.py rejoin --project $ARGUMENTS
```
This renders audio.mp3 + script.srt + sentence_map.json from the pristine chunks plus any committed version clips. Do NOT run `core.sentence_map` manually — the timeline rebuild produces it automatically.
Report the total sentence count and duration.
