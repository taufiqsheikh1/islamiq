---
description: Generate audio + SRT + sentence_map.json from script.txt using ElevenLabs TTS
agent: build
---
Run TTS for project $ARGUMENTS:
```
python run.py tts --project $ARGUMENTS
```
This generates chunk audio from script.txt, then renders audio.mp3 + script.srt + sentence_map.json through the canonical timeline (core/timeline.py) — no separate sentence_map step needed.
Report the resulting duration, sentence count, and whether the audio sounds correct.
