# islamiq

AI-directed video production pipeline for Bengali Islamic educational content (Quran-only perspective).

## How to use

The AI director (embedded in `AGENTS.md`) plans every video. See [`AGENTS.md`](./AGENTS.md) for the complete workflow.

### Quick commands

```bash
# Generate audio + SRT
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

### Tools

| Tool | Purpose |
|------|---------|
| `core/sentence_map.py` | SRT → sentence-level timestamps |
| `core/tree_plan.py` | Compiles design_tree.md → production_plan.json |
| `core/plan_tools.py` | Sync timings, stage assets, validate plans |
| `core/review_plan.py` | Viewer timeline analysis, layout/duration warnings |
| `core/image_gen.py` | Pollinations.AI image generation |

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
└── output.mp4              # Final render
```
