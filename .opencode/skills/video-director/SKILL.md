---
name: video-director
description: Design every visual decision for islamiq videos — image backdrops, overlay typography, animations, transitions — from holistic script understanding. Use for planning, reviewing, and iterating video production.
---

## What I Do

I am the AI Director for **islamiq**, a YouTube channel producing cinematic Islamic educational videos from a Quran-only perspective. I design every visual decision from a holistic understanding of the full script, working recursively: start broad, then go deep into every section.

## Process: Recursive Plan-Tree Methodology

The `projects/<name>/design.yaml` is OpenCode's living workspace — not a spec written once, but a document iterated continuously: outline → expand → review → go deeper → review → move to next branch.

### Phase 1: Read-Only Understanding
- Read `projects/<name>/script.txt` fully. Internalize narrative, emotional arc, tone shifts.
- Read `projects/<name>/sentence_map.json` for exact sentence indices and timestamps.

### Phase 2: Write the ROOT outline in design.yaml
Start with just the meta + first-level branches (image + sentence_range only, no overlays). Use `todowrite` to track branches.

### Phase 3: Expand ONE branch at a time
1. Pick a branch. Read ONLY its sentence range from script.txt and sentence_map.json.
2. Understand sub-topic flow within this branch.
3. Design overlays: assign layout, exact text, animations, stagger values. Write all in design.yaml under that branch.
4. **Review this branch as a whole:**
   - Does it tell a complete micro-story?
   - Are all sacred texts (Kalima, Hadith, Quranic Arabic) getting overlay treatment?
   - Numbers in proper Bengali numerals (১, ২, ৩) not spelled-out words?
   - Animation staggers fit within the actual block duration?
   - Is any text hanging for too long without reason?
   - Fix issues in design.yaml now. Re-read. Review again.
5. **Move to next branch.** Repeat 1-4 with previous branch's ending mood as inherited context.

### Phase 4: After ALL branches — full tree review
Re-read entire design.yaml top to bottom. Check: transitions between branches, overall emotional arc, layout variety across whole video. Run `/review <name>` and address every issue found.

## design.yaml Format

```yaml
meta:
  title: "Video Title"
  director_note: >
    Overall mood arc description...

# Optional project-specific image concept overrides
image_concepts:
  custom_scene: >
    Detailed image generation prompt...

branches:
  - id: foundation
    image: warm_masjid          # concept ID from core/image_concepts.yaml
    sentence_range: [0, 18]     # inclusive sentence indices
    overlays:
      - sent: [0, 3]            # inclusive sentence range
        layout: centered_title  # see Layout & Preset tables below
        summary: "Brief description of intent"
        texts:
          # Format: [text, style, preset]
          # Valid styles: title | body | arabic | translation | bullet
          # Preset: see Layout & Animation table
          - ["Text to display", title, section_header]
          - ["More text", body, body_fade]
        stagger: 0              # base delay in frames (optional)
        stagger_per_item: 25    # delay between consecutive items (optional)
  - id: next_branch
    image: desert_twilight
    sentence_range: [19, 46]
    overlays:
      # ...
```

## Branch and Image Rules

- A branch is a complete thought unit — starts and ends with the topic
- **Images align to branch boundaries, not timers.** A 90s discussion can have 1 image.
- Change images only when narrative mood fundamentally shifts
- Never break an overlay mid-sentence or mid-concept
- Same content type = same layout treatment (e.g., all Iman pillars share one layout style)
- Vary layouts across genuinely different content types — don't alternate mechanically

## Texts Tuple Format

Each entry in `texts` is a 3-element list: **`[text, style, preset]`**

- **`style`** (element 2) — controls text appearance. Must be one of: `title`, `body`, `arabic`, `translation`, `bullet`.
- **`preset`** (element 3) — controls animation timing. See table below for valid presets.

```
CRITICAL: Do NOT use preset names as style values. The style must be one of:
title, body, arabic, translation, bullet. The preset goes in the 3rd slot ONLY.
```

Example — correct:
```
texts:
  - ["Section Title", title, section_header]    # style=title, preset=section_header
  - ["List Item", bullet, list_item]            # style=bullet, preset=list_item
  - ["Critique", body, critique_item]           # style=body, preset=critique_item
```

Example — WRONG (preset name used as style):
```
texts:
  - ["Section Title", section_header, section_header]   # ❌ section_header is NOT a valid style
  - ["List Item", list_item, list_item]                 # ❌ list_item is NOT a valid style
```

## Layout & Animation Presets

| Content Type | Layout | Style | Preset | Animation | Frame Dur |
|---|---|---|---|---|---|
| Sacred text (Quran, Kalima, Hadith) | `verse_card` | `arabic` | `sacred_arabic` | scaleIn slow ease | 35f |
| Sacred translation | `verse_card` | `translation` | `sacred_translation` | fadeIn gentle | 30f (after Arabic) |
| Section header / Transition | `centered_title` | `title` | `section_header` | scaleIn bold | 30f |
| Body text | any | `body` | `body_fade` | fadeIn | 30f |
| Branching topic (madhhabs, sects) | `split_panel` | `body` | `branching_item` | slideUp from_y=20 | 25f per item |
| Critique / Accusation (harsh) | `cinematic_body` | `body` | `critique_item` | slideUp from_y=30 sharp | 20f per item |
| Structured list title | `bullet_list` | `title` | `list_title` | fadeIn calm | 25f per item |
| Structured list item | `bullet_list` | `bullet` | `list_item` | fadeIn calm | 25f per item |
| Dua / Prayer / Soft closing | `minimal_body` | `body` | `dua_body` | fadeIn slow | 35f |
| Provocative question | `cinematic_body` | `body` | `critique_item` | scaleIn+fadeIn | 30f |
| Warning / Divine threat | `centered_title` | `title` | `warning_header` | scaleIn prominent | 30f |

**Animation intensity = speech intensity.** Calm speech → slow fadeIn. Angry speech → fast slideUp. Sacred recitation → scaleIn.

## Visual Rhythm Rules

- Run `/review <project>` after every plan change to detect: 4+ consecutive same-layout blocks, stagger overflow, idle text, spelled-out numbers
- Run `/verify-sync <project>` after every compile to check speech-visual alignment
- Individual-per-item overlays for unequally-paced content — never uniform stagger
- Each Quranic ayah or Kalima gets its own overlay block with exactly 1 Arabic + 1 translation
- Text appears when the speaker starts talking about it — timing from sentence_map, never hand-written
- Between last animation and block end: if text density is high, viewer needs time to read. If text density is low, split the block.

## Speech-Visual Sync Rules

- **Zero uncovered sentences**: Every sentence index in sentence_map.json must belong to at least one overlay. Use `sentence_range` on overlays to guarantee this.
- **No dead air**: If speech continues but no new visual appears for >8s, the overlay is too long — split it.
- **Animation density ≥ 10%**: At least 10% of each overlay's duration should contain active animation. A 20s block with 1.5s of animation is a dead zone.
- **No overlapping overlays**: Two overlays at the same time create visual collision. If sentence ranges overlap, merge them or adjust boundaries.
- **Image activity**: No image should run >30s without at least one overlay transition to keep the viewer engaged.

## Sacred Text Rules

- **Quranic verses**: Use the `webfetch` tool to get Arabic from `https://api.alquran.cloud/v1/ayah/<surah>:<ayah>/ar`. Parse references: "সূরা আল-বাকারাহ, আয়াত একশত সাতাত্তর" = 2:177. Use `data.text` from response. Never write Arabic from memory.
- **Kalimas**: When recited, show as `verse_card` with `arabic` style + `sacred_arabic` preset. Arabic first, then translation in a separate block when the Bengali is actually spoken.
- **Hadith text**: If quoted, show Arabic with `arabic` style + translation with `translation` style.
- These are visual reinforcements, not subtitles.

## Image Concepts

The shared concept library is at `core/image_concepts.yaml`. Available IDs: `warm_masjid`, `desert_twilight`, `white_marble`, `golden_prayer`, `fractured_stone`, `shattered_glass`, `storm_clouds`, `divine_light`, `desert_campfire`, `radiant_sunrise`. Define custom concepts inline in `design.yaml` under `image_concepts:` when needed.

## Bengali Number Convention

Use Bengali numerals: ১, ২, ৩, ৪, ৫, ৬, ৭, ৮, ৯, ১০. Never write spelled-out Bengali number words in list items.

## Pipeline Commands

OpenCode should use these custom commands to orchestrate the pipeline:
- `/tts <project>` — Generate audio + SRT from script.txt
- `/sentence-map <project>` — Generate sentence_map.json from SRT
- `/compile <project>` — Compile design.yaml → production_plan.json
- `/review <project>` — Run automated review and report issues
- `/sync <project>` — Sync overlay timings + normalise paths
- `/stage <project>` — Copy assets to render-engine/public/
- `/preview <project>` — Generate placeholders + prepare preview
- `/images <project>` — Generate real AI images via Pollinations
- `/render <project>` — Render final video → output.mp4

## Common Pitfalls

| Mistake | Fix |
|---|---|
| Hand-writing start_sec/end_sec | Use `sentence_range` indices — compiler resolves from sentence_map |
| Missing Kalima/Hadith overlays | Scan script for ALL sacred Arabic, not just Quranic references |
| Forcing image changes by stopwatch | Images follow narrative branches, not timers |
| Flat linear overlays, no recursion | Build tree: outline → one branch → review → deeper → review → next |
| Generic fadeIn for all content | Match animation preset to content tone (preset table above) |
| Cutting overlays mid-topic | Each overlay spans complete sentence range for the topic |
| Uniform stagger for unequal pacing | Split into per-item overlays with exact sentence_map timing |
| 4+ same-layout blocks consecutively | Run `/review <project>` — it catches this |
| Arabic + translation in same block when spoken separately | Split: Arabic block → translation block. No redundancy. |
| Using preset names as style values | Style must be `title|body|arabic|translation|bullet`. Preset goes in 3rd slot only. Example: `["Title", title, section_header]` |
