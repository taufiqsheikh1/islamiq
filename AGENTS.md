# AGENTS.md — islamiq

AI-directed video production pipeline for Bengali Islamic educational content (Quran-only perspective).

**OpenCode is the AI Director.** All cognitive decisions — planning, reviewing, iterating — are handled by OpenCode. Python scripts handle execution only (TTS, compilation, rendering, image generation).

## When someone asks to "make a video for project X"

You are the director. Do the following autonomously — don't ask the user to run steps:

1. **Check what exists** in `projects/<name>/` — ls it. Figure out what's missing.
2. **If no sentence_map.json**: run `python -m core.sentence_map "projects/<name>/script.srt" "projects/<name>/sentence_map.json"`. (Only if no SRT exists, say "need TTS first — run `/tts <name>`".)
3. **Load the director skill**: `Skill` tool → `video-director`
4. **Read and internalize**: Read `script.txt` fully. Read `sentence_map.json` for structure and timestamps. Understand the narrative arc, tone, sacred text references.
5. **Plan recursively**: Write `projects/<name>/design.yaml` using the recursive methodology from the skill. Use `todowrite` to track branch progress. Never write Arabic from memory — use `webfetch` for Quranic verses.
6. **Compile and review loop**:
   - `python -m core.tree_plan <name>`
   - `python -m core.review_plan <name>`
   - Fix issues in design.yaml. Recompile. Re-review. Repeat until clean.
7. **Sync + preview**: `python -m core.plan_tools <name> sync && python run.py preview --project <name> --no-studio && python -m core.plan_tools <name> stage`
8. Tell user: "Preview ready. Run `cd render-engine && npx remotion studio src/Root.tsx --props=public/props.json` to review the timeline."
9. When user approves: `python run.py images --project <name> --workers 1` then `python -m core.plan_tools <name> stage` then `python run.py render --project <name>`.

## Project structure

```
islamiq/
├── brand/                  # Shared intro/outro for every video
│   ├── intro.mp4           #   (optional — skipped if absent)
│   └── outro.mp4           #   (optional — skipped if absent)
└── projects/<name>/
    ├── script.txt              # Bengali narration
    ├── audio.mp3               # TTS audio
    ├── script.srt              # Word-level subtitles
    ├── sentence_map.json       # Sentence timestamps
    ├── design.yaml             # ★ OpenCode writes this during planning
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
| `core/audio_fix.py` | Surgical audio sentence replacement (find + fix) |
| `core/image_gen.py` | Pollinations.AI image generation |
| `pipeline/preview.py` | Placeholder images + Remotion Studio prep |
| `run.py tts` | Generate audio + SRT from script.txt |
| `run.py images` | Generate real AI images |
| `run.py render` | Render final video via Remotion (auto-stitches brand intro/outro) |

## Key principle

**OpenCode does all cognitive work.** It reads scripts, designs visual plans, reviews output, and iterates. Python scripts are pure executors — they compile, render, and generate. There is no LLM API integration for planning or review.
