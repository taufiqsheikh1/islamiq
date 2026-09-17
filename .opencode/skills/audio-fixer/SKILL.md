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

# Save version only (no chunk patch) — GUI uses this
python -m core.audio_fix <project> save <chunk> <sent> [--new-text "replacement text"]

# Apply all saved versions in a chunk (bulk, no cascade)
python -m core.audio_fix <project> apply <chunk>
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

**Step A — Save each sentence (saves versions without patching the chunk):**
```
python -m core.audio_fix <project> save <chunk> <sent> [--new-text "..."]
python -m core.audio_fix <project> save <chunk> <other_sent> [--new-text "..."]
```
Each `save` command saves a version (v1) but does NOT patch the chunk.
The chunk stays in its ORIGINAL state. (Do NOT use `fix` here — unlike `save`,
`fix` patches the chunk immediately, so repeating it reintroduces the exact
cascade drift this bulk workflow exists to avoid.)

**Step B — Apply all saved versions at once (no cascade):**
```
python -m core.audio_fix <project> apply <chunk>
```

The tool auto-discovers all saved versions in the chunk, restores the
original from backup, cuts ALL holes simultaneously, places ALL version
MP3s, and stitches once — zero cascade drift.

### 4. Rejoin

After all fixes are done:
```
python run.py rejoin --project <name>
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
| `output.mp4` | Tell user to re-render (Step 3) — run the Render SOP: `scripts/launch_render.ps1 -Project <name>` (cleans `remotion-*` temp dirs, redirects `TMP` to `.render-tmp`, launches render in an external terminal). Never run `python run.py render` inline. |

## Why bulk?

**The "kurkuraner" problem:** Sequential "cut one hole → stitch → cut next hole" causes MP3 frame imprecision to accumulate. Each cut lands a few frames off, and boundary-space characters may be included or excluded differently. With 2+ fixes on the same chunk, the drift becomes audible (doubled syllables, clipped words).

**The fix:** Cut ALL holes at once → place ALL replacements → stitch once. The bulk method (`apply_versions_bulk()`) does exactly this. It also uses epsilon-tolerant (1e-4) character-level boundary detection to avoid missed floating-point comparisons.

## GUI Workflow

The Audio Fixer GUI (`python gui/server.py`):
1. Click **Regen** on a sentence → version saved, chunk left unchanged, green dot appears
2. Continue regenerating other sentences as needed
3. Click **Apply** (bottom toolbar) → all saved versions applied simultaneously to original chunks
4. Chunks rebuilt cleanly — no cascade drift

## Important

- Always fix at the chunk level, never on post-rejoin audio
- Most pronunciation fixes have negligible delta (<0.5s). Text rewrites can cause larger shifts.
- After `apply`, the backup is re-created (safe state). Subsequent saves can be applied normally.
