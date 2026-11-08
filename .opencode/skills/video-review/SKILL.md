---
name: video-review
description: Validation rules for reviewing video plans — visual rhythm, sync precision, activity density, common pitfalls. Load before running review_plan.
---

## Visual Rhythm Rules

- Run `/review <project>` after every plan change to detect: stagger overflow, idle text, uncovered sentences, low animation density, overlapping overlays, stale images, spelled-out numbers.
- Text density per screen: 1-3 text elements maximum. If more points need communicating, split into multiple overlays with staggered reveals.
- **No vocabulary lists**: Do not show all text at once and leave it static. Each item should appear when the speaker addresses it.
- Between last animation and block end: if text density is high, viewer needs time to read (up to 3s). If text density is low, split the block.
- **No overlapping overlays**: Two overlays at the same time create visual collision.
- **Image variety**: No image should run >30s without at least one overlay transition.

### Activity Density — Recursive Self-Check

**After designing EVERY overlay with 2+ items, perform this check:**

1. **Compute activity coverage**: What % of the overlay's duration has active visual change?
2. **With progressive reveals** (`dynamic` layout with staggered `delay_frames`): the compiler auto-generates `item_timing` from `sentence_map.json`, so each item activates when the speaker addresses it. Coverage should be near 100%.
3. **If coverage < 50%**: The visual will feel frozen. You MUST split the overlay into smaller sentence ranges OR add intermediate reveal points.
4. **If any single item stays active > 12 seconds**: The viewer will zone out. Split into multiple overlays.

**Red flags to avoid:**
- 6 text items all appearing in 6s then static for 58s → SPLIT into overview + detail blocks
- Single overlay with 5 items all showing at frame 0 → Use progressive `delay_frames`
- A bold statement then nothing for 20s → Follow with detail overlay

---

## Speech-Visual Sync Rules

- **Zero uncovered sentences**: Every sentence index in sentence_map.json must belong to at least one overlay.
- **No dead air**: If speech continues but no new visual appears for >8s, the overlay is too long — split it.
- **Animation density >= 50%**: At least half of each overlay's duration should contain active visual change.
- **No overlapping overlays**: Two overlays at the same time create visual collision.
- **Image activity**: No image should run >30s without at least one overlay transition.

### Sync Precision Rules (critical)

**The SRT-level word timing is the source of truth.** The compiler auto-generates `item_timing` with word-level precision from `sentence_map.json` (derived from `script.srt`). Every text item in a `dynamic` overlay must activate at the exact moment the speaker begins addressing that item.

**What the compiler does:**
1. Matches each text item to its best sentence by word-overlap scoring
2. Scans that sentence's individual word timings to find the first word that shares content with the text item
3. Uses that word's exact `start_sec` as the activation trigger — sub-second precision

**What to verify after compiling:**
- Run `/review <project>` — check for sync precision warnings
- Fast-forward through the video in Remotion Studio — any item appearing even 0.5s before the speaker mentions it is a sync bug
- If an item activates noticeably early or late, check the sentence_map word timings — adjust the overlay's sentence range if needed

**Sync red flags:**
- Text appears before speaker says the topic word → `delay_frames` set too early
- Text appears seconds after speaker says it → text doesn't overlap enough with sentence words
- Build-up items appear before speaker starts the sequence → sentence range needs adjustment

### Fixing dynamic range / sync errors

If an item in a `dynamic` overlay starts late, stays silent, or the compiler cannot match it to a sentence inside the overlay's range, the `sent` range is too narrow. Run:

```
python -m core.fix_overlay_ranges <project> --dry-run
```

It finds each text item's best-matching sentence and **expands** the overlay's `sent` range to include it. It never narrows ranges and never touches `verse_card`. Inspect the proposed changes and coverage notes (`OVERLAP`, `GAP`, `LEADING/TRAILING UNCOVERED`), then apply:

```
python -m core.fix_overlay_ranges <project>
python -m core.tree_plan <project>
python -m core.review_plan <project>
```

---

## Image Prompt Integrity Rules

- Every `image_prompt` must describe a scene with **no humans, body parts, or visible text**.
- Run `check_prompt_integrity` after compiling: `python -m core.review_plan <project>`. It scans all prompts for forbidden words and flags violations.
- **Forbidden words that trigger automatic warnings:** `person`, `people`, `figure`, `silhouette`, `hand`, `hands`, `face`, `crowd`, `sajdah`, `prostration`, `calligraphy`, `Arabic script`, `Arabic words`, `Arabic phrase`, `calligraphic`.
- If flagged: rewrite the scene to use an environmental/abstract/landscape composition instead.
- Do not append a "no text, no people" disclaimer — the scene itself must comply.

---

## Common Pitfalls

| Mistake | Fix |
|---|---|
| Reusing the same prompt text across image nodes | Write each `image_prompt` fresh — vary composition, lighting, focal element |
| Changing images by branch count instead of content depth | Image split points emerge from recursive tree, not flat branch list |
| Using any legacy layout name other than `verse_card` | Use `dynamic` for everything else |
| Hand-writing start_sec/end_sec | Use `sentence_range` indices — compiler resolves from sentence_map |
| Missing Kalima/Hadith overlays | Scan script for ALL sacred Arabic, not just Quranic references |
| Missing verse references | Every verse_card with Quranic text must include a `reference` style item showing the Surah/Ayah |
| Forcing image changes by stopwatch | Images follow narrative depth-splitting, not timers |
| Flat linear processing instead of recursive depth-first | Build tree: full script → split → split deeper → expand one node → review → next |
| Repeating the same CSS composition across overlays | Each overlay gets a fresh visual treatment |
| Cutting overlays mid-topic | Each overlay spans complete sentence range for the topic |
| Uniform stagger for unequal pacing | Set per-item `delay_frames` using sentence_map word timing |
| All text appearing at once and sitting static | Use progressive `delay_frames` matched to speech |
| Arabic + translation in same block when spoken separately | Split: Arabic verse_card block → translation verse_card block |
| Writing Arabic from memory | Use `webfetch` for alquran.cloud API |
| Using spelled-out Bengali number words | Use numerals: ১, ২, ৩ |
| Not specifying font-family in CSS | Always include font-family in per-text CSS |
| Guessing colors instead of using design standard | Reference brand/design_standard.yaml hex values |
| Prompt contains humans, body parts, or visible text | Rewrite to environmental/abstract/landscape — no silhouette, figure, person, hand, face, crowd, sajdah, calligraphy, or Arabic script in the scene |
| Dynamic item starts late or stays silent | Run `python -m core.fix_overlay_ranges <project>` to expand the overlay's `sent` range, then recompile and re-review |
