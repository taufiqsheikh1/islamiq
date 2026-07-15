---
name: audio-fixer
description: Fix pronunciation or text errors in TTS audio by surgically replacing sentences within chunks. Use when user reports a word pronounced wrong, a sentence needs rephrasing, or audio needs correction.
---

## What I Do

I help you surgically fix audio issues in islamiq projects. I operate at the chunk level (pre-rejoin), replacing individual sentences without regenerating entire chunks.

## Tool Commands

```
# Find which chunk+ sentence contains a word
python -m core.audio_fix <project> find <word> [--chunk N] [--time <s>]

# Show details about a specific sentence
python -m core.audio_fix <project> show <chunk> <sent>

# Surgically replace one sentence
python -m core.audio_fix <project> fix <chunk> <sent> [--new-text "replacement text"]
```

## Workflow

When user reports an audio issue (e.g., "word X sounds wrong" or "sentence Y should say Z"):

### 1. Find the sentence

```
python -m core.audio_fix <project> find "<word>" [--time <approx_seconds>]
```

If multiple matches found, use --time to filter. If only one, proceed. Present results to user for confirmation.

### 2. Show details (optional but recommended)

```
python -m core.audio_fix <project> show <chunk> <sent>
```

Confirms the exact text, timing, and surrounding context before making changes.

### 3. Fix the sentence

```
# Pronunciation fix only (same text, regenerate)
python -m core.audio_fix <project> fix <chunk> <sent>

# Text change (rewrite the sentence)
python -m core.audio_fix <project> fix <chunk> <sent> --new-text "corrected text here"
```

The tool:
- Cuts the chunk at exact sentence boundaries
- Regenerates that sentence via ElevenLabs
- Stitches the chunk back together (part_a + new_b + part_c)
- Updates the alignment JSON with shifted timestamps
- Returns a duration delta (new_duration - old_duration)

### 4. Rejoin

After all fixes are done:
```
python run.py tts --project <name> --rejoin
```

This rebuilds audio.mp3 + script.srt from all chunks (with the patched ones).

### 5. Regenerate sentence_map

```
python -m core.sentence_map "projects/<name>/script.srt" "projects/<name>/sentence_map.json"
```

Always needed after rejoin since sentence timings may have shifted.

### 6. Cascade — what to redo downstream

After fix + rejoin + sentence_map, check what exists and cascade:

| If this exists... | Then... |
|---|---|
| `design.yaml` | delta < 0.5s → skip. 0.5-3s → check if sentence indices shifted across branch boundaries, adjust manually. >3s → run `/compile <name>` + `/review <name>` + `/verify-sync <name>` |
| `production_plan.json` | Run `/compile <name>` (if recompiling, also `/review` + `/verify-sync`) |
| `assets/` | Images still valid — their timing follows branch sentence_ranges from design.yaml |
| `output.mp4` | Tell user to re-render: `python run.py render --project <name>` |

## Important

- Always fix at the chunk level, never on post-rejoin audio
- Fixes overwrite existing chunk files (chunk_NNN.mp3 + chunk_NNN.json)
- Rejoin is the final step — it applies all fixes at once
- Most pronunciation fixes have negligible delta (<0.5s). Text rewrites can cause larger shifts.
