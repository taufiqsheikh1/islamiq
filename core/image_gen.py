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
        return _generate_huggingface(prompt, out_path, cfg, aspect_ratio)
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
        "enhance": "true",
        "safe": "true",
        "seed": str(image_seed),
    }

    for attempt in range(cfg.get("retries", 3)):
        try:
            r = requests.get(url, params=params, headers=_POLLINATIONS_HEADERS,
                             timeout=timeout)
            if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image"):
                out_path.write_bytes(r.content)
                return True
            elif r.status_code == 429:
                wait = _POLLINATIONS_WAIT_SEC * (attempt + 1)
                print(f"  ⚠ Pollinations rate limited, waiting {wait}s "
                      f"(attempt {attempt + 1})...")
                time.sleep(wait)
            else:
                detail = r.text[:150] if not r.headers.get("Content-Type", "").startswith("image") else "[image error]"
                print(f"  ⚠ Pollinations {r.status_code}: {detail}")
                break
        except Exception as e:
            print(f"  ⚠ Pollinations request error: {type(e).__name__}")
            time.sleep(3 * (attempt + 1))

    return False


def _aspect_to_dims(aspect_ratio: str | None, cfg: dict) -> dict:
    """Map an aspect-ratio string to pixel dimensions, defaulting to config resolution."""
    res = load()["resolution"]
    base_w, base_h = res["width"], res["height"]
    if aspect_ratio:
        try:
            aw, ah = aspect_ratio.split(":")
            aw, ah = int(aw), int(ah)
            base_w = 1280 if aw / ah >= 1 else 768
            base_h = int(base_w * ah / aw)
        except Exception:
            pass
    return {"w": base_w, "h": base_h}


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
        print(f"  ⚠ Placeholder image failed: {e}")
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
            print(f"  ⚠ Response had no image data")
        elif r.status_code == 429:
            print(f"  ⚠ Rate limited / billing not enabled (429)")
        else:
            print(f"  ⚠ API {r.status_code}: {r.text[:200]}")
    except Exception as e:
        print(f"  ⚠ Request error: {type(e).__name__}")

    return False


# ── huggingface (free tier, FLUX.1-schnell / dev) ──────────────────────────

def _generate_huggingface(prompt: str, out_path: Path, cfg: dict,
                           aspect_ratio: str | None) -> bool:
    """Generate via HuggingFace Inference API — generous free tier.

    Uses black-forest-labs/FLUX.1-schnell (4-step, fast, free) by default.
    FLUX.1-dev is 28-step, slower but higher quality.
    Endpoint: POST https://api-inference.huggingface.co/models/{model_id}
    Auth: Bearer <HF_TOKEN>
    """
    model_id = cfg.get("huggingface_model", "black-forest-labs/FLUX.1-schnell")
    timeout = cfg.get("timeout", 120)
    retries = cfg.get("retries", 2)

    full_prompt = build_full_prompt(prompt, aspect_ratio, provider="huggingface")
    res = load()["resolution"]
    payload = {
        "inputs": full_prompt,
        "parameters": {
            "width": res["width"],
            "height": res["height"],
            "num_inference_steps": 4 if "schnell" in model_id else 28,
        },
    }

    headers = {"Authorization": f"Bearer {get_api_key('huggingface_api_key')}"}
    url = f"https://api-inference.huggingface.co/models/{model_id}"

    for attempt in range(1, retries + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if r.status_code == 200:
                out_path.write_bytes(r.content)
                return True
            elif r.status_code == 503:
                wait = min(int(r.headers.get("x-estimated-time", 30)), 60)
                print(f"  ⏳ HF model warming up, waiting {wait}s "
                      f"(attempt {attempt}/{retries})...")
                time.sleep(wait)
            elif r.status_code == 429:
                print(f"  ⚠ HF rate limit (attempt {attempt}/{retries})")
                time.sleep(10 * attempt)
            else:
                msg = r.text[:200]
                print(f"  ⚠ HF {r.status_code}: {msg}")
                break
        except requests.Timeout:
            print(f"  ⚠ HF timeout (attempt {attempt}/{retries})")
            time.sleep(5)
        except Exception as e:
            print(f"  ⚠ HF request error: {type(e).__name__}")
            break

    return False
