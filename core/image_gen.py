"""core/image_gen.py — image generation wrapper.

Providers:
  - placeholder      : solid-colour debug image (no API)
  - huggingface      : HuggingFace Inference API — generous free tier, FLUX.1-dev
  - pollinations     : free, no API key needed (rate-limited)
  - nano_banana      : Gemini native image gen (requires billing)
"""
import base64
import time
import requests
from pathlib import Path
from urllib.parse import quote
from core.config import load, get_api_key


QUALITY_PREFIX = (
    "8K, highly detailed, photorealistic, cinematic lighting, "
    "professional color grading, atmospheric, masterpiece, sharp focus"
)

QUALITY_SUFFIX = (
    "no text, no calligraphy, no letters, no inscriptions, "
    "no watermarks, no logos, no writing of any kind"
)


def build_full_prompt(prompt: str, aspect_ratio: str | None = None,
                       provider: str = "huggingface") -> str:
    """Build the complete prompt sent to the image model.

    For HuggingFace FLUX we front-load quality keywords and negative constraints
    since FLUX responds well to structured prompts prefixed with quality tags.
    """
    clean_prompt = prompt.replace("[CONTAINS_TEXT]", "").strip()

    if provider == "huggingface":
        ar_hint = f"{aspect_ratio} aspect ratio, " if aspect_ratio else ""
        return f"{QUALITY_PREFIX}, {ar_hint}{clean_prompt}, {QUALITY_SUFFIX}"

    # Legacy format for pollinations / nano_banana
    suffix_parts = [QUALITY_SUFFIX]
    if aspect_ratio:
        suffix_parts.insert(0, f"Compose for a {aspect_ratio} aspect ratio image.")
    return f"{clean_prompt}\n\n{' '.join(suffix_parts)}"


def generate(prompt: str, out_path: Path, aspect_ratio: str | None = None,
             seed: int | None = None) -> bool:
    """
    Generate an image from a prompt, save to out_path.
    seed ensures distinct images for identical prompts across scenes.
    Returns True on success.
    """
    cfg = load()["image_gen"]
    provider = cfg.get("provider", "placeholder")

    out_path.parent.mkdir(parents=True, exist_ok=True)

    if provider == "placeholder":
        return generate_placeholder(prompt, out_path)
    elif provider == "huggingface":
        return _generate_huggingface(prompt, out_path, cfg, aspect_ratio, seed)
    elif provider == "pollinations":
        return _generate_pollinations(prompt, out_path, cfg, aspect_ratio, seed)
    elif provider == "nano_banana":
        return _generate_nano_banana(prompt, out_path, cfg, aspect_ratio)
    else:
        raise ValueError(f"Unknown image_gen provider: {provider}")


# ── pollinations (free, no API key) ──────────────────────────────────────────

# Use a consistent referrer to group requests and get higher rate limits.
_POLLINATIONS_HEADERS = {
    "Referer": "https://islamiq.app",
}

_POLLINATIONS_WAIT_SEC = 6.0  # seconds between requests to avoid 429


def _generate_pollinations(prompt: str, out_path: Path, cfg: dict,
                           aspect_ratio: str | None, seed: int | None = None) -> bool:
    """Generate via Pollinations.AI — free, no API key, anonymous access.

    GET https://image.pollinations.ai/prompt/{prompt}
    Rate limit ~1 concurrent request for anonymous (configurable via referrer).
    """
    timeout = cfg.get("timeout", 90)
    model = cfg.get("pollinations_model", "flux")
    dims = _aspect_to_dims(aspect_ratio, cfg)

    quality = (
        "cinematic, photorealistic, highly detailed, professional lighting, "
        "warm atmosphere, 8K, sharp focus, beautiful composition"
    )
    full_prompt = f"{quality}. {build_full_prompt(prompt, aspect_ratio, provider='pollinations')}"

    url = "https://image.pollinations.ai/prompt/" + quote(full_prompt)
    image_seed = seed if seed is not None else (hash(prompt) & 0xFFFFFFFF)
    params = {
        "width": dims["w"],
        "height": dims["h"],
        "model": model,
        "nologo": "true",
        "seed": str(image_seed),
    }

    for attempt in range(cfg.get("pollinations_retries", 4)):
        try:
            r = requests.get(url, params=params, headers=_POLLINATIONS_HEADERS,
                             timeout=timeout)
            if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image"):
                out_path.write_bytes(r.content)
                return True
            elif r.status_code in (402, 429):
                # Anonymous tier: 1 image / 45 s per IP (FREE_LIMIT). Wait it out.
                wait = 46 if r.status_code == 402 else _POLLINATIONS_WAIT_SEC * (attempt + 1)
                print(f"  [warn] Pollinations rate limited, waiting {wait}s "
                      f"(attempt {attempt + 1})...")
                time.sleep(wait)
            elif r.status_code == 404:
                # Transient upstream 404s happen on the legacy endpoint; retry.
                print(f"  [warn] Pollinations 404 (attempt {attempt + 1}), retrying...")
                time.sleep(10)
            else:
                detail = r.text[:150] if not r.headers.get("Content-Type", "").startswith("image") else "[image error]"
                print(f"  [warn] Pollinations {r.status_code}: {detail}")
                break
        except Exception as e:
            print(f"  [warn] Pollinations request error: {type(e).__name__}")
            time.sleep(3 * (attempt + 1))

    return False


def _aspect_to_dims(aspect_ratio: str | None, cfg: dict) -> dict:
    """Map an aspect-ratio string to pixel dimensions within Pollinations'
    legacy 768x768 (589,824 px) free-tier area cap."""
    max_area = 768 * 768
    res = load()["resolution"]
    base_w, base_h = res["width"], res["height"]
    if aspect_ratio:
        try:
            aw, ah = aspect_ratio.split(":")
            aw, ah = int(aw), int(ah)
        except Exception:
            aw = ah = 0
        if aw and ah:
            w = int(((max_area * aw) / ah) ** 0.5)
            h = int((w * ah) / aw)
            return {"w": w - (w % 8), "h": h - (h % 8)}
    scale = (max_area / float(base_w * base_h)) ** 0.5
    return {"w": int(base_w * scale) - (int(base_w * scale) % 8),
            "h": int(base_h * scale) - (int(base_h * scale) % 8)}


# ── placeholder ────────────────────────────────────────────────────────────

def generate_placeholder(prompt: str, out_path: Path) -> bool:
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (1920, 1080), color=(15, 20, 35))
        draw = ImageDraw.Draw(img)
        draw.text((60, 60), f"[IMAGE PLACEHOLDER]", fill=(100, 80, 40))
        draw.text((60, 110), prompt[:120], fill=(70, 60, 40))
        img.save(out_path, "PNG")
        return True
    except Exception as e:
        print(f"  [warn] Placeholder image failed: {e}")
        return False


# ── nano banana (gemini-2.5-flash-image) ────────────────────────────────────

def _generate_nano_banana(prompt: str, out_path: Path, cfg: dict,
                           aspect_ratio: str | None) -> bool:
    """Single attempt, no retries — if the free tier is blocking image gen (the
    common case right now), retrying just burns time without changing the outcome.
    Caller falls back to a manual-generation prompt on any failure."""
    api_key = get_api_key("gemini_api_key")
    model = cfg.get("model_id", "gemini-2.5-flash-image")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models"
        f"/{model}:generateContent?key={api_key}"
    )

    full_prompt = build_full_prompt(prompt, aspect_ratio)

    payload = {
        "contents": [{"role": "user", "parts": [{"text": full_prompt}]}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }

    timeout = cfg.get("timeout", 60)

    try:
        r = requests.post(url, json=payload, timeout=timeout)
        if r.status_code == 200:
            parts = r.json()["candidates"][0]["content"]["parts"]
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    img_bytes = base64.b64decode(inline["data"])
                    out_path.write_bytes(img_bytes)
                    return True
            print(f"  [warn] Response had no image data")
        elif r.status_code == 429:
            print(f"  [warn] Rate limited / billing not enabled (429)")
        else:
            print(f"  [warn] API {r.status_code}: {r.text[:200]}")
    except Exception as e:
        print(f"  [warn] Request error: {type(e).__name__}")

    return False


# ── huggingface (free tier, FLUX.1-schnell / dev) ──────────────────────────

def _generate_huggingface(prompt: str, out_path: Path, cfg: dict,
                           aspect_ratio: str | None,
                           seed: int | None = None) -> bool:
    """Generate via HuggingFace Inference Providers (FLUX.1-schnell).

    Uses the official `huggingface_hub` client so provider routing and auth are
    handled by the library. Billed against the free monthly inference credit.
    """
    from huggingface_hub import InferenceClient

    model_id = cfg.get("huggingface_model", "black-forest-labs/FLUX.1-schnell")
    primary = cfg.get("huggingface_provider", "fal-ai")
    providers = [primary] + [p for p in ("nscale", "wavespeed") if p != primary]
    timeout = float(cfg.get("timeout", 120))
    retries = max(int(cfg.get("retries", 2)), len(providers))
    width = int(cfg.get("huggingface_width", 1024))
    height = int(cfg.get("huggingface_height", 576))
    steps = cfg.get("huggingface_steps")
    if steps is None:
        steps = 4 if "schnell" in model_id.lower() else 28

    full_prompt = build_full_prompt(prompt, aspect_ratio, provider="huggingface")
    token = get_api_key("huggingface_api_key")

    for attempt in range(1, retries + 1):
        provider = providers[(attempt - 1) % len(providers)]
        try:
            client = InferenceClient(provider=provider, model=model_id,
                                     token=token, timeout=timeout)
            image = client.text_to_image(
                full_prompt, width=width, height=height,
                num_inference_steps=steps,
                seed=None if seed is None else int(seed) % (2**31),
            )
            if image.mode != "RGB":
                image = image.convert("RGB")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            image.save(out_path, "PNG")
            return True
        except Exception as e:
            msg = str(e).replace("\n", " ")[:180]
            print(f"  [warn] HF/{provider} error (attempt {attempt}/{retries}): "
                  f"{type(e).__name__}: {msg}")
            if attempt < retries:
                time.sleep(3 * attempt)

    return False
