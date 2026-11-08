# Image providers & licensing

`config.json → image_gen.provider` selects the backend used by `python run.py images`.

| Provider | Model | License | Commercial notes |
|---|---|---|---|
| `huggingface` | `black-forest-labs/FLUX.1-schnell` | Apache-2.0 | Safest default. Personal, scientific, and commercial use allowed. Do **not** switch to `FLUX.1-dev` / Fill / Canny / Kontext (non-commercial) without a Black Forest Labs license. |
| `pollinations` | `sana` | Apache-2.0 (since 2026-07-31) | The same Sana-Sprint weights were under a **non-commercial** NVIDIA license before 2026-07-31. The free anonymous endpoint has ambiguous commercial terms; use a paid API key for monetized work. |
| `nano_banana` | `gemini-2.5-flash-image` | Google Gemini API terms | Google won't claim ownership; commercial use is allowed within the terms. Outputs carry SynthID. Paid tier avoids training on your data. |
| `placeholder` | — | — | Debug only; no API. |

## Switching providers

Edit `config.json`:

```json
"image_gen": {
  "provider": "huggingface",
  "huggingface_model": "black-forest-labs/FLUX.1-schnell",
  "huggingface_provider": "fal-ai",
  "huggingface_width": 1024,
  "huggingface_height": 576
}
```

- `huggingface` uses `huggingface_hub.InferenceClient`, tries `fal-ai` then `nscale` / `wavespeed`, and reads `huggingface_api_key` from `secrets.json`.
- `pollinations` reads `pollinations_model` (the classic endpoint currently serves only `sana`; requests for other names silently fall back). For commercial work, use a paid key from https://enter.pollinations.ai.
- `nano_banana` reads `gemini_api_key` and `model_id`.
- `placeholder` needs no credentials and is only for previews/debugging.

## Provenance

- Pollinations images embed EXIF `Make: sana` and the full prompt in `UserComment`.
- HuggingFace images are saved as PNG by the current code.
- Gemini images carry an invisible SynthID watermark.

Keep the originals and do not strip metadata — it is your audit trail. A per-project `licenses.json` is not required today, but record the provider/model/date if a video is monetized.

## License history (important)

- Sana-Sprint weights were relicensed to **Apache-2.0 on 2026-07-31**. Images generated before that date through the free Pollinations endpoint were produced under a **non-commercial** NVIDIA license. Do not use those in monetized uploads unless regenerated.
- FLUX.1-schnell is Apache-2.0. FLUX.1-dev and the dev tools are non-commercial.
- ElevenLabs (TTS) requires a **paid plan** for commercial use; `eleven_v3` is GA and covered on paid plans.
- Remotion is free for **individuals and teams of ≤3**; larger teams need a company license.

## Sources

- Pollinations terms — https://pollinations.ai/terms
- Pollinations classic API docs — https://github.com/pollinations/pollinations/blob/master/APIDOCS.md
- FLUX.1-schnell model card — https://huggingface.co/black-forest-labs/FLUX.1-schnell
- Black Forest Labs licensing — https://bfl.ai/pricing/licensing
- Sana-Sprint model card — https://huggingface.co/Efficient-Large-Model/Sana_Sprint_1.6B_1024px
- NVIDIA Open Model License — https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/
- Gemini API terms — https://ai.google.dev/gemini-api/terms
- ElevenLabs commercial use — https://elevenlabs.io/docs/help-center/legal/can-i-publish-the-content-i-generate-on-the-platform
- Remotion license FAQ — https://www.remotion.dev/docs/license/faq

Not legal advice. Verify the current terms before monetized use.
