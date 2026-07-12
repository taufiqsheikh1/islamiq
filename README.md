# islamiq

An **LLM-directed video production pipeline** for Bengali Islamic educational content. The LLM acts as director, cinematographer, and motion designer — making creative decisions at every stage, from structural planning to final pixel.

## Vision

Most video generation tools are rigid templates: text goes in, slides come out. islamiq is different. We give the AI a script and tell it: *"You are the director. Understand the message. Design the visual experience. Decide what the viewer should see and when."*

The AI reads the narration, understands its emotional and thematic arc, and designs a cinematographic experience — not subtitles on slides. It chooses when to show a contemplative image, when to let text speak, and when the screen should breathe with nothing at all.

## Architecture: Brain / Store / Muscle

```
┌──────────────────────────────────────────────────┐
│  THE BRAIN (Python + LLM)                        │
│  Decides STRUCTURE, DESIGN, and MEANING.         │
│  Zero knowledge of how video frames work.        │
├──────────────────────────────────────────────────┤
│  THE STORE (Disk JSON)                           │
│  Standardized schemas = single source of truth.  │
│  Bridge between Python planning and Node render.  │
├──────────────────────────────────────────────────┤
│  THE MUSCLE (Remotion + React)                   │
│  Composits frames at 30fps. Multi-core rendering.│
│  Zero knowledge of WHY a design choice was made. │
└──────────────────────────────────────────────────┘
```

## How It Works

### Phase 0: TTS (Text-to-Speech)

`script.txt` → ElevenLabs voice synthesis → `audio.mp3` + `script.srt` (word-level timestamps).

### Phase 1: Divide (Fractal Scene Tree)

The LLM reads the full script and recursively splits it into segments of roughly 30-60 seconds — not by equal duration, but by **narrative coherence boundaries**. The tree only splits where the mood, argument, or subject matter fundamentally shifts. Circuit breakers prevent oversplitting: segments shorter than 20s or with fewer than 8 sentences are left intact. Each leaf node represents a chapter-sized chunk for design.

### Phase 2: Plan (Dual-Track Design)

For every segment, the LLM designs two independent, parallel timelines:

- **Image Track**: Cinematic AI-generated images as thematic backdrops. Images typically span 20-60 seconds — the LLM is instructed to be **sparse and deliberate**, changing visuals only when the narrative mood fundamentally shifts. A single image can cover an entire 60-second segment.

- **Overlay Track**: Web-based typography blocks that appear when the LLM decides text adds value. Blocks typically span 15-45 seconds and can contain **multiple text elements with staggered animations** within a single block — the LLM is explicitly told not to create a block per sentence. It chooses from 6 layout types (`centered_title`, `verse_card`, `bullet_list`, `cinematic_body`, `split_panel`, `minimal_body`) and writes only the text that matters — not subtitles.

These tracks are independent: an image can span 3 overlay changes, or a region can have no overlay at all (pure image), or no image (pure text on gradient).

Quranic verse references (e.g., "Surah An-Nahl 16:98") are detected via regex, and **authentic Arabic text is fetched from api.alquran.cloud** — never hallucinated.

### Phase 3: Create (Image Generation)

The image concepts from Phase 2 are sent to Pollinations.AI (FLUX model) for AI image generation. Images are generated sequentially with retry logic and quality enhancement (`enhance=true`). Falls back to placeholders if the API is unavailable.

### Phase 4: Render (Remotion Compositing)

The production plan JSON is handed to a Remotion (React) project which composites both tracks at 1080p 30fps:
- Image track: manual absolute layers with opacity-based crossfades
- Overlay track: Sequenced layout components with fade transitions
- Audio track: perfectly synced narration

Chrome headless shell renders all frames → FFmpeg encodes → `output.mp4`.

## Project Structure

```
islamiq/
├── run.py                      # Unified CLI
├── config.json                 # Resolution, FPS, models
├── secrets.json                # API keys (never committed)
│
├── core/                       # Shared utilities
│   ├── config.py               # Config + secrets loader
│   ├── srt.py                  # SRT parser
│   ├── llm.py                  # Gemini REST wrapper
│   ├── sentence_map.py         # SRT → word-timed sentences
│   ├── image_gen.py            # Pollinations / HuggingFace image gen
│   └── ...
│
├── pipeline/                   # Phase managers
│   ├── tts.py                  # Phase 0: TTS
│   ├── phase1_divide.py        # Phase 1: Fractal tree
│   ├── phase2_plan.py          # Phase 2: Dual-track design
│   ├── phase3_create.py        # Phase 3: Image generation
│   └── phase4_render.py        # Phase 4: Remotion handoff
│
├── schemas/                    # Pydantic schemas (the contract)
│   ├── sentence.py             # WordEntry, SentenceEntry, SentenceMap
│   ├── fractal.py              # FractalNode, FractalTree
│   └── production.py           # ImageLayer, OverlayBlock, ProductionPlan
│
├── prompts/                    # LLM prompt templates
│   ├── director_note.txt       # Global theme + pacing
│   ├── segment_split.txt       # Recursive tree split analysis
│   └── modality_plan.txt       # Dual-track design instruction
│
├── render-engine/              # Isolated Remotion project
│   ├── src/
│   │   ├── Root.tsx            # Composition registration
│   │   ├── MainComposition.tsx  # Dual-track compositor
│   │   ├── LayoutRouter.tsx     # Routes to layout components
│   │   ├── layouts/            # 6 layout components
│   │   └── types.ts            # TypeScript schemas (mirrors Python)
│   └── public/                 # Assets copied during render phase
│
├── image-best-practices.md     # Image prompt writing guidelines
└── projects/<name>/
    ├── script.txt → audio.mp3 → script.srt
    ├── sentence_map.json       # Word-level timestamps
    ├── design_tree.json        # Fractal tree (debug artifact)
    ├── production_plan.json    # BRIDGE: timeline blueprint
    ├── assets/
    │   ├── scene_0_base.png    # AI-generated images
    │   └── ...
    └── output.mp4              # Final video
```

## Quick Start

### Prerequisites

- Python 3.10+
- Node.js 18+
- API keys in `secrets.json`:
  - `gemini_api_key` — Google Gemini (free tier works)
  - `elevenlabs_api_key` — ElevenLabs TTS (free tier works)
  - `huggingface_api_key` — (optional) HuggingFace image gen

### Running

```bash
# Full pipeline (skips TTS if audio/srt already exist)
python run.py all --project myproject

# Rebuild audio + SRT from cached TTS chunks (no API call)
python run.py rejoin  --project myproject

# Individual phases
python run.py tts     --project myproject    # Generate audio + SRT
python run.py divide  --project myproject    # Fractal scene tree
python run.py plan    --project myproject    # Dual-track design
python run.py images  --project myproject    # Generate images
python run.py render  --project myproject    # Composite video

# Skip LLM calls (uses fallbacks, for testing)
python run.py all --project myproject --skip-llm --workers 1
```

### Creating a New Project

1. Create `projects/yourname/script.txt` with your Bengali narration
2. Run `python run.py all --project yourname`
3. Find output at `projects/yourname/output.mp4`

## Key Design Decisions

### Why the LLM decides everything

Templates produce predictable content. LLMs produce *appropriate* content. The AI reads the script, understands whether this moment is solemn or energetic, poetic or factual, and designs accordingly. A verse reference gets a `verse_card` layout. An emotional plea gets `cinematic_body`. A logical argument gets `bullet_list`.

### Why images and text are decoupled

Images set mood. Text conveys structure. They serve different purposes and shouldn't be forced to change at the same moment. An image can persist for 20 seconds while 3 different text layouts appear on top — or no text at all during a powerful image-only moment.

### Why we use Remotion

Remotion gives the LLM a limitless canvas. Any React component, any CSS animation, any layout is possible. The LLM doesn't need to generate video frames — it generates *design specifications* that a deterministic renderer turns into pixels. This means:
- Render consistency (no glitchy AI video artifacts)
- Frame-perfect audio sync
- Multi-core parallel rendering
- Real text rendering (not hallucinated in images)

### Why Quranic verses are API-fetched

LLMs hallucinate. The Quran must be accurate. All Arabic verse text comes from `api.alquran.cloud` — a verified source. The LLM only detects WHERE verses are referenced in the script; the system fetches the actual text.

## Limitations & Future Work

- **Image generation**: Uses Pollinations.AI (free, rate-limited). HuggingFace FLUX provider is implemented but DNS-blocked on some networks. Better image APIs will improve quality.
- **LLM model**: Currently uses Gemini Flash-Lite (fast, cheap). Switching to Pro would improve creative direction quality. Built-in retry with exponential backoff handles 429 quota errors gracefully during long pipeline runs.
- **Max duration**: Tested up to ~8 minutes (466s). For 20-30 minute videos, the fractal tree recursion scales well but LLM call count increases linearly with segment count. Target ~15-25 segments per video.
- **Voice**: Currently Bengali female voice via ElevenLabs. Male voices and multi-speaker are possible with config changes.

## License

MIT
