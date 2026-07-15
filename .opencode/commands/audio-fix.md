---
description: Fix pronunciation or text errors in TTS audio by surgical sentence replacement
agent: build
---
Fix audio for project $1. Analyze the user's request and execute the appropriate workflow based on the audio-fixer skill.

For the simple case (report a word pronounced wrong, identify and fix):
1. Load the audio-fixer skill
2. Run `python -m core.audio_fix $1 find "$2"` to locate the problem
3. Show user the results and confirm which sentence to fix
4. Run `python -m core.audio_fix $1 fix <chunk> <sent>` to fix
5. Run `python run.py tts --project $1 --rejoin` to rebuild audio + SRT
6. Run `python -m core.sentence_map "projects/$1/script.srt" "projects/$1/sentence_map.json"`
7. Assess the delta and cascade downstream changes as needed

For text changes (user provides replacement text):
Same workflow but add `--new-text` to the fix command.
