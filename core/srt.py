"""core/srt.py — parse .srt files into a clean list of segments."""
import re
from pathlib import Path


def parse(source: str | Path) -> list[dict]:
    """
    Accept a file path or raw SRT string.
    Returns: [{"index": int, "start": float, "end": float, "text": str}, ...]
    """
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source):
        text = Path(source).read_text(encoding="utf-8")
    else:
        text = source

    pattern = r"(\d+)\n(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})\n(.+?)(?=\n\n|\Z)"
    matches = re.findall(pattern, text.strip(), re.DOTALL)

    segments = []
    for m in matches:
        segments.append({
            "index": int(m[0]),
            "start": _ts(m[1]),
            "end":   _ts(m[2]),
            "text":  m[3].replace("\n", " ").strip(),
        })
    return segments


def window(segments: list[dict], start: float, end: float) -> list[dict]:
    """Return segments that overlap the [start, end] window."""
    return [s for s in segments if s["start"] < end and s["end"] > start]


def total_duration(segments: list[dict]) -> float:
    return segments[-1]["end"] if segments else 0.0


def as_text(segments: list[dict]) -> str:
    """Plain concatenated text, useful for LLM prompts."""
    return " ".join(s["text"] for s in segments)


def as_timestamped(segments: list[dict], offset: float = 0.0) -> str:
    """Timestamped lines relative to offset, useful for LLM prompts."""
    lines = []
    for s in segments:
        t = s["start"] - offset
        m, sec = divmod(t, 60)
        lines.append(f"[{int(m)}:{sec:05.2f}] {s['text']}")
    return "\n".join(lines)


def _ts(timestamp: str) -> float:
    ts = timestamp.replace(",", ".")
    h, m, s = ts.split(":")
    return round(float(h) * 3600 + float(m) * 60 + float(s), 3)
