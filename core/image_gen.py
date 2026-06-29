"""core/image_gen.py — image generation wrapper. Nano Banana (Gemini native image gen) by default."""
import base64
import requests
from pathlib import Path
from core.config import load, get_api_key


def build_full_prompt(prompt: str, aspect_ratio: str | None = None) -> str:
    """The exact text sent to the image model — also used to write manual-generation
    prompts into the missing-images manifest, so they always match what the API saw.

    The no-text constraint is ALWAYS appended, unconditionally. Images must never
    contain any text, calligraphy, inscriptions, watermarks, or logos — the slide
    renderer places all text on top via HTML/CSS. Any [CONTAINS_TEXT] tags left in
    a prompt by mistake are stripped and the constraint is still enforced.
    """
    clean_prompt = prompt.replace("[CONTAINS_TEXT]", "").strip()

    suffix_parts = ["No text, calligraphy, inscriptions, watermarks, or logos in the image."]
    if aspect_ratio:
        suffix_parts.insert(0, f"Compose for a {aspect_ratio} aspect ratio image.")

    return f"{clean_prompt}\n\n{' '.join(suffix_parts)}"


def generate(prompt: str, out_path: Path, aspect_ratio: str | None = None) -> bool:
    """
    Generate an image from a prompt, save to out_path.
    Returns True on success.

    aspect_ratio: optional hint like "16:9", "1:1", "3:4" — pass the block's
    own shape so the generated photo actually fits where it'll be placed.
    """
    cfg = load()["image_gen"]
    provider = cfg.get("provider", "placeholder")

    out_path.parent.mkdir(parents=True, exist_ok=True)

    if provider == "placeholder":
        return _generate_placeholder(prompt, out_path)
    elif provider == "nano_banana":
        return _generate_nano_banana(prompt, out_path, cfg, aspect_ratio)
    else:
        raise ValueError(f"Unknown image_gen provider: {provider}")


# ── placeholder ────────────────────────────────────────────────────────────

def _generate_placeholder(prompt: str, out_path: Path) -> bool:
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
