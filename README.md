# islamiq

AI-directed video production pipeline for Bengali Islamic educational content (Quran-only perspective).

## How to use

The AI director (embedded in `AGENTS.md`) plans every video. See [`AGENTS.md`](./AGENTS.md) for the complete workflow.

### Quick commands

```bash
# Generate audio + SRT + sentence_map.json
python run.py tts --project <name>

# Plan the video (AI does this in Plan mode → Build mode)
# Creates projects/<name>/design_tree.md → production_plan.json

# Preview with placeholders
python run.py preview --project <name>
# Then: cd render-engine && npx remotion studio src/Root.tsx --props=public/props.json

# Generate real images
python run.py images --project <name> --workers 1

# Stage + render
python -m core.plan_tools <name> stage
python run.py render --project <name>
```

### GUI — Audio Fixer

A browser-based tool for surgically correcting TTS audio at the **sentence** level. Regenerate individual sentences (not whole chunks), audition the takes, preview the full timeline with pending versions spliced in, then Apply to rebuild audio + subtitles + sentence_map. Chunk files are never modified — the final audio is rendered from pristine chunks + committed version clips by `core/timeline.py`.

```
start.bat              # Double-click to launch
http://localhost:8765   # Opens in browser
```

See [`gui/README.md`](./gui/README.md) for full documentation.

### Tools

| Tool | Purpose |
|------|---------|
| `gui/server.py` | Browser GUI for audio fixing (launched via `start.bat`) |
| `core/timeline.py` | Canonical timeline — renders audio.mp3 + script.srt + sentence_map.json from pristine chunks + version clips |
| `core/audio_fix.py` | Sentence-level audio fixing (find + show + save + fix + apply + migrate) |
| `core/sentence_map.py` | SRT → sentence-level timestamps |
| `core/tree_plan.py` | Compiles design_tree.md → production_plan.json |
| `core/plan_tools.py` | Sync timings, stage assets, validate plans |
| `core/review_plan.py` | Viewer timeline analysis, layout/duration warnings |
| `core/image_gen.py` | Pollinations.AI image generation |

### Brand (intro/outro)

Place `intro.mp4` and `outro.mp4` in `brand/` at the project root. Every render automatically stitches them before/after the main video via FFmpeg stream copy (lossless). If the files don't exist, the render behaves as normal.

```
brand/
├── intro.mp4               # Fixed intro (optional)
└── outro.mp4               # Fixed outro (optional)
```

### Project structure

```
projects/<name>/
├── script.txt              # Bengali narration
├── audio.mp3               # TTS generated
├── script.srt              # Word timestamps
├── sentence_map.json       # Sentence timestamps
├── design_tree.md          # Living design document (iterated recursively)
├── production_plan.json    # Compiled Remotion blueprint
├── assets/                 # AI-generated images
└── output.mp4              # Final render (includes brand if present)
```
