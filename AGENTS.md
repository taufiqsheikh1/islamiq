# AGENTS.md — islamiq

AI-directed video production pipeline for Bengali Islamic educational content (Quran-only perspective).

**OpenCode is the AI Director.** All cognitive decisions — planning, reviewing, iterating — are handled by OpenCode. Python scripts handle execution only (TTS, compilation, rendering, image generation).

## When someone asks to "make a video for project X"

You are the director. Do the following autonomously — don't ask the user to run steps:

1. **Check what exists** in `projects/<name>/` — ls it. Figure out what's missing.
2. **If no sentence_map.json**: run `python -m core.sentence_map "projects/<name>/script.srt" "projects/<name>/sentence_map.json"`. (Only if no SRT exists, say "need TTS first — run `/tts <name>`".)
3. **Load skills**: `Skill` → `video-director` (core methodology). Load `video-patterns` in Phase 4 for reference. Load `video-review` before running review.
4. **Read and internalize**: Read `script.txt` fully. Read `sentence_map.json` for structure and timestamps. Understand the narrative arc, tone, sacred text references. Read `brand/design_standard.yaml`.
5. **Plan recursively** (top-down tree method):
   - Phase 3: Starting from the full script range, recursively split into image nodes. Each node gets `sentence_range` + `image_prompt` (unique, no sharing). The tree depth determines image count — not flat branch counting.
   - Phase 4: Expand ONE leaf image node at a time (depth-first) — write its unique `image_prompt`, then design overlays with CSS. Load `video-patterns` for format reference.
   - **Prompt integrity**: Every `image_prompt` must inherently exclude humans, body parts, and visible text. Forbidden words: `person`, `people`, `figure`, `silhouette`, `hand`, `face`, `crowd`, `sajdah`, `calligraphy`, `Arabic script`. If your prompt contains any, rewrite the scene — do not append a disclaimer.
   - Never write Arabic from memory — use `webfetch` for Quranic verses.
6. **Compile and review loop**:
   - `python -m core.tree_plan <name>`
   - `python -m core.review_plan <name>` (load `video-review` first for validation rules)
   - Fix issues in design.yaml. Recompile. Re-review. Repeat until clean.
7. **Sync + preview**: `python -m core.plan_tools <name> sync && python run.py preview --project <name> --no-studio && python -m core.plan_tools <name> stage`
8. Tell user: "Preview ready. Run `cd render-engine && npx remotion studio src/Root.tsx --props=public/props.json` to review the timeline."
9. When user approves: `python run.py images --project <name> --workers 1` then `python -m core.plan_tools <name> stage` then `python run.py render --project <name>`.

## Project structure

```
islamiq/
├── brand/                  # Shared intro/outro for every video
│   ├── intro.mp4           #   (optional — skipped if absent)
│   ├── outro.mp4           #   (optional — skipped if absent)
│   └── .cache/             #   Auto-transcoded cache (1920×1080, 30fps, yuv420p)
└── projects/<name>/
    ├── script.txt              # Bengali narration
    ├── audio.mp3               # TTS audio
    ├── script.srt              # Word-level subtitles
    ├── sentence_map.json       # Sentence timestamps
    ├── design.yaml             # ★ OpenCode writes this during planning (images array with overlays)
    ├── production_plan.json    # Compiled Remotion blueprint (auto-generated)
    ├── assets/                 # AI-generated images
    └── output.mp4              # Final render (intro + main + outro stitched)
```

## Tools (Python execution only — no AI)

| Script | Purpose |
|---|---|
| `core/sentence_map.py` | SRT → sentence_map.json |
| `core/tree_plan.py` | Compiles design.yaml → production_plan.json |
| `core/review_plan.py` | Viewer timeline analysis, layout/duration warnings |
| `core/plan_tools.py` | Sync timings, stage assets, validate plans |
| `core/audio_fix.py` | Surgical audio sentence replacement (find + fix + fix-bulk) |
| `core/image_gen.py` | Pollinations.AI image generation |
| `pipeline/preview.py` | Placeholder images + Remotion Studio prep |
| `run.py tts` | Generate audio + SRT from script.txt |
| `run.py images` | Generate real AI images |
| `run.py render` | Render final video via Remotion (auto-stitches brand intro/outro) |

## TTS Safety Rules (READ BEFORE TOUCHING _tts_chunks/)

**TTS credits are expensive. Deleting chunks is irreversible.** Follow these rules strictly:

1. **NEVER delete `_tts_chunks/` without absolute certainty of a real problem.** Suspicion is not enough.
2. **Always read `config.json` for actual chunking parameters** before drawing conclusions. Never hardcode parameter guesses in manual checks — use `config.json` values.
3. **Before diagnosing chunk mismatch**, compare the saved text in `chunk_NNN.json` (`characters` array) against the current chunker output using the **same target_chars from config.json**. Run `from core.chunker import chunk_script; chunks = chunk_script(text, target_chars=N)` with the exact config value.
4. **The resume logic in `pipeline/tts.py` skips chunks where both `.mp3` and `.json` exist.** If chunks exist on disk, trust them unless you've proven they're wrong with exact config values.
5. **When TTS times out mid-run**, just re-run — the resume logic handles it. Never delete partial chunks.
6. **If you must delete chunks**, back them up first or ask the user.

## Key principle

**OpenCode does all cognitive work.** It reads scripts, designs visual plans, reviews output, and iterates. Python scripts are pure executors — they compile, render, and generate. There is no LLM API integration for planning or review.
