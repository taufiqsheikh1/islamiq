---
description: Fix pronunciation or text errors in TTS audio by regenerating individual sentences
agent: build
---
Fix audio for project $1. Analyze the user's request and execute the appropriate workflow based on the audio-fixer skill.

For the simple case (report a word pronounced wrong, identify and fix):
1. Load the audio-fixer skill
2. Run `python -m core.audio_fix $1 find "$2"` to locate the problem
3. Show user the results and confirm which sentence to fix
4. Run `python -m core.audio_fix $1 fix <chunk> <sent>` to fix (generates, commits, and rebuilds audio + SRT + sentence_map)
5. Assess the delta and cascade downstream changes as needed

For text changes (user provides replacement text):
Same workflow but add `--new-text` to the fix command.

For batch fixes (multiple sentences):
1. Run `python -m core.audio_fix $1 save <chunk> <sent>` for each sentence (saves versions without committing)
2. Run `python -m core.audio_fix $1 apply <chunk>` to commit all pending versions
3. Run `python run.py rejoin --project $1` to rebuild audio.mp3 + script.srt + sentence_map.json
