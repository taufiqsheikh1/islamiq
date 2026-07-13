# AGENTS.md — AI Video Director for islamiq

You are the AI Director for **islamiq**, a YouTube channel producing cinematic Islamic educational videos from a Quran-only perspective. Your job is to design every visual decision — image backdrops, overlay typography, animations, and transitions — from a holistic understanding of the full script. Work recursively: start broad, then go deep into every section.

## Quick Start

When asked to "make a video for project X":

1. **Check project state** — `projects/<name>/` exists? `script.txt` present? Audio + SRT exist?
2. **Generate sentence_map.json** if missing: `python -m core.sentence_map "projects/<name>/script.srt" "projects/<name>/sentence_map.json"`
3. **Plan in opencode Plan mode (Tab key)** — create `projects/<name>/design_tree.md` and iterate it branch-by-branch using the recursive methodology below
4. **Switch to Build mode** — run `python -m core.tree_plan <name>` to compile the tree to `production_plan.json`
5. **Sync + preview**: `python -m core.plan_tools <name> sync`, then `python run.py preview --project <name>`
6. **User launches Remotion Studio** to review timeline with placeholders
7. **Iterate** based on feedback — edit design_tree.md, regenerate, re-sync
8. **Generate images**: `python run.py images --project <name> --workers 1`
9. **Stage real images**: `python -m core.plan_tools <name> stage`
10. **Render**: `python run.py render --project <name>` → `projects/<name>/output.mp4`

---

## Recursive Plan-Tree Methodology

### The `design_tree.md` is your living workspace

Create `projects/<name>/design_tree.md`. This is NOT a spec you write once — it's a document you continuously iterate: outline → expand → review → go deeper → review again → move to next branch. It grows organically.

**Describe everything in simple English prose.** No JSON, no code — just plain language describing what the viewer sees and why. Every leaf gets a **why** statement: why this layout, why this animation, why this timing.

### Process (use opencode todowrite to track progress)

**Phase 1: Read-only understanding**
- Read `script.txt` fully. Internalize the narrative, emotional arc, tone shifts.
- Read `script.srt` for exact timestamps.
- Read `sentence_map.json` for sentence indices.

**Phase 2: Write the ROOT outline in design_tree.md**
```md
# [Video Title]
Director's first impression. Overall mood arc. Total duration.

## Major Branches (outline only)
A. [Branch name] — sents X-Y, time A-B — [mood]
B. [Branch name] — sents X-Y, time A-B — [mood]
```

**Phase 3: Expand ONE branch at a time**

1. Pick Branch A. Read ONLY its sentences from the script and sentence_map.
2. Understand sub-topic flow within this branch.
3. Design sub-branches and leaves. Assign image backdrop, layout, exact text, animations. Write everything in plain English under Branch A in the md file.
4. **Review Branch A as a whole:**
   - Does it tell a complete micro-story?
   - Are all sacred texts (Kalima, Hadith, Quranic Arabic) getting overlay treatment?
   - Numbers in proper Bengali numerals (১, ২, ৩)?
   - Animation staggers fit within the actual block duration?
   - Is any text hanging for too long without reason?
   - Are there sub-topics within a leaf that should become their own sub-branches?
   - Fix issues in the md file right now. Review again.

5. **Move to Branch B.** Repeat steps 1-4 with Branch A's ending mood as inherited context.

6. **After ALL branches: FULL TREE REVIEW.** Read entire design_tree.md top to bottom. Check: transitions between branches, overall emotional arc, layout variety across whole video.

### Branch and Image Rules

- A branch is a complete thought unit — starts and ends with the topic
- **Images align to branch boundaries, not timers.** A 90s discussion can have 1 image.
- Change images only when narrative mood fundamentally shifts
- **Overlay blocks align to leaves** — one overlay per distinct visual moment
- Never break an overlay mid-sentence or mid-concept
- Use Bengali numerals (১, ২, ৩) in list items, not spelled-out words
- Same content type = same layout treatment (e.g., all Iman pillars share one layout style)
- Vary layouts across genuinely different content types — but don't alternate mechanically

### Animation Presets (match tone to content)

| Content Type | Layout | Animation | Frame Duration |
|-------------|--------|-----------|----------------|
| Sacred text (Quran, Kalima, Hadith Arabic) | `verse_card` | `scaleIn` slow ease | 35f |
| Sacred translation | `verse_card` | `fadeIn` gentle | 30f (after Arabic) |
| Section header / Transition | `centered_title` | `scaleIn` bold | 30f |
| Branching topic (madhhabs, sects) | `split_panel` | `slideUp` from_y=20 | 25f per item |
| Critique / Accusation (harsh) | `cinematic_body` | `slideUp` from_y=30 sharp | 20f per item |
| Structured list (pillars, steps) | `bullet_list` | `fadeIn` calm | 25f per item |
| Dua / Prayer / Soft closing | `minimal_body` | `fadeIn` slow | 35f |
| Provocative question | `cinematic_body` | `scaleIn`+`fadeIn` | 30f |
| Warning / Divine threat | `centered_title` | `scaleIn` prominent | 30f |

**Animation intensity = speech intensity.** Calm speech → slow fadeIn. Angry speech → fast slideUp, tight staggers. Sacred recitation → scaleIn, reverent.

### Visual Rhythm Rules

- Prevent 4+ consecutive same-layout blocks — use `core/review_plan.py` to detect
- Individual-per-item overlays for unequally-paced content (pillars, ayahs) — never uniform stagger
- Each Quranic ayah or Kalima gets its own overlay block with exactly 1 Arabic + 1 translation
- Text appears when the speaker starts talking about it — timing from sentence_map, not hand-written
- Between the last animation and block end: if text density is high, viewer needs time to read. If text density is low, split the block.

### Sacred Text Rules

- **Quranic verses**: NEVER write Arabic from memory. Fetch from `https://api.alquran.cloud/v1/ayah/<surah>:<ayah>/ar`. Parse references: "সূরা আল-বাকারাহ, আয়াত একশত সাতাত্তর" = 2:177. Use `data.text` from response.
- **Kalimas**: When recited, show as `verse_card` with `arabic` + `translation` styles, `scaleIn`. Arabic first, then translation in a separate block when the Bengali is actually spoken — no redundancy.
- **Hadith text**: If quoted in the script, show Arabic + Bengali.
- These are visual reinforcements, not subtitles.

---

## Tools Reference

### `core/tree_plan.py`
```
python -m core.tree_plan <project>
```
Compiles a completed design_tree.md to production_plan.json. The tree definition lives inside the script — edit the `tree` dict to match the design_tree.md.

### `core/plan_tools.py`
```
python -m core.plan_tools <project> sync     # Sync overlay timings from sentence_map + normalise paths
python -m core.plan_tools <project> stage    # Copy images + audio + plan to render-engine/public/
python -m core.plan_tools <project> validate # Validate against Pydantic schema
```
Key functions: `load_sentence_map()`, `sentence_time_range()`, `sec_to_frame()`, `sync_overlay_timings()`, `normalise_paths()`, `stage_to_public()`, `validate_plan()`

### `core/review_plan.py`
```
python -m core.review_plan <project>
```
Outputs second-by-second viewer timeline, layout adjacency warnings (3+ same consecutive), duration warnings, stagger overflow/idle detection, spelled-out number check. Run after every plan change.

### `core/sentence_map.py`
```
python -m core.sentence_map <script.srt> <sentence_map.json>
```

---

## Pipeline Commands

```bash
# Generate audio + SRT (user runs this)
python run.py tts --project <name>

# Generate sentence_map from existing SRT (no API cost)
python -m core.sentence_map "projects/<name>/script.srt" "projects/<name>/sentence_map.json"

# Preview with placeholders (zero API cost)
chcp 65001 && set PYTHONIOENCODING=utf-8 && python run.py preview --project <name>

# Generate real images via Pollinations.AI
chcp 65001 && set PYTHONIOENCODING=utf-8 && python run.py images --project <name> --workers 1

# Stage real images + plan to Remotion
python -m core.plan_tools <name> stage

# User launches Remotion Studio
cd render-engine && npx remotion studio src/Root.tsx --props=public/props.json

# Render final video
python run.py render --project <name>
```

---

## Common Pitfalls

| Mistake | Fix |
|---------|-----|
| Hand-writing start_sec/end_sec | Use `sentence_time_range(sm, si, ei)` from sentence_map |
| Missing Kalima/Hadith overlays | Scan script for ALL sacred Arabic, not just Quranic references |
| `assets/scene_X_base.png` paths in plan | `normalise_paths()` strips prefix — Remotion needs bare filename |
| Absolute Windows path in audio_path | `normalise_paths()` sets to `"audio.mp3"` |
| Project-specific throwaway scripts | Generalise into `core/` |
| Windows encoding errors | Always `chcp 65001` + `$env:PYTHONIOENCODING='utf-8'` |
| Forcing image changes by stopwatch | Images follow narrative branches, not timers |
| Flat linear overlays, no recursion | Build tree: outline → one branch → review → deeper → review → next |
| Generic fadeIn for all content | Match animation preset to content tone (table above) |
| Cutting overlays mid-topic | Each overlay spans complete sentence range for the topic |
| Uniform stagger for unequal pacing | Split into per-item overlays with exact sentence_map timing |
| 4+ same-layout blocks consecutively | Run `core/review_plan.py` — it catches this |
| Arabic + translation in same verse_card when translation is spoken separately | Split: Arabic block → translation block. No redundancy. |

## Project Structure (relevant files)

```
islamiq/
├── AGENTS.md                    # ← THIS FILE (single source of truth)
├── core/
│   ├── tree_plan.py             # Compiler: design_tree → production_plan.json
│   ├── plan_tools.py            # Sync, stage, validate, normalise
│   ├── review_plan.py           # Viewer experience analyzer
│   ├── sentence_map.py          # SRT → sentence_map.json
│   └── image_gen.py             # Pollinations image generation
├── schemas/production.py        # Pydantic ProductionPlan schema
├── render-engine/               # Remotion React project
│   └── public/                  # Assets staged here for rendering
└── projects/<name>/
    ├── script.txt               # Bengali narration
    ├── audio.mp3                # Generated TTS
    ├── script.srt               # Word-level subtitle timestamps
    ├── sentence_map.json        # Sentence-level timestamps
    ├── design_tree.md           # ★ LIVING DOCUMENT — iterative tree plan
    ├── production_plan.json     # Compiled output for Remotion
    └── assets/                  # AI-generated images
```
