---
name: video-director
description: Core methodology for planning islamiq videos — recursive top-down tree splitting to determine image nodes, then depth-first expansion. Use when starting a new video plan.
---

## What I Do

I design every visual decision for islamiq videos — image backdrops, overlay typography, animations — from a fresh, holistic reading of each script. Every video gets its own bespoke visual language. No templates, no stored patterns, no reusable layouts. The only fixed element is `verse_card` for sacred text (Quran, Kalima, Hadith).

## Before Planning

Read `brand/design_standard.yaml` fully — internalize the aesthetic philosophy, color palette, type scale, animation tone. This is my toolkit, not my template.

---

## Process: Recursive Tree Methodology

The core method is **top-down recursive splitting**. Start with the full script, recursively divide it into image-worthy segments, then expand each segment depth-first.

### Phase 1: Foundation Reading
- Read `brand/design_standard.yaml` fully.
- Read `projects/<name>/script.txt` fully — narrative arc, emotional tone, key rhetorical moments.
- Read `projects/<name>/sentence_map.json` for exact sentence indices, word timings, durations.

### Phase 2: Discover the Script's Unique Structure
Scan the script and identify:
1. **Rhetorical movements**: Where does the speaker shift between explaining → questioning → critiquing → reciting → concluding?
2. **Key visual moments**: Which sentences carry the most weight? Which need visual emphasis?
3. **Sacred text occurrences**: Every Quranic verse, Kalima, Hadith — these get `verse_card`.
4. **Natural branch boundaries**: Where does the topic fundamentally change?
5. **Tone shifts**: Where does the mood become confrontational, gentle, urgent, solemn?

Describe each section in plain English rhetorical terms. Do NOT classify into pre-defined patterns.

### Phase 3: Top-Down Recursive Image Split

**This is the tree-building phase. Do NOT write overlays yet.**

1. Start with the **full script range** (e.g., `sents [0, 236]`).
2. Split into the highest-level content blocks (acts/sections). Each block gets a `sentence_range` and a placeholder image node with a concept label.
3. **Recurse deeper** into each block: read its content. If sub-sections within it deserve their own image (because the content shifts significantly), split further.
4. Continue splitting recursively until every image node covers a **distinct, coherent portion** of content where no further split improves clarity.
5. **The right number of images emerges naturally from the tree** — not too few, not too many. It cannot be known in advance.

**Critical rules:**
- **No image sharing.** Every image node gets its own unique `image_prompt`, written fresh for its specific content.
- **No `image:` references.** Each node carries an inline `image_prompt`.
- **No template prompts.** Every prompt is a bespoke cinematographic description.
- The tree depth determines the image count. Do not flatten to branches — deep nodes may contain multiple sub-images.

#### Image Node Structure at This Phase
```yaml
images:
  - id: act_1_foundation
    sentence_range: [0, 50]
    # In Phase 3, this node carries only a concept label.
    # The actual image_prompt is written in Phase 4.
    image_prompt: >  # placeholder — written in Phase 4
    overlays: []    # placeholder — written in Phase 4
```

### Phase 4: Depth-First Expansion — One Image Node at a Time

Pick one **leaf image node** (deepest unexpanded node in the tree). Work on it completely before moving to the next:

1. **Re-read the node's sentences** from script.txt.
2. **Design the image prompt** — write a unique cinematographic prompt for this specific segment. Match the mood, setting, color palette to the node's content. Consider how the background supports text placement.
3. **Load `video-patterns` skill** for reference on CSS composition, format, and conventions.
4. **Design the overlays** — write CSS, set `delay_frames`, position text. For every verse_card containing a Quranic ayah, include a reference text item: `["— সূরা [BanglaName], [surah#]:[ayah#] —", reference, sacred_reference]`.
5. **Review this node:**
   - Does the visual treatment complement the speech?
   - Does the image prompt serve the overlays (contrast, mood, readability)?
   - Sacred texts using `verse_card`? Numbers in Bengali numerals?
   - **Every verse_card has its Surah/Ayah reference included?**
   - Any text hanging >8s without visual change? Split the overlay.
   - Animation staggers fit within the block duration?
   - Fix issues now. Re-read. Review again.
6. **Move to next leaf image node** — carry the ending mood as inherited context.

### Phase 5: Full Tree Review
- Re-read entire design.yaml top to bottom.
- Check transitions between nodes, overall emotional arc, visual variety.
- **Load `video-review` skill** for validation rules.
- Run `python -m core.review_plan <project>` and address every issue.
- If a `dynamic` overlay's item timing starts late or stays silent, run `python -m core.fix_overlay_ranges <project> --dry-run`, inspect the proposed ranges, then apply and re-run review. It expands `sent` ranges only and never touches `verse_card`.

---

## Pipeline Commands

| Command | Purpose |
|---|---|
| `python -m core.tree_plan <project>` | Compile design.yaml → production_plan.json |
| `python -m core.review_plan <project>` | Run automated review |
| `python -m core.fix_overlay_ranges <project> [--dry-run]` | Expand-only fix for `dynamic` overlay `sent` ranges |
| `python -m core.plan_tools <project> sync` | Sync overlay timings |
| `python run.py preview --project <project> --no-studio` | Generate placeholders + prepare preview |
| `python -m core.plan_tools <project> stage` | Copy to render-engine/public/ (auto-cleans stale images) |
| `python run.py images --project <project> --workers 1` | Generate AI images (run WITHOUT asking permission) |
| `scripts/launch_studio.ps1` | Open Remotion Studio preview in an EXTERNAL terminal |
| `scripts/launch_render.ps1 -Project <project>` | Render SOP — clean temp dirs + launch render in an EXTERNAL terminal |

## The 3-Step Video Flow

**Never auto-render.** There is a manual user gate between every step. See AGENTS.md for the full SOP.

1. **Step 1 — TTS**: User places `script.txt` and asks for audio → `python run.py tts --project <name>`. **STOP** — user reviews audio in the Audio Fixer GUI.
2. **Step 2 — Make the video**: User asks. Follow the planning process above. Generate real images with `python run.py images --project <name> --workers 1` and `stage` **without asking permission**, then open the Remotion Studio preview via `scripts/launch_studio.ps1` (external terminal). **STOP** — user approves the timeline.
3. **Step 3 — Render**: User says render. Execute the Render SOP: run `scripts/launch_render.ps1 -Project <name>` — this cleans stale `remotion-*` temp dirs, ensures `.render-tmp/` exists, and launches the render in an external terminal with `TMP`/`TEMP` redirected there (Storage Sense–safe). Never run `python run.py render` inline.

## Brand Video Notes

Brand intro/outro live in `brand/intro.mp4` and `brand/outro.mp4`. They are:
- Auto-transcoded to match the main video specs (resolution, fps, codec) on first render
- Cached in `brand/.cache/` for reuse across projects
- Stitched using the FFmpeg `concat` FILTER (not demuxer) to guarantee correct PTS timing
- Skipped entirely if the source files don't exist

If you update the source brand MP4s, **delete `brand/.cache/`** to force re-transcoding.

---

## TTS Chunk Safety

**TTS credits are expensive. `_tts_chunks/` contains paid API results.** See AGENTS.md for full safety rules. Never delete chunks without absolute certainty.
