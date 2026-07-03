# islamiq — Slideshow Video Generator

Turns a plain-text Bengali script into an Islamic video slideshow with
narrated audio, AI-generated background images, and Pillow-rendered
subtitles. Supports free image generation via Pollinations and paid via
Nano Banana.

---

## Quick start

```bash
cp secrets.example.json secrets.json
# edit secrets.json and paste your Gemini API key + ElevenLabs API key

python run.py tts     --project sample   # script.txt → audio.mp3 + script.srt  ← review
python run.py plan    --project sample   # script.txt + audio → slides.json     ← review
python run.py images  --project sample   # slides.json + script → images/slide_N.png
python run.py render  --project sample   # images/ + audio + srt → output.mp4
```

Or run the full pipeline with built-in review pauses:

```bash
python run.py all --project sample
```

`all` pauses after `tts` and `plan` so you can review audio/timing and slide
boundaries before continuing.

---

## Dependencies

```bash
pip install requests pillow
```

FFmpeg must be on your PATH (used by `render`).

---

## Pipeline

| Step | Input | Output | Calls |
|------|-------|--------|-------|
| `tts` | `script.txt` | `audio.mp3` + `script.srt` + `_tts_chunks/` | ElevenLabs (1 call/chunk) |
| `rejoin` | `_tts_chunks/` | `audio.mp3` + `script.srt` | — (no API calls) |
| `plan` | `script.txt` + `audio.mp3` + `script.srt` | `slides.json` | Gemini (1 call) |
| `images` | `slides.json` + `script.txt` + `script.srt` | `images/slide_N.png` | Gemini (1/slide, expand prompt) + Image API (1/slide) |
| `render` | `images/` + `audio.mp3` + `slides.json` + `script.srt` | `output.mp4` | FFmpeg |

---

### Stage details

**`tts`** — reads `script.txt`, chunks it at sentence boundaries (~600 chars),
calls ElevenLabs per chunk, concatenates the results, and generates a
word-accurate `script.srt`.

**`plan`** — one LLM call. Reads the full script for meaning AND the indexed
SRT transcript together, splitting the narration into 8–18 slides with:
- precise SRT boundary indices (contiguous, no gaps/overlaps)
- a role per slide (`opening`, `verse`, `story`, `reflection`, `warning`, `question`, `closing`)
- a one-sentence image concept per slide

Python then validates boundaries, converts SRT indices to timestamps, and
extends the final slide to the true audio duration (so tail silence isn't cut).

**`images`** — for each slide, extracts the actual script portion using SRT as
a locator (first/last 3 words search in `script.txt`). If the full script
exceeds 3000 chars a cached LLM summary is generated for context, otherwise
the full script is passed. The LLM receives the summary/script + the exact
portion the slide covers and generates a scene-specific cinematic prompt.
That prompt is sent to the configured image generator.

Two providers:
- `"pollinations"` — free, no API key, uses Pollinations.AI (FLUX model)
- `"nano_banana"` — needs Gemini billing enabled (`gemini-2.5-flash-image`)

Two modes:
- `"manual"` (default) — prints prompts to `images/prompts.txt`
- `"auto"` — calls the API directly

**`render`** — loads all slide images, generates video frames via Pillow, and
pipes them into FFmpeg. Each slide plays for its dwell window, then a swoop
transition — a crossfade with a brief zoom-out pulse at the midpoint — carries
the viewer to the next slide.

SRT subtitles are overlaid on each frame using pre-rendered text layers with
semi-transparent background bars. Font auto-sizing ensures long lines fit
within the frame. Bangla and Arabic fonts are configurable.

---

## Image generation providers

### Pollinations (free, no API key)

Set `image_gen.provider` to `"pollinations"` in `config.json`. No key needed.
Anonymous rate limit is ~1 request / 15 seconds.

### Nano Banana (Gemini, needs billing)

Set `image_gen.provider` to `"nano_banana"`. Requires a Gemini API key with
billing enabled for image generation.

```json
"image_gen": {
  "provider": "pollinations",
  "mode": "auto",
  "pollinations_model": "flux",
  "model_id": "gemini-2.5-flash-image",
  "timeout": 90
}
```

---

## Project layout

```
islamiq/
├── run.py                        ← CLI entry point
├── config.json                   ← resolution, LLM models, render & text config
├── secrets.json                  ← YOUR API KEYS — gitignored, never committed
├── secrets.example.json          ← committed template
│
├── core/
│   ├── srt.py                    ← SRT parser
│   ├── llm.py                    ← Gemini REST wrapper
│   ├── elevenlabs.py             ← ElevenLabs TTS wrapper
│   ├── image_gen.py              ← Pollinations + Nano Banana providers
│   ├── config.py                 ← loads config.json and secrets.json
│   ├── chunker.py                ← Bengali text chunker
│   └── audio_join.py             ← MP3 concatenation
│
├── pipeline/
│   ├── tts.py                    ← script.txt → audio.mp3 + script.srt
│   ├── planner.py                ← script.txt + audio → slides.json  [1 LLM call]
│   ├── imager.py                 ← slides.json + script → images/slide_N.png
│   └── renderer.py               ← images/ + audio + srt → output.mp4
│
├── prompts/
│   ├── planner.txt               ← LLM prompt: split script into slides
│   └── imager_expand.txt         ← LLM prompt: script portion → image prompt
│
└── projects/                     ← gitignored
    └── sample/
        ├── script.txt            ← INPUT: plain Bengali narration
        ├── script.srt            ← generated by `tts`
        ├── audio.mp3             ← generated by `tts`
        ├── _tts_chunks/          ← raw TTS chunks (kept for rejoin)
        ├── _script_summary.txt   ← cached LLM summary (long scripts)
        ├── slides.json           ← slide boundaries + image concepts
        ├── images/
        │   ├── slide_1.png
        │   ├── slide_N.png
        │   └── prompts.txt       ← manual-mode prompts (if any failed)
        └── output.mp4            ← final video
```

---

## Config

```json
{
  "resolution": { "width": 1920, "height": 1080 },
  "framerate": 30,
  "llm": {
    "model_plan": "gemini-3.1-flash-lite",
    "model_design": "gemini-3.1-flash-lite",
    "timeout": 60,
    "retries": 3
  },
  "tts": {
    "voice_id": "e7LctFRuXkisNd5Wrsyn",
    "model_id": "eleven_v3",
    "chunking": { "target_chars": 600, "hard_max_chars": 900, "gap_ms": 250 }
  },
  "image_gen": {
    "provider": "pollinations",
    "mode": "auto",
    "pollinations_model": "flux",
    "model_id": "gemini-2.5-flash-image",
    "timeout": 90
  },
  "render": {
    "crf": 20,
    "preset": "fast",
    "transition_zoom": 0.08
  },
  "text": {
    "enable": true,
    "font_bangla": "/system/fonts/NotoSansBengali-VF.ttf",
    "font_arabic": "/system/fonts/NotoNaskhArabic-Regular.ttf",
    "font_size": 38,
    "bar_opacity": 0.55,
    "bar_pad_h": 32,
    "bar_pad_v": 16,
    "margin_bottom": 60
  }
}
```

| Section | Key | What it controls |
|---------|-----|-----------------|
| `render.transition_zoom` | `0.08` | Zoom-out intensity during swoop (0=no zoom) |
| `text.enable` | `true` | Toggle SRT subtitle overlay |
| `text.font_bangla` | path | Font for Bengali text |
| `text.font_arabic` | path | Font for Arabic text |
| `text.font_size` | `38` | Base subtitle font size (auto-shrinks for long lines) |
| `text.bar_opacity` | `0.55` | Opacity of the dark bar behind subtitles |
| `text.margin_bottom` | `60` | Pixels from bottom edge |

Use a more capable model (e.g. `gemini-3.1-flash`) for `model_plan` in
`config.json` if the slide boundaries aren't landing well.

---

## Creating a new project

```bash
mkdir -p projects/my-episode
nano projects/my-episode/script.txt   # write your plain Bengali narration

python run.py all --project my-episode
```

You write `script.txt` only. Everything else is generated.

---

## Re-running a single slide

```bash
python run.py images --project myep --slide 3    # re-generate just slide 3's image
python run.py render --project myep               # re-render with updated images
```

---

## Tuning outputs

- Slide split wrong → edit `prompts/planner.txt`, re-run `plan`
- Boundaries wrong → edit `prompts/planner.txt`, re-run `plan`
- Image concept wrong → edit `image_concept` in `slides.json`, re-run `images --slide N`
- Image prompt not matching content → edit `prompts/imager_expand.txt`, re-run `images`
- Transition too fast/slow → adjust `render.transition_zoom`, re-run `render`
- Subtitle font too large/small → adjust `text.font_size`, re-run `render`
- Want different image provider → change `image_gen.provider` in `config.json`

---

## TTS chunking and the `rejoin` command

`eleven_v3` truncates or degrades quality on long inputs. The `tts` step splits
the script into ~600-character chunks at Bangla sentence boundaries, calls
ElevenLabs once per chunk, then concatenates the results.

**`_tts_chunks/` is always kept. Use `rejoin`** to experiment with different gap
values without re-calling ElevenLabs:

```bash
python run.py rejoin --project myep --gap-ms 0    # raw concat, no silence
python run.py rejoin --project myep --gap-ms 150  # 150 ms gaps
python run.py rejoin --project myep --gap-ms 400  # 400 ms gaps
```

---

## Roadmap

- **Phase 2** — motion graphics overlays: HTML/CSS animated text cards rendered
  to QuickTime RLE sequences with alpha, composited onto slides at precise
  timestamps via FFmpeg overlay filter. Overlays defined as time-windowed
  entries in `slides.json` with template references (verse cards, title cards,
  reflection text, etc.)
- **Phase 3** — LLM-generated on-screen text content per slide (beyond just
  SRT subtitles): Quran verses fetched from free API for accuracy, Bangla
  reflections and translations generated by LLM from script context
- **Phase 4** — advanced transitions (fade, wipe, zoom)
- **Phase 5** — desktop-based HTML→RLE renderer for complex motion graphics
