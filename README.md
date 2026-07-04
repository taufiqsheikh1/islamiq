# islamiq — Slideshow Video Generator

Turns a plain-text Bengali script into an Islamic video slideshow with
narrated audio and AI-generated background images. Supports free image
generation via Pollinations and paid via Nano Banana.

---

## Quick start

```bash
cp secrets.example.json secrets.json
# edit secrets.json and paste your Gemini API key + ElevenLabs API key

python run.py tts     --project sample   # script.txt → audio.mp3 + script.srt
python run.py plan    --project sample   # script.txt + audio → slides.json     ← review
python run.py images  --project sample   # slides.json + script → images/N.png (prompts.txt in manual mode)
python run.py render  --project sample   # images/ + audio → output.mp4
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
| `images` | `slides.json` + `script.txt` + `script.srt` | `images/N.png` or `images/prompts.txt` | Gemini (2/slide: text decider → scene prompt) + Image API (1/slide) + Quran API |
| `render` | `images/` + `audio.mp3` + `slides.json` | `output.mp4` | FFmpeg |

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

**`images`** — two-step LLM pipeline for reliable image prompts:

*Step 1 — Text Decider:* receives only the slide's script portion, topic, role, and
verse references (numeric only). Determines exactly what text must appear on
screen — Arabic verse references, Bengali translations and meanings, or a
Bengali key statement for slides without verses. Outputs structured JSON
validated by Python (3 retries; falls back to topic as key statement).

*Step 2 — Scene Generator:* receives the pre-determined text elements from step 1
alongside the image concept and slide role. Describes one cinematic photograph or
illustration that renders those text elements naturally — carved in stone,
floating in light, on parchment, etc. No text decision-making at this stage
eliminates hallucination risk.

Arabic verses are fetched from api.alquran.cloud and appended to the final
prompt for accurate rendering.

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
├── config.json                   ← resolution, LLM models, render config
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
│   ├── imager.py                 ← slides.json + script → images/N.png
│   └── renderer.py               ← images/ + audio → output.mp4
│
├── prompts/
│   ├── planner.txt               ← LLM prompt: split script into slides
│   ├── imager_text.txt            ← LLM prompt step 1: decide on-screen text
│   └── imager_expand.txt         ← LLM prompt step 2: scene description from text
│
└── projects/                     ← gitignored
    └── sample/
        ├── script.txt            ← INPUT: plain Bengali narration
        ├── script.srt            ← generated by `tts`
        ├── audio.mp3             ← generated by `tts`
        ├── _tts_chunks/          ← raw TTS chunks (kept for rejoin)
        ├── slides.json           ← slide boundaries + image concepts
        ├── images/
        │   ├── 1.png
        │   ├── N.png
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
  }
}
```

| Section | Key | What it controls |
|---------|-----|-----------------|
| `render.transition_zoom` | `0.08` | Zoom-out intensity during swoop (0=no zoom) |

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
- Text on screen wrong/missing → edit `prompts/imager_text.txt` (step 1) or `prompts/imager_expand.txt` (step 2)
- Transition too fast/slow → adjust `render.transition_zoom`, re-run `render`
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

