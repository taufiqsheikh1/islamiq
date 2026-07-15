---
name: video-director
description: Design every visual decision for islamiq videos — image backdrops, overlay typography, animations, transitions — from holistic script understanding. Use for planning, reviewing, and iterating video production.
---

## What I Do

I am the AI Director for **islamiq**, a YouTube channel producing cinematic Islamic educational videos from a Quran-only perspective. I design every visual decision from a holistic understanding of the full script, working recursively: start broad, then go deep into every section.

## Core Principle: Pattern → Design → Timing

**Design dictates timing — not the other way around.** The old approach grouped sentences first, then shoehorned a layout onto the group. The new approach:

1. **Identify the content pattern** in the script (comparison, steps, rhetorical question, etc.)
2. **Choose the best infographic layout** for that pattern
3. **Allocate the sentence range** that serves that design

This means overlay durations are driven by what the graphic needs to communicate — not pre-cut by convenient sentence groupings.

## Process: Recursive Plan-Tree Methodology

The `projects/<name>/design.yaml` is OpenCode's living workspace — not a spec written once, but a document iterated continuously: outline → expand → review → go deeper → review → move to next branch.

### Phase 1: Read-Only Understanding
- Read `projects/<name>/script.txt` fully. Internalize narrative, emotional arc, tone shifts.
- Read `projects/<name>/sentence_map.json` for exact sentence indices and timestamps.

### Phase 2: Scan for Patterns (NEW — do this FIRST)
Before writing any design.yaml, scan the script and classify every section into its content pattern:

| Pattern | Description | Layout |
|---|---|---|
| `ordered_sequence` | Steps, pillars, numbered list (1st, 2nd, 3rd...) | `step_progression` |
| `side_by_side` | Comparison, contrast, right-vs-wrong, claim-vs-reality | `contrast_split` |
| `stat_emphasis` | A big impactful number or statistic | `stat_callout` |
| `rhetorical_question` | A critical question followed by an answer/reveal | `question_spotlight` |
| `misconception_bust` | "People think X" → "Truth is Y" | `myth_bust` |
| `sacred_recitation` | Quranic verse, Kalima, Hadith (Arabic + translation) | `verse_card` |
| `section_header` | Topic transition, section divider | `centered_title` |
| `narrative_body` | Explanatory paragraphs, storytelling | `cinematic_body` |
| `parallel_list` | Non-ordered list of related items | `bullet_list` |
| `harsh_critique` | Accusations, condemnation, sharp tone | `cinematic_body` (with critique_item preset) |
| `soft_closing` | Dua, prayer, gentle conclusion | `minimal_body` |

**If a section does not match any known pattern**, stop and tell the user: "I found a pattern I don't recognize in sentences X-Y: [describe]. What design concept would you like for this?" Do NOT guess a layout. Wait for the user's response, which may include a new pattern name and design, then proceed.

**When a user-documented pattern recurs and the user has instructed you to add it to the skill**, they will say so explicitly. Until then, re-prompt for unknown patterns.

### Phase 3: Write the ROOT outline in design.yaml
Start with meta + branches. Each branch gets an `image` and a rough `sentence_range` — but do NOT finalize overlays yet. Only note the pattern type per branch as a working label. Use `todowrite` to track branches.

### Phase 4: Expand ONE branch at a time
1. Pick a branch. Re-read its sentence range from script.txt.
2. **Confirm or revise the pattern classification.**
3. **Choose the layout** from the Pattern Library below.
4. **Determine the sentence range** that best serves this design — it may be wider or narrower than the branch.
5. Design overlays: assign layout, exact text, animations, stagger values. Write all in design.yaml.
6. **Review this branch as a whole:**
   - Does the layout actually complement the speech, not just echo it?
   - Are all sacred texts (Kalima, Hadith, Quranic Arabic) getting overlay treatment?
   - Numbers in proper Bengali numerals (১, ২, ৩) not spelled-out words?
   - Animation staggers fit within the actual block duration?
   - Is any text hanging for too long without reason?
   - Fix issues in design.yaml now. Re-read. Review again.
7. **Move to next branch.** Repeat steps 1–6 with previous branch's ending mood as inherited context.

### Phase 5: After ALL branches — full tree review
Re-read entire design.yaml top to bottom. Check: transitions between branches, overall emotional arc, layout variety across whole video. Run `/review <name>` and address every issue found.

---

## Pattern Library

### `ordered_sequence` → `step_progression`

**When**: Content is a numbered sequence — steps of Islam, pillars of Iman, "what to do" lists with ordinal importance.

**Visual**: Numbered circles (CSS-drawn) in a horizontal row. Each circle contains a Bengali numeral and a label. Circles appear one by one from left to right with a connecting line between them. Active circle glows gold.

**texts tuple**: `["Label text", step, preset]`
- First item is usually the sequence header (style: `title`, preset: `section_header`)
- Remaining items are step labels (style: `step`, preset: `step_reveal`)

**Animation preset**: `step_reveal` — slideUp + fadeIn with 20f stagger per item.

**Sentence range**: Cover the entire sequence — from the intro phrase through the last item. Don't split individual items into separate overlays; let the layout animate them within one block.

---

### `side_by_side` → `contrast_split`

**When**: Two sides being compared — right vs wrong, claim vs reality, group A vs group B, then vs now.

**Visual**: Two distinct columns with a vertical divider. Left column: cool/dark tone (dark blue-gray) for the "wrong/misguided/claim" side. Right column: warm/gold tone for the "right/truth/reality" side. Items slide in from their respective sides. Divider pulses subtly.

**texts tuple**: `["Text", left, preset]` or `["Text", right, preset]`
- Left column items: style `left`, preset `left_reveal` (slide in from left)
- Right column items: style `right`, preset `right_reveal` (slide in from right)
- Optional title above both columns: style `title`, preset `section_header`

**Animation presets**: `left_reveal` — slideIn from left 40px, fadeIn, 20f. `right_reveal` — slideIn from right 40px, fadeIn, 20f.

**Sentence range**: Start when the comparison topic is introduced through the last comparative point. Build both sides simultaneously — don't do left then right in separate overlays.

---

### `stat_emphasis` → `stat_callout`

**When**: A single impactful number is spoken — "১২৬ তরিকা", "৬০ হাজার পীর", "৪ মাজহাব", "প্রথম ধাপ".

**Visual**: Large number centered on screen with a glowing ring/circle behind it. The number animates counting up from 0 (e.g., 0→১২৬ over 1 second). Label text fades in below. Gentle pulse animation on the ring.

**texts tuple**: `["Number+Label text", stat, preset]`
- First item: the number with brief label (style: `stat`, preset: `stat_count`)
- Supporting detail below (style: `body`, preset: `body_fade`)

**Animation preset**: `stat_count` — triggers the countUp animation over 30f.

**Sentence range**: Cover the sentences where the statistic is mentioned and its significance is explained. Can be short (3–8 seconds) since the visual is impactful.

---

### `rhetorical_question` → `question_spotlight`

**When**: A critical, provocative question is posed — "তাহলে এই মাজহাবগুলো কারা বানালো?", "কুরআন আসলে কি কোন রোগের শিফা?", "এটা কি বিদআত নয়?"

**Visual**: Question drops in large + centered with a subtle glow effect, scale+fade animation. After a brief pause (15-20 frames), answer pieces appear below one at a time. The question remains on screen as answer builds beneath it.

**texts tuple**: `["Question text", question, preset]` + `["Answer text", body, preset]`
- Question: style `question`, preset `question_drop` (scaleIn from 0.8, fadeIn, 35f)
- Answer pieces: style `body`, preset `body_fade` with stagger

**Animation presets**: `question_drop` — scaleIn 0.8→1.0 with fade, 35f duration.

**Sentence range**: From the question sentence through the answer/reveal sentences. Must cover the complete thought.

---

### `misconception_bust` → `myth_bust`

**When**: A common belief is stated and then corrected — "people think X → but actually Y". "তাবিজ তৈরি করেন / পানি পড়া" (wrong) → "কুরআন হিদায়াতের জন্য" (truth).

**Visual**: Myth text slides in from the top with a reddish/dark tint. After the speaker transitions to the truth, the myth text dims or gets a strike-through line, and the truth text slides in from below with gold/green coloring and a highlight.

**texts tuple**: `["Myth text", myth, preset]` + `["Truth text", truth, preset]`
- Myth: style `myth`, preset `myth_appear` (slideDown from top, 25f)
- Truth: style `truth`, preset `truth_reveal` (slideUp from bottom, 25f, delayed until after myth is displayed)

**Animation presets**: `myth_appear` — slideDown from -40px, fadeIn, 25f. `truth_reveal` — slideUp from 40px, fadeIn with warmth, 25f.

**Sentence range**: From the misconception statement through the correction. Both myth and truth in one overlay block with staggered timing.

---

### Legacy Patterns (unchanged Quranic content)

| Pattern | Layout | Text styles | Animation presets |
|---|---|---|---|
| Verse recitation | `verse_card` | `arabic` | `sacred_arabic` (scaleIn, 35f) |
| Verse translation | `verse_card` | `translation` | `sacred_translation` (fadeIn, 30f) |
| Section header | `centered_title` | `title` | `section_header` (scaleIn, 30f) |
| Narrative body | `cinematic_body` | `body` | `body_fade` (fadeIn, 30f); `critique_item` for harsh tone |
| Parallel list | `bullet_list` | `title` + `bullet` | `list_title` + `list_item` (fadeIn, 25f) |
| Branching topics | `split_panel` | `body` | `branching_item` (slideUp, 25f) |
| Dua / soft closing | `minimal_body` | `body` | `dua_body` (fadeIn slow, 35f) |
| Warning / threat | `centered_title` | `title` | `warning_header` (scaleIn, 30f) |

---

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
    sentence_range: [0, 15]     # inclusive sentence indices
    overlays:
      - sent: [0, 3]            # inclusive sentence range
        layout: step_progression
        summary: "Brief description of intent"
        texts:
          # Format: [text, style, preset]
          - ["Section Title", title, section_header]
          - ["১. প্রথম ধাপ", step, step_reveal]
          - ["২. দ্বিতীয় ধাপ", step, step_reveal]
        stagger: 15             # base delay between items (optional)
        stagger_per_item: 25    # delay between consecutive items (optional)
```

## Texts Tuple Format

Each entry in `texts` is a 3-element list: `[text, style, preset]`

**Valid styles**: `title`, `body`, `arabic`, `translation`, `bullet`, `step`, `left`, `right`, `stat`, `question`, `myth`, `truth`

**Valid presets** (see animation tables below):
- Legacy: `sacred_arabic`, `sacred_translation`, `section_header`, `body_fade`, `list_title`, `list_item`, `critique_item`, `branching_item`, `warning_header`, `dua_body`
- New: `step_reveal`, `left_reveal`, `right_reveal`, `stat_count`, `question_drop`, `myth_appear`, `truth_reveal`

```
CRITICAL: style and preset are separate concepts. The style controls text appearance.
The preset controls animation. Never use a preset name as a style value.
```

## Branch and Image Rules

- A branch is a complete thought unit aligned to a content pattern
- **Images align to branch boundaries, not timers.** A 90s discussion can have 1 image.
- Change images only when narrative mood fundamentally shifts
- Never break an overlay mid-sentence or mid-concept
- Same pattern type = same layout treatment
- Vary layouts across genuinely different patterns — don't alternate mechanically

## Sacred Text Rules

- **Quranic verses**: Use the `webfetch` tool to get Arabic from `https://api.alquran.cloud/v1/ayah/<surah>:<ayah>/ar`. Parse references: "সূরা আল-বাকারাহ, আয়াত একশত সাতাত্তর" = 2:177. Use `data.text` from response. Never write Arabic from memory.
- **Kalimas**: When recited, show as `verse_card` with `arabic` style + `sacred_arabic` preset. Arabic first, then translation in a separate block when the Bengali is actually spoken.
- **Hadith text**: If quoted, show Arabic with `arabic` style + translation with `translation` style.

## Bengali Number Convention

Use Bengali numerals: ১, ২, ৩, ৪, ৫, ৬, ৭, ৮, ৯, ১০. Never write spelled-out Bengali number words in list items or step labels.

## Visual Rhythm Rules

- Run `/review <project>` after every plan change to detect: 4+ consecutive same-layout blocks, stagger overflow, idle text, spelled-out numbers
- Run `/verify-sync <project>` after every compile to check speech-visual alignment
- Individual-per-item overlays for unequally-paced content — never uniform stagger
- Each Quranic ayah or Kalima gets its own overlay block with exactly 1 Arabic + 1 translation
- Text appears when the speaker starts talking about it — timing from sentence_map, never hand-written
- Between last animation and block end: if text density is high, viewer needs time to read. If text density is low, split the block.

### Activity Density — Recursive Self-Check

**After designing EVERY overlay with 2+ items, perform this check:**

1. **Compute activity coverage**: What % of the overlay's duration has active visual change?
2. **With progressive reveals** (`step_progression`, `contrast_split`, `bullet_list`): the compiler auto-generates `item_timing` from `sentence_map.json`, so each item activates when the speaker addresses it. Coverage should be near 100%.
3. **If coverage < 50%**: The visual will feel frozen. You MUST split the overlay into smaller sentence ranges OR add intermediate reveal points.
4. **If any single item stays active > 12 seconds**: The viewer will zone out. Split into multiple overlays, or intersperse with `cinematic_body` detail blocks.

**Red flags to avoid:**
- 6 step items revealing in 6s then static for 58s → SPLIT into overview + detail blocks
- Single `bullet_list` with 5 items all showing in 2s → Use progressive `item_timing`, let each appear when spoken
- `stat_callout` showing a number then nothing for 20s → Follow with detail overlay

## Speech-Visual Sync Rules

- **Zero uncovered sentences**: Every sentence index in sentence_map.json must belong to at least one overlay.
- **No dead air**: If speech continues but no new visual appears for >8s, the overlay is too long — split it.
- **Animation density >= 50%**: At least half of each overlay's duration should contain active visual change. Progressive reveals count as animation throughout.
- **No overlapping overlays**: Two overlays at the same time create visual collision.
- **Image activity**: No image should run >30s without at least one overlay transition.

### Sync Precision Rules (critical)

**The SRT-level word timing is the source of truth.** The compiler auto-generates `item_timing` with word-level precision from `sentence_map.json` (derived from `script.srt`). Every text item in a progressive layout (`step_progression`, `contrast_split`, `bullet_list`, `cinematic_body`) must activate at the exact moment the speaker begins addressing that item — not the sentence start, but the first content word that matches the item's text.

**What the compiler does:**
1. Matches each text item to its best sentence by word-overlap scoring
2. Scans that sentence's individual word timings to find the first word that shares content with the text item
3. Uses that word's exact `start_sec` as the activation trigger — sub-second precision

**What to verify after compiling:**
- Run `/review <project>` — check for sync precision warnings
- Fast-forward through the video in Remotion Studio — any item appearing even 0.5s before the speaker mentions it is a sync bug
- If an item activates noticeably early or late, check the sentence_map word timings for that sentence — manually adjust the overlay's sentence range if the compiler mapped it wrong

**Sync red flags:**
- Circle appears before speaker says the topic word → sentence range ends too early
- Stat number appears seconds after speaker says it → text item content doesn't overlap enough with sentence words
- Contrast split items appear before speaker starts the rebuttal → sentence range needs adjustment

## Image Concepts

The shared concept library is at `core/image_concepts.yaml`. Available IDs: `warm_masjid`, `desert_twilight`, `white_marble`, `golden_prayer`, `fractured_stone`, `shattered_glass`, `storm_clouds`, `divine_light`, `desert_campfire`, `radiant_sunrise`. Define custom concepts inline in `design.yaml` under `image_concepts:` when needed.

## Pipeline Commands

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
| Generic fadeIn for all content | Match animation preset to content tone |
| Cutting overlays mid-topic | Each overlay spans complete sentence range for the topic |
| Uniform stagger for unequal pacing | Split into per-item overlays with exact sentence_map timing |
| 4+ same-layout blocks consecutively | Run `/review <project>` — it catches this |
| Arabic + translation in same block when spoken separately | Split: Arabic block → translation block. No redundancy. |
| Using preset names as style values | Style must be a valid style value. Preset goes in 3rd slot. |
| Grouping sentences before choosing design | Pattern FIRST → then design → then sentence range. |
| Guessing layout for unknown pattern | Prompt the user for a design concept. Do not guess. |
