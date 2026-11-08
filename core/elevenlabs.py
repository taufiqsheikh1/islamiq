"""core/elevenlabs.py — ElevenLabs TTS-with-timestamps REST wrapper."""
import base64
import time
import requests
from core.config import load, get_api_key

BASE_URL = "https://api.elevenlabs.io/v1/text-to-speech"


def synthesize_with_timestamps(text: str) -> dict | None:
    """
    Calls /v1/text-to-speech/{voice_id}/with-timestamps.

    Note: eleven_v3 does NOT support previous_text / next_text — the API returns
    a 400 unsupported_model error if those fields are present. They are not sent.

    Returns the parsed JSON response dict on success, None after all retries fail.
    """
    cfg = load()["tts"]
    api_key = get_api_key("elevenlabs_api_key")
    voice_id = cfg["voice_id"]

    url = f"{BASE_URL}/{voice_id}/with-timestamps"
    headers = {
        "xi-api-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "text": text,
        "model_id": cfg["model_id"],
        "voice_settings": {
            "stability": cfg["stability"],
            "similarity_boost": cfg["similarity_boost"],
        },
    }

    timeout = cfg.get("timeout", 120)
    retries = cfg.get("retries", 3)

    for attempt in range(retries):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            # Never print headers — they contain the API key.
            print(f"  [warn] ElevenLabs API {r.status_code} (attempt {attempt+1}): {r.text[:300]}")
        except Exception as e:
            print(f"  [warn] Request error (attempt {attempt+1}): {type(e).__name__}")
        if attempt < retries - 1:
            time.sleep(2 ** attempt)

    return None


def save_audio(audio_base64: str, out_path) -> None:
    """Decode base64 audio and write it to out_path."""
    audio_bytes = base64.b64decode(audio_base64)
    with open(out_path, "wb") as f:
        f.write(audio_bytes)
