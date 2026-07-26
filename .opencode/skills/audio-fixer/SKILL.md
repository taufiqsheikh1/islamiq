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

# Surgically replace one sentence (sequential — fine for SINGLE fixes)
python -m core.audio_fix <project> fix <chunk> <sent> [--new-text "replacement text"]

# Bulk-apply multiple saved versions (use for 2+ fixes on same chunk)
python -m core.audio_fix <project> fix-bulk <chunk> '{"0":"v1","1":"v1","8":"v2"}'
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

### 3. Fix — choose method based on count

#### Single fix on a chunk
A single fix has no cascade risk:
```
python -m core.audio_fix <project> fix <chunk> <sent> [--new-text "corrected text here"]
```

#### Multiple fixes on the same chunk (2+)
**Always use the bulk method** to avoid cascading drift from sequential MP3 cutting:

**Step A — Fix each sentence (saves versions without patching the chunk):**
```
python -m core.audio_fix <project> fix <chunk> <sent> [--new-text "..."]
python -m core.audio_fix <project> fix <chunk> <other_sent> [--new-text "..."]
```

Each `fix` command saves a version (v1) but does NOT patch the chunk.
The chunk stays in its ORIGINAL state.

**Step B — Bulk-apply all versions at once (no cascade):**
```
python -m core.audio_fix <project> fix-bulk <chunk> '{"0":"v1","1":"v1"}'
```

The tool:
- Restores the original chunk from backup
- Cuts ALL holes simultaneously from the original audio
- Places ALL version MP3s
- Stitches once — zero cascade drift
- Updates alignment JSON with shifted timestamps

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

## Why bulk?

**The "kurkuraner" problem:** Sequential "cut one hole → stitch → cut next hole" causes MP3 frame imprecision to accumulate. Each cut lands a few frames off, and boundary-space characters may be included or excluded differently. With 2+ fixes on the same chunk, the drift becomes audible (doubled syllables, clipped words).

**The fix:** Cut ALL holes at once → place ALL replacements → stitch once. The bulk method (`apply_versions_bulk()`) does exactly this. It also uses epsilon-tolerant (1e-4) character-level boundary detection to avoid missed floating-point comparisons.

## GUI Bulk Workflow

The Audio Fixer GUI (`python gui/server.py`) uses save-only mode for all regens:
1. Click **Regen** on each sentence that needs fixing — version saved, chunk left unchanged
2. A **Bulk Apply** button appears once versions are pending
3. Click **Bulk Apply** to restore + apply all versions simultaneously
4. The chunk is rebuilt cleanly — no cascade

## Important

- Always fix at the chunk level, never on post-rejoin audio
- Most pronunciation fixes have negligible delta (<0.5s). Text rewrites can cause larger shifts.
- After `fix-bulk`, the backup is re-created (safe state). Subsequent single-fixes can be applied normally.
- The GUI stores pending state in sessionStorage — survives page refresh.
