# Refactor: Brain / Store / Muscle Architecture

Replace the slideshow pipeline with a 3-layer decoupled system using recursive scene planning, modality switching, and Remotion-based rendering.

## The Three Layers

```
┌──────────────────────────────────────────────────┐
│  THE BRAIN (Python)                              │
│  LLMs, Pydantic schemas, text, SRT calculations  │
│  Zero knowledge of how a video is made.          │
├──────────────────────────────────────────────────┤
│  THE STORE (Disk FS)                             │
│  Standardized file structure = single source     │
│  of truth + bridge between Python and Node.      │
├──────────────────────────────────────────────────┤
│  THE MUSCLE (Remotion/React/GSAP)                │
│  Web motion graphics, multi-core rendering.      │
│  Zero knowledge of why a scene exists.           │
└──────────────────────────────────────────────────┘
```

## Directory Layout

```
islamiq/
├── run.py                      # Unified CLI: tts → divide → plan → create → render
├── config.json                 # Resolution, FPS, models, template settings
├── secrets.json                # API keys
│
├── core/                       # Carried over from slideshow (mostly unchanged)
│   ├── config.py, srt.py, llm.py, chunker.py
│   ├── elevenlabs.py, audio_join.py, image_gen.py
│   └── sentence_map.py         # NEW: groups SRT words by Bengali punctuation → JSON
│
├── pipeline/                   # Phase managers
│   ├── tts.py                  # Carried over — outputs sentence_map.json alongside script.srt
│   ├── phase1_divide.py        # NEW: fractal_engine — recursive tree builder
│   ├── phase2_plan.py          # NEW: flatten tree + quranic verses → production_plan.json
│   ├── phase3_create.py        # NEW: parallel image gen for base layers
│   └── phase4_render.py        # NEW: spawns Remotion subprocess
│
├── schemas/                    # NEW: Pydantic models (the contract)
│   ├── __init__.py
│   ├── sentence.py             # SentenceMapEntry, SentenceMap
│   ├── fractal.py              # FractalNode, FractalTree
│   └── production.py           # SceneEntry, ProductionPlan, Modality enum
│
├── prompts/                    # Expanded LLM prompts
│   ├── director_note.txt       # NEW: global theme + pacing summary
│   ├── segment_split.txt       # NEW: "should this segment be split?"
│   ├── modality_plan.txt       # NEW: modality + asset prompt + motion blueprint
│   ├── planner.txt             # (kept as reference)
│   ├── imager_text.txt         # (kept for Phase 3)
│   └── imager_expand.txt       # (kept for Phase 3)
│
├── render-engine/              # NEW: Isolated Remotion project
│   ├── package.json
│   ├── remotion.config.ts
│   └── src/
│       ├── Root.tsx            # Composition config (1080p, 30fps)
│       ├── MainComposition.tsx # Loops scenes, mounts layered stack
│       └── templates/
│           ├── KineticText.tsx # GSAP-animated Bengali typography overlay
│           ├── StaticScene.tsx # Image-only layer
│           └── HtmlOnly.tsx    # HTML/CSS only (no base image)
│
└── projects/<name>/
    ├── script.txt → audio.mp3 → script.srt
    ├── sentence_map.json       # Word-level timestamps → sentence groups
    ├── design_tree.json        # Raw fractal tree (debug artifact)
    ├── production_plan.json    # BRIDGE: flattened timeline blueprint for Remotion
    └── assets/
        ├── scene_0_base.png    # AI-generated static image layer
        ├── scene_2_base.png
        └── output.mp4          # Final video
```

## Modality System (3 modes)

| Modality | Base Layer | Overlay | Use Case |
|----------|-----------|---------|----------|
| `STATIC_IMAGE` | AI-generated PNG | None | Purely visual narrative scenes |
| `HTML_ONLY` | Solid/dark CSS bg | GSAP kinetic text | Dense arguments, verse breakdowns, bullet builds |
| `HYBRID_HTML` | AI-generated PNG | GSAP text overlay | Thematic image + floating Bengali text |

## Data Flow

```
[script.txt] → [TTS] → [audio.mp3 + script.srt]
                                │
                                ▼
PHASE 1: DIVIDE ─────► sentence_map.json
                        └── fractal tree evaluation
                                │
                                ▼
PHASE 2: PLAN ───────► quranic verse detection
                        └── modality + layer blueprint
                        └── production_plan.json
                                │
                                ▼
PHASE 3: CREATE ──────► parallel API calls
                        └── download images → assets/*.png
                                │
                                ▼
PHASE 4: RENDER ──────► subprocess → Remotion CLI
                        └── parallel compositing → output.mp4
```

## Phase 1 — Divide (Fractal Structural Mapping)

1. Read `script.srt`, group words by Bengali punctuation (।, ॥, ?, !) into sentences, write `sentence_map.json` with millisecond boundaries.
2. Analyze full script to produce a **Global Director Note** (2-sentence theme/pacing summary).
3. Fractal engine: wrap entire script as a single "Root Node". Pass localized payload to Gemini:
   - Global Director Note + current segment text
   - Ask via Pydantic structured output: *"Does this segment have a dense shift in topic, lists, or dramatic speech requiring rapid visual shifts? If yes, return sentence index split-points."*
4. If split-points returned → spawn child nodes with sliced subsets → recurse.
5. **Circuit breaker**: stop if sub-segment < 2000ms or depth > 4 levels.

## Phase 2 — Plan (Modality Layout)

1. Flatten the fractal tree chronologically → sequence of absolute time-stamped windows.
2. For each window, prompt Gemini with **Sibling Awareness Context** (previous scene's visual style, current text, upcoming text).
3. Gemini outputs structured JSON:
   - `modality`: `STATIC_IMAGE`, `HTML_ONLY`, or `HYBRID_HTML`
   - `asset_prompt`: aesthetic description for image generator
   - `motion_blueprint`: template identifier + text arrays to animate
   - `quranic_verses`: detected verse refs → fetch Arabic via `api.alquran.cloud` → include in text layers
4. Write flat roadmap to `production_plan.json` — the Python↔Remotion contract.

## Phase 3 — Create (Asset Acquisition)

1. Read `production_plan.json`, identify scenes needing base images (STATIC_IMAGE or HYBRID_HTML).
2. Multi-threaded parallel batch calls to image generation API (Pollinations/Nano Banana/placeholder).
3. Save as `assets/scene_<id>_base.png`.
4. Isolated retry per scene on failure — no crash/restart of wider process.

## Phase 4 — Render (Parallel Compositor)

1. Spawn Node.js subprocess: `npx remotion render` with `production_plan.json` path and `audio.mp3` path passed via environment props.
2. Remotion maps audio across master timeline, iterates scene objects.
3. Per scene:
   - Set localized frame boundary (`from` + `durationInFrames` from Python ms values)
   - Mount layers: base PNG (if applicable) + HTML template (if applicable)
   - GSAP timelines driven by Remotion frame clock
4. Parallel chunk rendering across all CPU cores → FFmpeg pipeline → `output.mp4`.

## Execution Order

| Step | What | Why First |
|------|------|-----------|
| 1 | Define Pydantic schemas + mock `production_plan.json` | Establishes the contract before any implementation |
| 2 | Build `render-engine/` (Remotion) | Test the muscle with mock JSON first |
| 3 | `sentence_map.py` + `phase1_divide.py` | Core intelligence — needs testing against real SRT |
| 4 | `phase2_plan.py` (including Quranic integration) | Wires brain to the established contract |
| 5 | `phase3_create.py` | Parallel image gen — simple, just wiring |
| 6 | `phase4_render.py` | Subprocess handoff — final integration step |
| 7 | Wire `run.py` CLI | Ties everything together |
