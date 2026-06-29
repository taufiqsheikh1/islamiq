"""pipeline/planner.py — script.txt + audio.mp3 + script.srt → plan.json

Architecture (v3 — two LLM calls, both meaning-only, no layout):

  Call 1 (topics):     script.txt + total_duration (context only)
                        → portions: [{id, role, topic}]
                        Pure meaning-based split. No timing, no layout.

  Call 2 (boundaries):  the full merged script.srt + the portion list, ALL AT ONCE
                        → {id, start_idx, end_idx} per portion
                        Seeing every portion and the whole transcript together is
                        what lets the LLM guarantee no gaps/overlaps between
                        adjacent portions.

  After both calls, pure Python:
    - resolves start_idx/end_idx → camera_start/camera_end from real SRT timestamps
    - total_duration always comes from ffprobe on the real audio, not from SRT
    - the LAST portion's camera_end is forced to the true audio duration, not the
      last SRT timestamp — SRT only marks the end of SPEECH, not the end of the
      audio/video. Tail silence (room tone, fade, etc.) must not be cut off.

Rule: LLM reads meaning (twice — once for topics, once for boundaries).
      Code reads numbers. Grid layout and image prompts are NOT decided here —
      see pipeline/designer.py.
"""
import json
import subprocess
from pathlib import Path
from core import srt, llm, config


def _audio_duration(audio_path: Path) -> float:
    """True audio duration via ffprobe — never guess from SRT last timestamp."""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        capture_output=True, text=True,
    )
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"ffprobe failed on {audio_path}: {r.stderr.strip()}")
    return float(r.stdout.strip())


def _srt_as_indexed_lines(segments: list[dict]) -> str:
    """One line per SRT segment, prefixed with its real index — what the
    boundary-resolution LLM call reads. Plain timestamps included for context
    only; the LLM is told to output indices, not timestamps."""
    lines = []
    for s in segments:
        lines.append(f"[{s['index']}] ({s['start']:.2f}s–{s['end']:.2f}s) {s['text']}")
    return "\n".join(lines)


def _resolve_boundaries_from_indices(portions: list[dict], boundary_map: dict[int, dict],
                                      segments: list[dict], total_duration: float) -> None:
    """Fill start_idx, end_idx, camera_start, camera_end on every portion from the
    LLM-resolved indices. Enforces full coverage and ordering as a safety net —
    the LLM is asked to do this correctly, but code double-checks.
    """
    n = len(segments)

    for p in portions:
        b = boundary_map.get(p["id"])
        if b is None:
            print(f"  ⚠  Portion {p['id']}: no boundary returned by LLM — "
                  f"will be patched from neighbours")
            p["start_idx"] = None
            p["end_idx"] = None
            continue
        s0 = max(1, min(n, int(b.get("start_idx", 1))))
        s1 = max(1, min(n, int(b.get("end_idx", n))))
        if s1 < s0:
            s0, s1 = s1, s0
        p["start_idx"] = s0
        p["end_idx"] = s1

    # Patch any missing portions using neighbours, then enforce contiguous,
    # non-overlapping, full coverage ordered by start_idx.
    portions.sort(key=lambda p: p["id"])
    for i, p in enumerate(portions):
        if p["start_idx"] is None:
            prev_end = portions[i - 1]["end_idx"] if i > 0 else 0
            p["start_idx"] = prev_end + 1
            p["end_idx"] = prev_end + 1

    portions.sort(key=lambda p: p["start_idx"])
    for i in range(len(portions) - 1):
        curr, nxt = portions[i], portions[i + 1]
        if curr["end_idx"] >= nxt["start_idx"]:
            curr["end_idx"] = nxt["start_idx"] - 1
        elif curr["end_idx"] < nxt["start_idx"] - 1:
            curr["end_idx"] = nxt["start_idx"] - 1
    if portions:
        portions[0]["start_idx"] = 1
        portions[-1]["end_idx"] = n

    # Resolve real timestamps from final indices
    for p in portions:
        s0, s1 = p["start_idx"], p["end_idx"]
        if s1 < s0:
            s1 = s0
        p["camera_start"] = round(segments[s0 - 1]["start"], 3)
        p["camera_end"] = round(segments[s1 - 1]["end"], 3)

    # The SRT only marks the end of SPEECH, not the end of the audio/video.
    # Extend the final portion to the true audio duration so tail silence
    # (room tone, fade-out, etc.) is never cut off in the rendered output.
    if portions:
        portions[-1]["camera_end"] = max(portions[-1]["camera_end"], total_duration)


def run(project: str):
    cfg  = config.load()
    proj = config.project_dir(project)

    script_path = proj / "script.txt"
    srt_path    = proj / "script.srt"
    audio_path  = proj / "audio.mp3"
    out_path    = proj / "plan.json"

    if not script_path.exists():
        raise FileNotFoundError(f"script.txt not found in {proj}")
    if not srt_path.exists():
        raise FileNotFoundError(f"script.srt not found in {proj} — run tts first.")
    if not audio_path.exists():
        raise FileNotFoundError(f"audio.mp3 not found in {proj} — run tts first.")

    script_text    = script_path.read_text(encoding="utf-8")
    segments       = srt.parse(srt_path)
    total_duration = _audio_duration(audio_path)
    srt_end        = segments[-1]["end"] if segments else 0.0
    tail_silence   = total_duration - srt_end

    print(f"  📄 {len(segments)} SRT segments")
    print(f"  📝 script.txt: {len(script_text)} chars")
    print(f"  🎧 audio: {total_duration:.3f}s  "
          f"(speech ends at {srt_end:.3f}s, +{tail_silence:.3f}s tail silence)")

    # ---- Call 1: topics (meaning only, no timing, no layout) ----
    print(f"  🤖 Calling LLM for topic split ({cfg['llm']['model_plan']})...")
    topics_tpl = (Path(__file__).parent.parent / "prompts" / "planner_topics.txt").read_text(encoding="utf-8")
    topics_prompt = (topics_tpl
                      .replace("{script_text}",    script_text)
                      .replace("{audio_duration}", f"{total_duration:.1f}"))

    topics_result = llm.ask_json(topics_prompt, model=cfg["llm"]["model_plan"], temperature=0.3)
    if topics_result is None or "portions" not in topics_result:
        raise RuntimeError("Planner LLM (topics call) returned no valid JSON.")

    title    = topics_result.get("title", "Islamic Video")
    portions = topics_result["portions"]
    for p in portions:
        p.setdefault("role", "verse_reveal")

    print(f"  ✓ {len(portions)} portion(s) identified")

    # ---- Call 2: boundaries (all portions + full SRT at once) ----
    print(f"  🤖 Calling LLM for boundary resolution ({cfg['llm']['model_plan']})...")
    boundaries_tpl = (Path(__file__).parent.parent / "prompts" / "planner_boundaries.txt").read_text(encoding="utf-8")
    portions_for_prompt = [{"id": p["id"], "role": p["role"], "topic": p["topic"]} for p in portions]
    boundaries_prompt = (boundaries_tpl
                          .replace("{portions_json}", json.dumps(portions_for_prompt, ensure_ascii=False, indent=2))
                          .replace("{srt_text}",      _srt_as_indexed_lines(segments)))

    boundaries_result = llm.ask_json(boundaries_prompt, model=cfg["llm"]["model_plan"], temperature=0.1)
    if boundaries_result is None or "portions" not in boundaries_result:
        raise RuntimeError("Planner LLM (boundaries call) returned no valid JSON.")

    boundary_map = {b["id"]: b for b in boundaries_result["portions"]}
    _resolve_boundaries_from_indices(portions, boundary_map, segments, total_duration)

    plan = {
        "title": title,
        "total_duration": total_duration,
        "portions": portions,
    }

    out_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  ✓ plan.json — {len(portions)} portions")

    print()
    print(f"  {'ID':<4} {'Role':<14} {'Segments':<12} {'Start':>8} {'End':>8}")
    print(f"  {'--':<4} {'----':<14} {'--------':<12} {'-----':>8} {'---':>8}")
    for p in portions:
        seg_range = f"{p['start_idx']}–{p['end_idx']}"
        print(f"  {p['id']:<4} {p['role']:<14} {seg_range:<12} "
              f"{p['camera_start']:>8.3f} {p['camera_end']:>8.3f}")

    return plan
