# islamiq

An **AI-directed video production pipeline** for Bengali Islamic educational content. A capable AI agent acts as creative director, cinematographer, and motion designer — designing every visual decision from a holistic understanding of the entire script.

## Vision

Most video generation tools are rigid templates: text goes in, slides come out. islamiq is different. The AI reads the full narration, understands its emotional and thematic arc, and designs a cinematic experience — not subtitles on slides. It chooses when to show a contemplative image, when to let text speak, and when the screen should breathe with nothing at all.

## Architecture: AI Director + Render Engine

```
┌──────────────────────────────────────────────────┐
│  THE DIRECTOR (AI Agent)                         │
│  Reads full script. Makes all creative choices.  │
│  Writes production_plan.json directly.           │
│  Zero cost. Zero API calls for planning.         │
├──────────────────────────────────────────────────┤
│  THE STORE (Disk JSON)                           │
│  production_plan.json = single source of truth.  │
│  Bridge between AI planning and Node render.     │
├──────────────────────────────────────────────────┤
│  THE MUSCLE (Remotion + React)                   │
│  Composites frames at 30fps. Multi-core render.  │
│  Zero knowledge of WHY a design choice was made. │
└──────────────────────────────────────────────────┘
```

## How It Works

### Phase 0: TTS (Text-to-Speech)

`script.txt` -> ElevenLabs voice synthesis -> `audio.mp3` + `script.srt` (word-level timestamps) + `sentence_map.json`.

### Phase 1: AI Plan (Creative Direction)

The AI reads `sentence_map.json`, which contains every sentence with precise start/end timestamps. From a single holistic pass, it designs two independent parallel tracks:

- **Image Track**: Cinematic AI-generated images as thematic backdrops. Images typically span 20-60 seconds, changing only when the narrative mood fundamentally shifts. The AI writes rich cinematic concepts with primary subject, environment, mood, lighting, composition, color palette, style, and quality.

- **Overlay Track**: Typography blocks that appear when the AI decides text adds value. The AI selects from 6 layout types (`centered_title`, `verse_card`, `bullet_list`, `cinematic_body`, `split_panel`, `minimal_body`) and designs staggered animations per text element. Text is sparse and deliberate — not a subtitle track.

These tracks are independent: an image can persist through multiple overlay changes, or a segment can be image-only or text-only.

All frame-level timing is resolved from sentence indices, ensuring frame-perfect audio sync without the AI needing to compute frame numbers manually.

Quranic verse references are detected via regex, and **authentic Arabic text is fetched from api.alquran.cloud** — never hallucinated.

### Phase 2: Preview (Timeline Review)

Before spending any image generation credits, you can review the entire video plan:

1. Mood-colored placeholder images are generated (zero API cost, ~3 seconds)
2. Everything is staged in the Remotion render engine
3. Remotion Studio launches — you can scrub the timeline, check layouts, verify timing, and see all animations with audio sync
4. If changes are needed, the AI edits `production_plan.json` and you re-preview
5. When satisfied: proceed to real image generation

### Phase 3: Images (AI Generation)

The image concepts from the plan are sent to Pollinations.AI (FLUX model) for AI image generation. Generated with `enhance=true` and quality prefixes for consistent results. Falls back to placeholders if the API is unavailable.

### Phase 4: Render (Remotion Compositing)

The production plan JSON is handed to a Remotion (React) project which composites both tracks at 1080p 30fps:
- Image track: manual absolute layers with opacity-based crossfades + subtle Ken Burns zoom
- Overlay track: Sequenced layout components with fade/slide/scale animations
- Audio track: perfectly synced narration

Chrome headless shell renders all frames -> FFmpeg encodes -> `output.mp4`.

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
│   ├── sentence_map.py         # SRT -> word-timed sentences
│   ├── elevenlabs.py           # ElevenLabs TTS wrapper
│   ├── chunker.py              # Bengali script chunker
│   ├── audio_join.py           # Audio concatenation + SRT merging
│   └── image_gen.py            # Pollinations / HuggingFace image gen
│
├── pipeline/                   # Phase managers
│   ├── tts.py                  # Phase 0: TTS
│   ├── preview.py              # Phase 2: Preview + Remotion Studio
│   ├── phase3_create.py        # Phase 3: Image generation
│   └── phase4_render.py        # Phase 4: Remotion handoff
│
├── schemas/                    # Pydantic schemas (the contract)
│   ├── sentence.py             # WordEntry, SentenceEntry, SentenceMap
│   └── production.py           # ImageLayer, OverlayBlock, ProductionPlan
│
├── render-engine/              # Isolated Remotion project
│   ├── src/
│   │   ├── Root.tsx            # Composition registration
│   │   ├── MainComposition.tsx # Dual-track compositor
│   │   ├── LayoutRouter.tsx    # Routes to layout components
│   │   ├── layouts/            # 6 layout components
│   │   └── types.ts            # TypeScript schemas (mirrors Python)
│   └── public/                 # Assets copied during preview/render
│
└── projects/<name>/
    ├── script.txt
    ├── audio.mp3
    ├── script.srt
    ├── sentence_map.json       # Word-level timestamps
    ├── production_plan.json    # BRIDGE: full timeline blueprint
    ├── assets/
    │   └── scene_*.png         # AI-generated images
    └── output.mp4              # Final video
```

## Quick Start

### Prerequisites

- Python 3.10+
- Node.js 18+
- API keys in `secrets.json`:
  - `elevenlabs_api_key` — ElevenLabs TTS
  - `huggingface_api_key` — (optional) HuggingFace image gen
- An AI agent (like opencode) for creative direction

### Running

```bash
# Step 1: Generate audio + sentence map
python run.py tts --project myproject

# Step 2: AI plans the video (tell the AI "plan this project")
python run.py ai-plan --project myproject

# Step 3: Preview with placeholders + Remotion Studio
python run.py preview --project myproject

# Step 4: Generate real images
python run.py images --project myproject

# Step 5: Render final video
python run.py render --project myproject

# Full pipeline with review pauses
python run.py all --project myproject
```

### Creating a New Project

1. Create `projects/yourname/script.txt` with your Bengali narration
2. Run `python run.py tts --project yourname`
3. Tell the AI: "Plan the video for project 'yourname'"
4. Run `python run.py preview --project yourname` to review
5. When satisfied: `python run.py images --project yourname && python run.py render --project yourname`

## Key Design Decisions

### Why the AI director replaces LLM planning

A capable AI agent can read the entire script holistically and make creative decisions with full context — unlike a small LLM (Gemini Flash-Lite) that processes fragmented segments through a fractal tree. The AI:
- Understands Bengali narrative structure directly, not through English-prompted approximation
- Maintains perfect visual consistency across the entire video
- Writes richer, more specific image concepts
- Can validate its own output and iterate instantly
- Costs nothing for the planning phase

### Why images and text are decoupled

Images set mood. Text conveys structure. They serve different purposes and shouldn't be forced to change at the same moment. An image can persist for 20 seconds while 3 different text layouts appear on top — or no text at all during a powerful image-only moment.

### Why we use Remotion

Remotion gives the director a limitless canvas. Any React component, any CSS animation, any layout is possible. The AI doesn't generate video frames — it generates *design specifications* that a deterministic renderer turns into pixels. This means:
- Render consistency (no glitchy AI video artifacts)
- Frame-perfect audio sync
- Multi-core parallel rendering
- Real text rendering (not hallucinated in images)

### Why Quranic verses are API-fetched

AIs can hallucinate. The Quran must be accurate. All Arabic verse text comes from `api.alquran.cloud` — a verified source. The AI only detects WHERE verses are referenced in the script; the system fetches the actual text.

## Limitations & Future Work

- **Image generation**: Uses Pollinations.AI (free, rate-limited). HuggingFace FLUX provider is available as an alternative.
- **AI planning**: Requires a capable AI agent in the loop. Without one, the pipeline needs manual `production_plan.json` authoring.
- **Max duration**: Tested up to ~8 minutes. For 20-30 minute videos, the timeline scales linearly.
- **Voice**: Currently Bengali female voice via ElevenLabs. Male voices and multi-speaker are possible with config changes.

## License

MIT
