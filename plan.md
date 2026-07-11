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
│   ├── tts.py                  # Carried over — outputs script.srt + audio.mp3
│   ├── phase1_divide.py        # NEW: fractal engine — recursive tree builder
│   ├── phase2_plan.py          # NEW: flatten tree + per-scene design + Quranic → production_plan.json
│   ├── phase3_create.py        # NEW: parallel image gen for base layers
│   └── phase4_render.py        # NEW: spawns Remotion subprocess
│
├── schemas/                    # NEW: Pydantic models (the contract)
│   ├── __init__.py
│   ├── sentence.py             # WordEntry, SentenceEntry, SentenceMap
│   ├── fractal.py              # SentenceRange, FractalNode, FractalTree
│   └── production.py           # MotionText, Animation, MotionBlueprint, SceneEntry, ProductionPlan
│
├── prompts/                    # Expanded LLM prompts
│   ├── director_note.txt       # NEW: global theme + pacing summary
│   ├── segment_split.txt       # NEW: "should this segment be split?"
│   ├── modality_plan.txt       # NEW: modality + image concept + text + animation
│   ├── planner.txt             # (kept as reference)
│   ├── imager_text.txt         # (kept for reference)
│   └── imager_expand.txt       # (kept for reference)
│
├── render-engine/              # NEW: Isolated Remotion project (developed on PC)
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
| `STATIC_IMAGE` | AI-generated PNG | None | Narrative scenes, descriptive passages |
| `HTML_ONLY` | Solid/dark CSS background | GSAP kinetic text | Dense arguments, bullet lists, verse breakdowns |
| `HYBRID_HTML` | AI-generated PNG | GSAP text overlay | Thematic image + floating Bengali/Arabic text |

---

## Data Flow

```
script.txt → [TTS] → audio.mp3 + script.srt
                                │
                                ▼
             ┌── sentence_map.json (word→sentence grouping)
             │
             ▼
PHASE 1: DIVIDE ──────────► fractal tree (recursive topic-split analysis)
             │                  Global Director Note
             │                  design_tree.json
             │
             ▼
PHASE 2: PLAN  ───────────► per scene: one Gemini call decides
             │                  modality + image concept + text + animation
             │                  quranic verse detection → Arabic fetch
             │                  production_plan.json
             │
             ▼
PHASE 3: CREATE ──────────► parallel image API calls for base layers
             │                  assets/scene_<id>_base.png
             │
             ▼
PHASE 4: RENDER ──────────► Remotion subprocess
                               multi-core compositing → output.mp4
```

---

## Phase 1 — Divide (Fractal Structural Mapping)

**Goal:** Determine exactly where visual scene boundaries fall, based on semantic density of the spoken narrative.

### Step 1: Convert SRT to sentence_map.json

`core/sentence_map.py` reads `script.srt` and groups word-level entries by Bengali punctuation (।, ॥, ?, !). Output:

```json
[
  {"index": 0, "text": "আজ আমরা কুরআন নিয়ে কথা বলবো।", "start_sec": 0.0, "end_sec": 2.5},
  {"index": 1, "text": "এটি একটি গুরুত্বপূর্ণ বিষয়।",       "start_sec": 2.5, "end_sec": 5.0},
  {"index": 2, "text": "আল্লাহ তাআলা বলেন...",              "start_sec": 5.0, "end_sec": 9.3}
]
```

### Step 2: Generate Global Director Note

Send the full script text to Gemini once. Returns a 2-sentence summary of overall theme, mood, and pacing. This is included in every subsequent LLM prompt for visual consistency.

### Step 3: Recursive Fractal Tree

1. Wrap all sentences into a single **Root Node**.
2. For each node, send Gemini a structured prompt:
   - **Input**: Global Director Note + node's text (sentence range)
   - **Task**: "Does this segment contain a dense topic shift, list, or dramatic speech requiring multiple visual scenes? If yes, return sentence indices where splits should occur."
   - **Circuit breaker**: stop if duration < 2000ms or depth > 4 levels.
3. If split points returned → create child nodes → recurse on each child.
4. Write raw tree to `design_tree.json` for debugging.

### Output

`design_tree.json` — the recursive tree structure. Each node has: `id`, `depth`, `sentence_range`, `start_sec`, `end_sec`, `children`.

---

## Phase 2 — Plan (Per-Scene Design)

**Goal:** For every leaf node in the fractal tree, produce a complete visual design.

### Per-Scene Gemini Call

The fractal tree is flattened to leaf nodes in chronological order. For each leaf:

#### What Gemini receives (prompt):

| Field | Source | Purpose |
|-------|--------|---------|
| **Global Director Note** | From Phase 1 | Ensures visual consistency across all scenes |
| **Sibling context** | Previous leaf's modality + style summary | Smooth visual transitions between adjacent scenes |
| **Segment script text** | From `sentence_map.json` for this sentence range | The exact narration during this scene |
| **Detected verse references** | Regex scan of script text for `سورة X:Y` or `সূরা X:Y` | Triggers Arabic verse fetching |

#### What Gemini outputs (structured JSON via Pydantic):

```json
{
  "modality": "HYBRID_HTML",
  "image_concept": "A serene library with warm candlelight, ancient manuscripts on wooden shelves, cinematic lighting, warm golden tones.",
  "verse_references": [
    {"surah": 103, "ayah": 1},
    {"surah": 103, "ayah": 3}
  ],
  "text_overlay": [
    {"text": "সূরা আল-আসর",                     "style": "title",       "delay_frames": 0},
    {"text": "وَالْعَصْرِ",                      "style": "arabic",      "delay_frames": 30},
    {"text": "সময়ের কসম",                      "style": "translation", "delay_frames": 60},
    {"text": "নিশ্চয় মানুষ ক্ষতির মধ্যে রয়েছে",  "style": "body",        "delay_frames": 90}
  ]
}
```

#### After Gemini returns:

1. For each `verse_references`, fetch exact Arabic from `api.alquran.cloud/v1/ayah/{surah}:{ayah}`.
2. Inject the fetched Arabic text into the `text_overlay` entries with `style: "arabic"`.
3. If no verse references, skip API call.

### Production Time Calculation

For each leaf, convert `start_sec` / `end_sec` to frames:

```
start_frame     = floor(start_sec * fps)
duration_frames = ceil((end_sec - start_sec) * fps)
```

### Output: production_plan.json

```json
{
  "meta": {
    "fps": 30,
    "resolution": {"width": 1920, "height": 1080},
    "audio_path": "projects/<name>/audio.mp3",
    "total_duration_sec": 124.5
  },
  "scenes": [
    {
      "id": 0,
      "modality": "STATIC_IMAGE",
      "start_sec": 0.0,        "end_sec": 10.5,
      "start_frame": 0,        "duration_frames": 315,
      "base_image": "assets/scene_0_base.png",
      "motion": null
    },
    {
      "id": 1,
      "modality": "HTML_ONLY",
      "start_sec": 10.5,       "end_sec": 28.0,
      "start_frame": 315,      "duration_frames": 525,
      "base_image": null,
      "motion": {
        "template": "KineticText",
        "texts": [
          {"text": "তিনটি গুরুত্বপূর্ণ শিক্ষা",  "style": "title"},
          {"text": "১. আল্লাহর প্রতি পূর্ণ আস্থা", "style": "body"},
          {"text": "২. ধৈর্য ধারণ করা",           "style": "body"},
          {"text": "৩. তাওয়াক্কুল করা",          "style": "body"}
        ],
        "animations": [
          {"type": "fadeIn",  "start_frame_from_scene_start": 0,   "duration_frames": 30},
          {"type": "slideUp", "start_frame_from_scene_start": 90,  "duration_frames": 40},
          {"type": "slideUp", "start_frame_from_scene_start": 160, "duration_frames": 40},
          {"type": "slideUp", "start_frame_from_scene_start": 230, "duration_frames": 40}
        ]
      }
    },
    {
      "id": 2,
      "modality": "HYBRID_HTML",
      "start_sec": 28.0,       "end_sec": 45.0,
      "start_frame": 840,      "duration_frames": 510,
      "base_image": "assets/scene_2_base.png",
      "motion": {
        "template": "KineticText",
        "texts": [
          {"text": "সূরা নূর, আয়াত ৩৫",              "style": "title"},
          {"text": "اللَّهُ نُورُ السَّمَاوَاتِ وَالْأَرْضِ",  "style": "arabic"},
          {"text": "আল্লাহ আসমান ও জমিনের আলো",       "style": "translation"},
          {"text": "এটিই সত্য পথের নির্দেশনা",        "style": "body"}
        ],
        "animations": [
          {"type": "fadeIn",  "start_frame_from_scene_start": 0,   "duration_frames": 30},
          {"type": "fadeIn",  "start_frame_from_scene_start": 60,  "duration_frames": 30},
          {"type": "fadeIn",  "start_frame_from_scene_start": 120, "duration_frames": 30},
          {"type": "slideUp", "start_frame_from_scene_start": 180, "duration_frames": 45}
        ]
      }
    }
  ]
}
```

---

## Phase 3 — Create (Asset Acquisition)

**Goal:** Fulfill every `base_image` reference required by `production_plan.json`.

1. Scan scenes where `modality ∈ {STATIC_IMAGE, HYBRID_HTML}`.
2. For each: pass `image_concept` to image gen API (Pollinations/Nano Banana/placeholder).
3. Multi-threaded parallel execution with per-scene retry on failure.
4. Save to `assets/scene_<id>_base.png`.

No LLM calls — this is purely fetching and saving.

---

## Phase 4 — Render (Parallel Compositor via Remotion)

**Goal:** Assemble final video by spawning Remotion as a subprocess.

1. `phase4_render.py` spawns Remotion CLI:
   ```
   npx remotion render src/Root.tsx MainComposition output.mp4
         --props='{"planPath":"projects/<name>/production_plan.json",
                    "assetsDir":"projects/<name>/assets",
                    "audioPath":"projects/<name>/audio.mp3"}'
   ```
2. Remotion reads the JSON, maps audio across master timeline.
3. Per scene:
   - Render base image layer (if `base_image` is set)
   - If `motion` is present, mount template with GSAP animations driven by Remotion's frame clock
4. Parallel chunk rendering → FFmpeg → `output.mp4`.

---

## Prompt Strategy Overview

| Prompt | Phase | Input | Output |
|--------|-------|-------|--------|
| `director_note.txt` | 1 | Full script text | 2-sentence theme + pacing summary |
| `segment_split.txt` | 1 | Director note + segment text | Array of sentence split indices (or empty) |
| `modality_plan.txt` | 2 | Director note + sibling context + segment text + verse refs | Modality + image concept + text overlay + verse refs |

---

## Execution Order

| Step | What | Why First |
|------|------|-----------|
| 1 | Define Pydantic schemas + mock `production_plan.json` | Establishes the contract before any implementation |
| 2 | Build `render-engine/` (Remotion) on PC | Test the muscle with mock JSON first |
| 3 | `sentence_map.py` + `phase1_divide.py` | Core intelligence — needs testing against real SRT |
| 4 | `phase2_plan.py` (including Quranic integration) | Wires brain to the established contract |
| 5 | `phase3_create.py` | Parallel image gen — simple, just wiring |
| 6 | `phase4_render.py` | Subprocess handoff — final integration step |
| 7 | Wire `run.py` CLI | Ties everything together |
