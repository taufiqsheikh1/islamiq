"""core/config.py — loads and validates config.json once, shared everywhere."""
import json
from pathlib import Path

_cfg = None
_secrets = None
_root = Path(__file__).parent.parent  # repo root


def load() -> dict:
    global _cfg
    if _cfg is not None:
        return _cfg
    path = _root / "config.json"
    if not path.exists():
        raise FileNotFoundError(f"config.json not found at {path}")
    with open(path) as f:
        _cfg = json.load(f)
    _validate(_cfg)
    return _cfg


def load_secrets() -> dict:
    """Load secrets.json from the repo root. Never committed — see secrets.example.json."""
    global _secrets
    if _secrets is not None:
        return _secrets
    path = _root / "secrets.json"
    if not path.exists():
        raise FileNotFoundError(
            "secrets.json not found. Copy secrets.example.json → secrets.json "
            "and fill in your API key."
        )
    with open(path) as f:
        _secrets = json.load(f)
    return _secrets


def get_api_key(name: str) -> str:
    """
    Return an API key by name from secrets.json (e.g. 'gemini_api_key').
    Raises clearly if the file is missing or the key is still a placeholder.
    """
    secrets = load_secrets()
    value = secrets.get(name, "")
    if not value or value.startswith("YOUR_"):
        raise ValueError(
            f"secrets.json: '{name}' is not set. "
            f"Open secrets.json and replace the placeholder with your real key."
        )
    return value


def project_dir(name: str) -> Path:
    cfg = load()
    return (_root / cfg["projects_path"] / name).resolve()


def _validate(cfg: dict):
    required = ["projects_path", "resolution", "llm", "tts", "image_gen", "render"]
    missing = [k for k in required if k not in cfg]
    if missing:
        raise ValueError(f"config.json missing keys: {missing}")
