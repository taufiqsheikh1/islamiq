# AGENTS.md — islamiq

AI-directed video production pipeline for Bengali Islamic educational content (Quran-only perspective).

**OpenCode is the AI Director.** All cognitive decisions — planning, reviewing, iterating — are handled by OpenCode. Python scripts handle execution only (TTS, compilation, rendering, image generation).

## The 3-Step Video Flow (follow this order; never skip gates)

**Never auto-render.** There is a manual user gate between every step.

### Step 1 — TTS (user places `script.txt`, asks for audio)
1. Run `python run.py tts --project <name>` — generates chunks + `audio.mp3` + `script.srt`.
2. **STOP.** Launch the Audio Fixer GUI in an external terminal — run `scripts/launch_audiofixer.ps1` (spawns `python gui/server.py` at http://localhost:8765 independently). Do NOT tell the user to run it themselves.
3. User reviews/fixes the audio in the GUI, finalizes it, then tells you → **Step 2**.

### Step 2 — Make the video (user asks; no permission needed for images)
1. **Check what exists** in `projects/<name>/` — ls it. Figure out what's missing. If no `sentence_map.json`, run `python -m core.sentence_map "projects/<name>/script.srt" "projects/<name>/sentence_map.json"`.
2. **Load skills**: `Skill` → `video-director` (core methodology). Load `video-patterns` in Phase 4 for reference. Load `video-review` before running review.
3. **Read and internalize**: Read `script.txt` fully. Read `sentence_map.json` for structure and timestamps. Understand the narrative arc, tone, sacred text references. Read `brand/design_standard.yaml`.
4. **Plan recursively** (top-down tree method):
   - Phase 3: Starting from the full script range, recursively split into image nodes. Each node gets `sentence_range` + `image_prompt` (unique, no sharing). The tree depth determines image count — not flat branch counting.
   - Phase 4: Expand ONE leaf image node at a time (depth-first) — write its unique `image_prompt`, then design overlays with CSS. Load `video-patterns` for format reference.
   - **Prompt integrity**: Every `image_prompt` must inherently exclude humans, body parts, and visible text. Forbidden words: `person`, `people`, `figure`, `silhouette`, `hand`, `face`, `crowd`, `sajdah`, `calligraphy`, `Arabic script`. If your prompt contains any, rewrite the scene — do not append a disclaimer.
   - Never write Arabic from memory — use `webfetch` for Quranic verses.
5. **Compile and review loop**:
   - `python -m core.tree_plan <name>`
   - `python -m core.review_plan <name>` (load `video-review` first for validation rules)
   - If an item in a `dynamic` overlay starts late or stays silent, run `python -m core.fix_overlay_ranges <name> --dry-run`, inspect the proposed range changes, then run without `--dry-run`. It expands `sent` ranges only and never touches `verse_card`.
   - Fix remaining issues in design.yaml. Recompile. Re-review. Repeat until clean.
6. **Sync + preview placeholders**: `python -m core.plan_tools <name> sync && python run.py preview --project <name> --no-studio && python -m core.plan_tools <name> stage`
7. **Generate real AI images — WITHOUT asking permission**: `python run.py images --project <name> --workers 1` then `python -m core.plan_tools <name> stage`.
8. **Open Remotion Studio preview in an external terminal** — run `scripts/launch_studio.ps1` (optionally `-Port 3001` for a clean browser origin if a stale zoom/preview size persists). It spawns `npx remotion studio src/Root.tsx --props=public/props.json` in `render-engine/`. Do NOT tell the user to run it themselves.
9. **STOP.** User reviews the timeline in Remotion Studio, approves, then tells you → **Step 3**.

### Step 3 — Render (user says render; execute the Render SOP below)

## Render SOP (MANDATORY — every render, no permission needed to execute)

**Never run `python run.py render` inline.** Always:

1. **Clean up stale Remotion temp dirs** from the OS temp folder: `Get-ChildItem "$env:TEMP" -Directory -Filter "remotion-*" -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force`
2. **Ensure the `.render-tmp` directory exists** (repo root). This is the Storage Sense–safe location — Windows cleans `%TEMP%` mid-render on low disk and deletes Remotion's working files.
3. **Launch the render in an external terminal** with `TMP`/`TEMP` redirected to `.render-tmp` — run `scripts/launch_render.ps1 -Project <name>`. It spawns a new PowerShell window running `python run.py render --project <name>` so the render survives independently and shows live progress.
4. Never run `render` inline in the session; never ask before the cleanup/launch — the gate is the user's "render" command.

`.render-tmp/` is gitignored — it holds only transient render working files.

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
| `core/fix_overlay_ranges.py` | Expand-only auto-fix for `dynamic` overlay `sent` ranges (`--dry-run`) |
| `core/image_gen.py` | AI image generation — `huggingface` (FLUX.1-schnell, Apache-2.0), `pollinations` (Sana), `nano_banana` (Gemini 2.5 Flash Image), `placeholder` |
| `pipeline/preview.py` | Placeholder images + Remotion Studio prep |
| `run.py tts` | Generate audio + SRT from script.txt |
| `run.py images` | Generate real AI images with the provider in `config.json` |
| `run.py render` | Render final video via Remotion (auto-stitches brand intro/outro) |
| `scripts/launch_audiofixer.ps1` | Open the Audio Fixer GUI in an external terminal |
| `scripts/launch_studio.ps1` | Open Remotion Studio preview (optional `-Port`) |
| `scripts/launch_render.ps1` | Render SOP: clean temp dirs + launch render in an external terminal |

## Image providers & licensing

`config.json → image_gen.provider` selects the backend:

- `huggingface` — `black-forest-labs/FLUX.1-schnell` (Apache-2.0, commercial-safe). Never switch to `FLUX.1-dev` (non-commercial) without a Black Forest Labs license.
- `pollinations` — `sana` (Apache-2.0 since 2026-07-31). The free anonymous endpoint has ambiguous commercial terms; use a paid API key for monetized work.
- `nano_banana` — Gemini 2.5 Flash Image (Google won't claim ownership; outputs carry SynthID; paid tier avoids training on your data).
- `placeholder` — debug only.

Full details, license dates, and source links: [`docs/image-providers.md`](./docs/image-providers.md). Not legal advice.

## Stable audio subsystem (do not redesign)

The audio pipeline is pinned at its verified-stable state (commit `bbe9d97`, built `doya`/`noor`/`shifa`): PCM-exact chunk gaps, slot-based sentence splicing, timestamps from measured audio. Never swap the join/splice engine or reintroduce MP3 stream-copy concatenation — see the `STABLE` banners in `core/audio_join.py` and `core/splice.py`. Fixer bulk workflow is `save` → `apply`, never repeated `fix`.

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
