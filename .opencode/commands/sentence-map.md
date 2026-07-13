---
description: Generate sentence_map.json from script.srt
agent: build
---
Generate sentence_map.json for project $ARGUMENTS:
```
python -m core.sentence_map "projects/$ARGUMENTS/script.srt" "projects/$ARGUMENTS/sentence_map.json"
```
Report the total sentence count and duration.
