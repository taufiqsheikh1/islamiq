# islamiq

AI-directed video production pipeline for Bengali Islamic educational content (Quran-only perspective).

## Stable version

`main` at (and after) `bbe9d97` is the verified-stable audio pipeline — the exact code that built `doya`, `noor`/`noor-fresh`, and `shifa`:
- `core/audio_join.py` — PCM-exact chunk joining (exact sample-count gaps, single encode)
- `core/splice.py` + `core/audio_fix.py` — slot-based sentence replacement (measured durations, single encode)
- `pipeline/tts.py`, `gui/server.py`, `gui/tools/audio-fixer/` — splice-era join/fix flow

Do not swap the join or splice engine (e.g. MP3 stream-copy concatenation): it disagrees with caption math and breaks audio/caption sync. See the `STABLE` banners in the file headers.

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

### GUI — Audio Fixer

A browser-based tool for surgically correcting TTS audio. Double-click a sentence to mark it for regeneration, edit script text inline, then Generate to run ElevenLabs on just the selected chunks.

```
start.bat              # Double-click to launch
http://localhost:8765   # Opens in browser
```

See [`gui/README.md`](./gui/README.md) for full documentation.

### Tools

| Tool | Purpose |
|------|---------|
| `gui/server.py` | Browser GUI for audio fixing (launched via `start.bat`) |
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
