# Audio Sync + Fractal Context — What Was Done & Needs Testing

## Changes Summary

### 1. Audio Sync (overlay text now synced to actual spoken words)
- `prompts/modality_plan.txt` — LLM now sees per-sentence timestamps ([S5 | 12.3s-15.6s]). Overlays use `sentence_start`/`sentence_end` instead of guessing seconds.
- `schemas/production.py` — Added `sentence_start_idx`, `sentence_end_idx`, `start_offset_sec`, `end_offset_sec` to OverlayBlock.
- `pipeline/phase2_plan.py` — `_inject_arabic_and_compute_frames()` resolves sentence indices → real timestamps from `sentence_map.json`. Falls back to old `start_sec`/`end_sec` if sentence indices are missing.
- `render-engine/src/types.ts` — Mirrored new overlay fields.

### 2. Fractal Tree Context Propagation (each chunk now knows its parent's context)
- `schemas/fractal.py` — Added `context_summary`, `narrative_role`, `inherited_context` to FractalNode.
- `prompts/node_context.txt` — NEW prompt for LLM to summarize each branch's visual/narrative identity.
- `pipeline/phase1_divide.py` — After tree building, `_propagate_context()` walks top-down. Non-leaf nodes get LLM-generated context. Leaves accumulate full ancestor chain as `inherited_context`. Stored in `design_tree.json`.
- `pipeline/phase2_plan.py` — `_build_previous_context()` now produces rich output: ancestor chain, narrative role, sibling position, and previous style.

### 3. Bugfix
- `render-engine/src/MainComposition.tsx` — Ken Burns zoom now uses per-image local frame (`frame - img.start_frame`) instead of global frame.

## Files Changed
- `schemas/fractal.py`
- `schemas/production.py`
- `pipeline/phase1_divide.py`
- `pipeline/phase2_plan.py`
- `prompts/modality_plan.txt`
- `render-engine/src/MainComposition.tsx`
- `render-engine/src/types.ts`
- `prompts/node_context.txt` (NEW)

## Testing on Computer

```bash
# 1. Rebuild the factory tree — verify context propagation
python run.py divide --project shifa5
# Check: projects/shifa5/design_tree.json leaves have inherited_context + narrative_role

# 2. Re-plan — verify sentence-synced overlays
python run.py plan --project shifa5
# Check: projects/shifa5/production_plan.json overlays have sentence_start_idx/sentence_end_idx
# and their start_sec/end_sec should match actual SRT timestamps, not LLM guesses

# 3. Generate images + render
python run.py images --project shifa5
python run.py render --project shifa5

# 4. TypeScript check
cd render-engine && npx tsc --noEmit

# 5. Full pipeline test
python run.py all --project shifa5
```

## Also Need (not done, depends on this working first)
- Need to upgrade LLM model from `gemini-3.1-flash-lite` to `gemini-2.5-flash` or `gemini-pro` in config.json. flash-lite is too weak for the complex prompt.
- Arabic font bundling in render-engine (Amiri/Scheherazade New — currently fallback serif)
- Image post-processing (upscaling/color grading)
- More layout types
- Background ambient audio
