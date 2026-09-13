---
name: audio-fixer
description: Fix pronunciation or text errors in TTS audio by regenerating individual sentences and re-rendering the timeline. Use when user reports a word pronounced wrong, a sentence needs rephrasing, or audio needs correction.
---

## What I Do

I help you surgically fix audio issues in islamiq projects. I regenerate individual sentences (not whole chunks) via ElevenLabs, store each take as a "version" clip, and re-render audio.mp3 + script.srt + sentence_map.json from the canonical timeline. The chunk files are never mutated — edits live in version manifests (`_tts_chunks/_versions/chunk_NNN/sent_MMM/manifest.json`).

## Tool Commands

```
# Find which chunk+sentence contains a word
python -m core.audio_fix <project> find <word> [--chunk N] [--time <s>]

# Show details about a specific sentence
python -m core.audio_fix <project> show <chunk> <sent>

# Save a version only (no commit, no rebuild) — GUI uses this
python -m core.audio_fix <project> save <chunk> <sent> [--new-text "replacement text"]

# Commit all pending versions in a chunk (updates manifests only)
python -m core.audio_fix <project> apply <chunk>

# Rebuild audio.mp3 + script.srt + sentence_map.json from committed versions
python run.py rejoin --project <name>
```

## Workflow

When user reports an audio issue (e.g., "word X sounds wrong" or "sentence Y should say Z"):

### 1. Find the sentence

```
python -m core.audio_fix <project> find "<word>" [--time <approx_seconds>]
```

If multiple matches found, use --time to filter. Present results to user for confirmation.

### 2. Show details (optional but recommended)

```
python -m core.audio_fix <project> show <chunk> <sent>
```

Confirms the exact text, timing, and surrounding context before making changes.

### 3. Fix

```
python -m core.audio_fix <project> fix <chunk> <sent> [--new-text "corrected text here"]
```

`fix` generates a new version, commits it, and rebuilds audio + SRT + sentence_map in one step. Use `save` instead if you only want to create the version and let the user decide via the GUI. Multiple fixes on the same chunk are safe in any order — the timeline model re-renders from pristine chunks, so there is no cascade drift (see "Why this is safe" below).

### 4. Rejoin (rebuild everything)

After committing fixes, rebuild the deliverables:

```
python run.py rejoin --project <name>
```

This rebuilds audio.mp3 + script.srt + sentence_map.json from the pristine chunks plus committed version clips — no ElevenLabs calls. The sentence_map is rebuilt automatically; do NOT run `core.sentence_map` manually.

### 5. Cascade — what to redo downstream

After fix + rejoin, check what exists and cascade:

| If this exists... | Then... |
|---|---|
| `design.yaml` | delta < 0.5s → skip. 0.5-3s → check if sentence indices shifted across branch boundaries, adjust manually. >3s → run `/compile <name>` + `/review <name>` + `/verify-sync <name>` |
| `production_plan.json` | Run `/compile <name>` (if recompiling, also `/review` + `/verify-sync`) |
| `assets/` | Images still valid — their timing follows branch sentence_ranges from design.yaml |
| `output.mp4` | Tell user to re-render: `python run.py render --project <name>` |

## GUI Workflow

The Audio Fixer GUI (`python gui/server.py`):
1. Click **Regen** on a sentence → a new version is generated and saved (chunks untouched), and the clip plays for quick audition.
2. Continue regenerating other sentences as needed; use the `< >` nav to audition versions.
3. Click **Play** → the server renders a preview with all pending versions spliced in (exactly what Apply will produce).
4. Click **Apply** (bottom toolbar) → all pending versions are committed and audio + subtitles + sentence_map are rebuilt.

## Why this is safe

Audio.mp3 is always *rendered* from pristine chunk files + version clips + inter-chunk gaps (`core/timeline.py`). Sentence timestamps are derived only from REAL audio durations, never from character-array arithmetic, so regenerating a sentence can never drift the timestamps of anything after it — no matter how many sentences you fix, or in what order.

## Important

- Fix at the sentence level; chunks are never mutated.
- `apply` only commits manifests (fast). `rejoin`/`rebuild` is what writes audio + SRT + map.
- Most pronunciation fixes have negligible delta (<0.5s). Text rewrites can cause larger shifts.
- Prepend audio (`prepend_audio.mp3` + `.srt`) is honored by `rejoin`.
