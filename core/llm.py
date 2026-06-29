"""core/llm.py — Gemini REST wrapper using free API key."""
import json
import time
import re
import requests
from core.config import load, get_api_key


def ask(prompt: str, *, model: str | None = None, temperature: float = 0.4,
        max_tokens: int = 8192) -> str | None:
    """Send a prompt, return text response or None on failure."""
    cfg = load()["llm"]
    api_key = get_api_key("gemini_api_key")

    model = model or cfg["model_plan"]
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models"
        f"/{model}:generateContent?key={api_key}"
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }

    for attempt in range(cfg.get("retries", 3)):
        try:
            r = requests.post(url, json=payload, timeout=cfg.get("timeout", 60))
            if r.status_code == 200:
                parts = r.json()["candidates"][0]["content"]["parts"]
                return parts[0].get("text", "")
            print(f"  ⚠ API {r.status_code} (attempt {attempt+1}): {r.text[:200]}")
        except Exception as e:
            # Never print `e` directly — it may contain the URL (which has ?key=...)
            print(f"  ⚠ Request error (attempt {attempt+1}): {type(e).__name__}")
        time.sleep(2 ** attempt)

    return None


def ask_json(prompt: str, **kwargs) -> dict | list | None:
    """
    Ask the LLM for a JSON response. Strips markdown fences and parses.
    Returns parsed object or None on failure.
    """
    raw = ask(prompt, **kwargs)
    if raw is None:
        return None
    try:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.MULTILINE)
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        # Try to find JSON array or object within the text
        for pattern in [r"\[.*\]", r"\{.*\}"]:
            m = re.search(pattern, raw, re.DOTALL)
            if m:
                try:
                    return json.loads(m.group())
                except Exception:
                    pass
        print(f"  ⚠ JSON parse failed: {e}")
        return None
