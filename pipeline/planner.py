"""pipeline/planner.py — script.txt + audio.mp3 + script.srt → slides.json  (1 LLM call)

The LLM reads the script for meaning AND the full indexed SRT in a single pass,
producing slide boundaries as SRT line indices + one-sentence image concepts.
Pure Python validates boundaries (contiguous, non-overlapping), converts indices
to timestamps, and extends the last slide to the true audio duration.
"""

import json
import subprocess
from pathlib import Path
from core import llm, config, srt as srt_mod


def _audio_duration(audio_path: Path) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
            capture_output=True, text=True, timeout=15,
        )
        return float(out.stdout.strip())
    except Exception as e:
        raise RuntimeError(f"ffprobe failed on {audio_path}: {e}")


def _srt_as_indexed_lines(segments: list) -> str:
    lines = []
    for i, seg in enumerate(segments, 1):
        lines.append(f"{i:04d} │ {seg['start']:>9.2f}s → {seg['end']:>9.2f}s │ {seg['text']}")
    return "\n".join(lines)


def _resolve_from_indices(slides: list[dict], segments: list[dict], audio_dur: float) -> list[dict]:
    s_len = len(segments)

    for s in slides:
        s0 = max(1, min(int(s.get("start_idx", 1)), s_len))
        s1 = max(s0, min(int(s.get("end_idx", s_len)), s_len))
        s["start_idx"] = s0
        s["end_idx"] = s1
        s["start_time"] = segments[s0 - 1]["start"]
        s["end_time"] = segments[s1 - 1]["end"]

    slides.sort(key=lambda s: s["start_idx"])

    # Enforce contiguous coverage: each slide ends right before the next starts
    for i in range(len(slides) - 1):
        nxt = slides[i + 1]["start_idx"]
        if slides[i]["end_idx"] >= nxt:
            slides[i]["end_idx"] = nxt - 1
        slides[i]["end_time"] = segments[slides[i]["end_idx"] - 1]["end"]

    # Repair gaps: if next slide doesn't start immediately after current, patch
    for i in range(len(slides) - 1):
        expected = slides[i]["end_idx"] + 1
        actual = slides[i + 1]["start_idx"]
        if actual > expected:
            slides[i + 1]["start_idx"] = expected
            slides[i + 1]["start_time"] = segments[expected - 1]["start"]

    slides[0]["start_idx"] = 1
    slides[0]["start_time"] = 0.0
    slides[-1]["end_idx"] = s_len
    slides[-1]["end_time"] = audio_dur

    return slides


def run(project: str):
    cfg = config.load()
    proj = config.project_dir(project)

    script_path = proj / "script.txt"
    srt_path = proj / "script.srt"
    audio_path = proj / "audio.mp3"

    for name, path in [("script.txt", script_path), ("script.srt", srt_path), ("audio.mp3", audio_path)]:
        if not path.exists():
            raise FileNotFoundError(f"{name} not found in {proj} — run tts first.")

    script = script_path.read_text(encoding="utf-8")
    segments = srt_mod.parse(srt_path.read_text(encoding="utf-8"))
    if not segments:
        raise RuntimeError("script.srt is empty — check tts output.")
    total_duration = _audio_duration(audio_path)

    print(f"  📖 Script: {len(script)} chars, {len(segments)} SRT segments, "
          f"{total_duration:.1f}s audio")

    srt_indexed = _srt_as_indexed_lines(segments)

    prompt_tpl = (Path(__file__).parent.parent / "prompts" / "planner.txt").read_text(encoding="utf-8")
    prompt = (prompt_tpl
              .replace("{script_text}", script)
              .replace("{srt_indexed}", srt_indexed)
              .replace("{total_duration}", f"{total_duration:.1f}"))

    print(f"  🧠 Calling LLM ({cfg['llm']['model_plan']})...")
    result = llm.ask_json(prompt, model=cfg["llm"]["model_plan"], temperature=0.4)
    if result is None or "slides" not in result:
        raise RuntimeError("Planner LLM returned no valid JSON.")

    slides = _resolve_from_indices(result["slides"], segments, total_duration)

    out_data = {
        "title": result.get("title", "Islamic Video"),
        "total_duration": total_duration,
        "slide_count": len(slides),
        "slides": slides,
    }

    out_path = proj / "slides.json"
    out_path.write_text(json.dumps(out_data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"  ✓ slides.json — {len(slides)} slides, {total_duration:.1f}s")
    return out_data
