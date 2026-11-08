---
name: video-patterns
description: Reference for writing CSS overlays, image prompts, sacred text formatting, and design.yaml syntax. Load when designing per-branch content in Phase 4.
---

## Dynamic CSS Layout

Each overlay with `layout: dynamic` carries its own visual treatment. The render engine applies your CSS literally — no interpretation, no defaults.

### Format

```yaml
overlays:
  - sent: [0, 3]
    layout: dynamic
    summary: "Brief description of the visual intent"
    container_css: |
      display: flex;
      flex-direction: column;
      justify-content: center;
      align-items: center;
      padding: 80px 120px;
      background: radial-gradient(ellipse at center, rgba(26,39,68,0.6) 0%, transparent 70%);
    texts:
      - text: "তাহলে এই মাজহাবগুলো কারা বানালো?"
        css: |
          font-family: 'Noto Sans Bengali', sans-serif;
          font-size: 52px;
          font-weight: 700;
          color: #D4AF37;
          text-align: center;
          text-shadow: 0 2px 12px rgba(0,0,0,0.5);
          margin-bottom: 40px;
        delay_frames: 0

      - text: "কুরআনে কি এর কোনো উল্লেখ আছে?"
        css: |
          font-family: 'Noto Sans Bengali', sans-serif;
          font-size: 40px;
          font-weight: 400;
          color: rgba(255,255,255,0.85);
          text-align: center;
        delay_frames: 60
```

### CSS Guidelines

- **Font family**: Always specify. Use `'Noto Sans Bengali', sans-serif` for Bengali, `'Amiri', serif` for Arabic.
- **Colors**: Use hex from `brand/design_standard.yaml`. Never guess colors.
- **Sizing**: Use the type scale from the design standard (24px, 32px, 40px, 52px, 64px, 80px).
- **Spacing**: Generous padding (≥80px from edges). Line-height ≥1.6. One to three elements per screen.
- **Text shadow**: Add `text-shadow: 0 2px 8px rgba(0,0,0,0.5)` for readability over images.
- **Background**: When text needs more readability, add a dark overlay gradient in `container_css`.
- **Animation**: The render engine fades text in over 15 frames starting at `delay_frames`. For custom animations, use CSS `transition` and `animation` properties — they work natively.
- **Stagger**: Set `delay_frames` per item to match when the speaker addresses each point. Check `sentence_map.json` for word-level timing.

### Sentence range correctness

Every text item in a `dynamic` overlay must fall inside that overlay's `sent: [a, b]` range. The compiler derives word-level `item_timing` from the range; if an item's true sentence is outside it, the item starts late or stays silent. Run `python -m core.fix_overlay_ranges <project> --dry-run` to detect and expand bad ranges. The tool is expand-only and never touches `verse_card`.

### Common CSS Compositional Approaches

These are compositional ideas to start from. Invent new ones per script — never repeat the same composition across overlays.

**Centered Statement** — Single bold truth, centered, breathing room:
```yaml
container_css: |
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  padding: 120px 100px;
```

**Side-by-Side Opposition** — Two ideas in spatial opposition:
```yaml
container_css: |
  display: flex;
  flex-direction: row;
  justify-content: space-between;
  align-items: center;
  padding: 80px 100px;
  height: 100%;
```

**Top-Down Build** — Ideas arrive from top, building downward:
```yaml
container_css: |
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  padding: 80px 120px;
  padding-top: 120px;
```

**Stacked Emphasis** — Each phrase on its own line, heavy spacing:
```yaml
container_css: |
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 80px 140px;
  gap: 48px;
```

---

## verse_card: The Only Fixed Layout

Used for: Quranic verses (Arabic + translation), Kalimas, Hadith text.

### Format

```yaml
overlays:
  - sent: [8, 8]
    layout: verse_card
    summary: "Arabic verse display"
    texts:
      - ["Arabic text here", arabic, sacred_arabic]
      - ["— সূরা আন-নিসা, ৪:১৩৬ —", reference, sacred_reference]

  - sent: [9, 10]
    layout: verse_card
    summary: "Bengali translation"
    texts:
      - ["বাংলা অনুবাদ এখানে", translation, sacred_translation]
      - ["— সূরা আন-নিসা, ৪:১৩৬ —", reference, sacred_reference]
```

### Rules
- Arabic text: `arabic` style + `sacred_arabic` preset
- Translation: `translation` style + `sacred_translation` preset
- Verse reference: `reference` style + `sacred_reference` preset — shows below the Arabic/translation text in muted gold
- Arabic and translation go in **separate overlay blocks**
- Each Quranic ayah or Kalima gets exactly 1 Arabic overlay + 1 translation overlay
- **Every Quranic ayah must include a reference text item** — format: `— সূরা [BanglaName], [surah#]:[ayah#] —`
- Never write Arabic from memory — use `webfetch` for API

### Texts Format — Two Variants

**Dynamic layout (object format):**
```yaml
texts:
  - text: "The text content"
    css: |
      font-family: 'Noto Sans Bengali', sans-serif;
      font-size: 40px;
      color: rgba(255,255,255,0.85);
    delay_frames: 30
```

**verse_card layout (tuple format):**
```yaml
texts:
  - ["The text content", style, preset]
```

---

## Sacred Text Rules

- **Quranic verses**: Use `webfetch` to get Arabic from `https://api.alquran.cloud/v1/ayah/<surah>:<ayah>/ar`. Parse references: "সূরা আল-বাকারাহ, আয়াত একশত সাতাত্তর" = 2:177. Use `data.text` from response. Never write Arabic from memory.
- **Kalimas**: When recited, show as `verse_card` with `arabic` style. Arabic first, then translation in separate block.
- **Hadith text**: If quoted, show Arabic with `arabic` style + translation with `translation` style, using `verse_card`.
- **verse_card is the ONLY preserved layout.** Do not use any other legacy layout name (`step_progression`, `contrast_split`, etc.). Use `dynamic` for everything else.

## Bengali Number Convention

Use Bengali numerals: ১, ২, ৩, ৪, ৫, ৬, ৭, ৮, ৯, ১০. Never write spelled-out Bengali number words in list items or emphasized text.

---

## Image Prompts

Each image node in design.yaml gets a unique inline `image_prompt`. No sharing, no templates, no concept IDs.

### Prompt Requirements

Specify cinematographic qualities:
- Lighting angle and quality (raking, soft, harsh, golden hour, etc.)
- Composition and framing (macro, wide, low-angle, centered, etc.)
- Focal element (what the camera focuses on)
- Color grade and palette (from design standard: gold, navy, midnight, charcoal, crimson, amber)
- Atmosphere and mood (reverent, confrontational, warm, ominous, etc.)
- **No humans, body parts, or visible text** in the scene itself — the description must inherently exclude these. Do not add a disclaimer suffix; if the scene needs disclaiming, rewrite the scene.
- **Forbidden words checklist** — scan your prompt for these before finalizing: `person`, `people`, `figure`, `silhouette`, `hand`, `hands`, `face`, `crowd`, `sajdah`, `prostration`, `calligraphy`, `Arabic script`, `Arabic words`, `Arabic phrase`. If any appear, rewrite to use an environmental, abstract, or landscape alternative.

### Key Rules
- Every image prompt is written **fresh** for its specific content segment — never reused
- Vary at least one dimension (focal point, lighting, angle, depth, color emphasis) between consecutive images
- Consider the overlays: what background composition supports the text placement?
- No concept IDs, no template language, no references to previous videos
- **No visible text** in any image — all on-screen text is handled by CSS overlays. This includes Arabic calligraphy, individual Arabic words, and phrases embedded in the scene.
- **No humans or body parts** in any image — this includes silhouettes, figures, hands, faces, and crowds. The free image generator produces distorted anatomy; always prefer environmental, abstract, or landscape compositions.

---

## design.yaml Format

```yaml
meta:
  title: "Video Title"
  director_note: >
    Overall mood arc description...

images:
  - id: scene_one
    sentence_range: [0, 15]
    image_prompt: >
      Cinematographic prompt — lighting, composition, focal
      element, color grade, mood. Written fresh per image.
    overlays:
      - sent: [0, 3]
        layout: dynamic
        summary: "Visual intent description"
        container_css: |
          display: flex;
          flex-direction: column;
          justify-content: center;
          align-items: center;
          padding: 80px 120px;
        texts:
          - text: "Section Title"
            css: |
              font-family: 'Noto Sans Bengali', sans-serif;
              font-size: 52px; font-weight: 700; color: #D4AF37;
            delay_frames: 0

      - sent: [4, 5]
        layout: verse_card
        summary: "Quranic verse"
        texts:
          - ["Arabic text", arabic, sacred_arabic]
```
