"""
core/timeline.py — canonical timeline model for the audio fixer.

Chunk audio files (_tts_chunks/chunk_NNN.mp3) are treated as IMMUTABLE assets.
Edits live only in the version manifests (active/applied per sentence). The
final audio.mp3 is always *rendered* from pristine chunks + stored version
clips + inter-chunk gaps — never spliced in place.

Absolute sentence/word timestamps are derived ONLY from REAL audio durations
(ffprobe), so replacing a sentence can never drift the timestamps of anything
after it. This eliminates the old bug where the alignment shifted by the
clip's character-span while the audio shifted by the clip's real duration.

The "effective version" for a sentence is:
    active, if a pending (un-applied) version is selected — used for previews;
    applied, if a version has been committed — used for the real audio.mp3;
    None (pristine chunk audio) otherwise.
Because both preview and committed renders run the SAME code path, preview
always matches what Apply produces.
"""
from __future__ import annotations
import json
import re
import subprocess
import tempfile
from pathlib import Path

from core import config, sentence_map, srt as srt_module
from core.audio_join import probe_duration, concat_audio
from core import audio_fix

_CHUNK_RE = re.compile(r"chunk_(\d+)")


# ── Small helpers ────────────────────────────────────────────────────────────

def _gap_sec() -> float:
    return config.load()["tts"]["chunking"].get("gap_ms", 250) / 1000.0


def _chunk_dir(project: str) -> Path:
    return config.project_dir(project) / "_tts_chunks"


def _chunk_files(project: str) -> list[Path]:
    return sorted(_chunk_dir(project).glob("chunk_*.mp3"))


def _chunk_index(path: Path) -> int:
    return int(_CHUNK_RE.search(path.stem).group(1))


def _version_mp3(project: str, chunk_idx: int, sent_idx: int, version: str) -> Path:
    return audio_fix._version_path(project, chunk_idx, sent_idx) / f"{version}.mp3"


def _pristine_sentences(project: str, chunk_idx: int) -> list[dict]:
    """Pristine (base) sentences for a chunk, from its alignment JSON."""
    json_path = _chunk_dir(project) / f"chunk_{chunk_idx:03d}.json"
    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    return audio_fix.alignment_to_sentences(alignment)


def _pristine_words(project: str, chunk_idx: int) -> list[dict]:
    """Pristine word timings for a chunk, from its alignment JSON."""
    json_path = _chunk_dir(project) / f"chunk_{chunk_idx:03d}.json"
    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    return audio_fix.characters_to_words(alignment)


# ── Effective versions ───────────────────────────────────────────────────────

def effective_version(project: str, chunk_idx: int, sent_idx: int,
                      manifest: dict | None = None) -> str | None:
    """Version that the current audio state uses for this sentence, or None
    for pristine. Prefers a pending `active` over the committed `applied`."""
    if manifest is None:
        manifest = audio_fix.list_versions(project, chunk_idx, sent_idx)
    versions = manifest.get("versions") or []
    active = manifest.get("active")
    applied = manifest.get("applied")

    if active and active in versions and active != applied:
        return None if active == "v0" else active
    if applied and applied in versions and applied != "v0":
        return applied
    return None


def effective_versions(project: str, chunk_idx: int) -> dict[int, str]:
    """Map sentence index -> effective version for every replaced sentence."""
    result = {}
    for i, s in enumerate(_pristine_sentences(project, chunk_idx)):
        ver = effective_version(project, chunk_idx, i)
        if ver:
            result[i] = ver
    return result


def pending_versions(project: str, chunk_idx: int) -> dict[int, str]:
    """Map sentence index -> active version for sentences not yet applied."""
    result = {}
    for i in range(len(_pristine_sentences(project, chunk_idx))):
        manifest = audio_fix.list_versions(project, chunk_idx, i)
        versions = manifest.get("versions") or []
        active = manifest.get("active")
        applied = manifest.get("applied")
        if active and active in versions and active != applied and active != "v0":
            result[i] = active
    return result


def _sentence_span(project: str, chunk_idx: int, sent_idx: int) -> float:
    s = _pristine_sentences(project, chunk_idx)[sent_idx]
    return s["end_sec"] - s["start_sec"]


# ── Durations / offsets ──────────────────────────────────────────────────────

def rendered_chunk_duration(project: str, chunk_idx: int) -> float:
    """Real duration the chunk will have after edits, without rendering.

    = pristine real chunk duration + sum(real_dur(clip) - pristine span) for
    every replaced sentence. Edges (leading/trailing silence) are untouched.
    """
    real = probe_duration(_chunk_dir(project) / f"chunk_{chunk_idx:03d}.mp3")
    delta = 0.0
    for i, ver in effective_versions(project, chunk_idx).items():
        delta += probe_duration(_version_mp3(project, chunk_idx, i, ver)) \
            - _sentence_span(project, chunk_idx, i)
    return real + delta


def chunk_start_offsets(project: str, measured: dict[int, float] | None = None) -> dict[int, float]:
    """Absolute start time of every chunk inside the final audio.

    `measured` maps chunk index -> real rendered duration (from an actual
    render); when omitted, durations are estimated via rendered_chunk_duration().
    """
    gap = _gap_sec()
    proj = config.project_dir(project)
    offsets: dict[int, float] = {}
    cumulative = 0.0

    prepend = proj / "prepend_audio.mp3"
    if prepend.exists():
        cumulative += probe_duration(prepend) + gap

    files = _chunk_files(project)
    for i, cf in enumerate(files):
        idx = _chunk_index(cf)
        offsets[idx] = cumulative
        if measured is not None:
            dur = measured.get(idx, rendered_chunk_duration(project, idx))
        else:
            dur = rendered_chunk_duration(project, idx)
        cumulative += dur
        if i < len(files) - 1 or prepend.exists():
            cumulative += gap
    return offsets


# ── Sentence computation (timestamps only) ───────────────────────────────────

def compute_sentences(project: str, measured: dict[int, float] | None = None) -> list[dict]:
    """Absolute sentence + word timestamps for the current manifest state.

    Returns one dict per sentence:
      {index, text, words:[{text,start_sec,end_sec}], start_sec, end_sec,
       chunk, local_index}
    Replaced sentences use their version clip's word timings offset to the
    sentence's absolute start; pristine sentences keep their original words.
    """
    offsets = chunk_start_offsets(project, measured)
    out: list[dict] = []

    for cf in _chunk_files(project):
        chunk_idx = _chunk_index(cf)
        pristine = _pristine_sentences(project, chunk_idx)
        words_all = _pristine_words(project, chunk_idx)
        edits = effective_versions(project, chunk_idx)
        off = offsets[chunk_idx]
        local_shift = 0.0

        for i, s in enumerate(pristine):
            span = s["end_sec"] - s["start_sec"]
            ver = edits.get(i)

            if ver:
                ver_dur = probe_duration(_version_mp3(project, chunk_idx, i, ver))
                abs_start = off + s["start_sec"] + local_shift
                abs_end = abs_start + ver_dur
                words = [
                    {
                        "text": w["text"],
                        "start_sec": round(abs_start + w["start_sec"], 3),
                        "end_sec": round(abs_start + w["end_sec"], 3),
                    }
                    for w in audio_fix.version_words(project, chunk_idx, i).get(ver, [])
                ]
                local_shift += ver_dur - span
            else:
                abs_start = off + s["start_sec"] + local_shift
                abs_end = off + s["end_sec"] + local_shift
                words = []
                for w in words_all:
                    w_start = off + local_shift + w["start"]
                    w_end = off + local_shift + w["end"]
                    if w_end > abs_start + 0.001 and w_start < abs_end - 0.001:
                        words.append({
                            "text": w["text"],
                            "start_sec": round(max(abs_start, w_start), 3),
                            "end_sec": round(min(abs_end, w_end), 3),
                        })

            out.append({
                "index": len(out),
                "text": s["text"],
                "words": words,
                "start_sec": round(abs_start, 3),
                "end_sec": round(abs_end, 3),
                "chunk": chunk_idx,
                "local_index": i,
            })

    return out


# ── Rendering ────────────────────────────────────────────────────────────────

def _stitch_chunk(project: str, chunk_idx: int, edits: dict[int, str],
                  tmpdir: Path) -> Path:
    """Cut a pristine chunk around replaced sentences and stitch in the clips."""
    chunk_dir = _chunk_dir(project)
    mp3 = chunk_dir / f"chunk_{chunk_idx:03d}.mp3"
    pristine = _pristine_sentences(project, chunk_idx)
    chunk_dur = probe_duration(mp3)
    parts: list[Path] = []
    prev_end = 0.0

    for i in sorted(edits):
        ver = edits[i]
        s = pristine[i]
        cut_start = s["start_sec"]
        cut_end = s["end_sec"]
        if cut_start - prev_end > 0.05:
            p = tmpdir / f"cut_{i}_a.mp3"
            subprocess.run([
                "ffmpeg", "-y", "-i", str(mp3),
                "-ss", f"{prev_end:.6f}", "-to", f"{cut_start:.6f}",
                "-c:a", "libmp3lame", "-q:a", "2", str(p),
            ], check=True, capture_output=True)
            parts.append(p)
        parts.append(_version_mp3(project, chunk_idx, i, ver))
        prev_end = cut_end

    if chunk_dur - prev_end > 0.05:
        p = tmpdir / "cut_final.mp3"
        subprocess.run([
            "ffmpeg", "-y", "-i", str(mp3),
            "-ss", f"{prev_end:.6f}",
            "-c:a", "libmp3lame", "-q:a", "2", str(p),
        ], check=True, capture_output=True)
        parts.append(p)

    if len(parts) == 1:
        return parts[0]

    out = tmpdir / f"chunk_{chunk_idx:03d}_stitched.mp3"
    lst = tmpdir / f"chunk_{chunk_idx:03d}_concat.txt"
    lst.write_text("\n".join(f"file '{p.resolve()}'" for p in parts), encoding="utf-8")
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", str(lst), "-c:a", "libmp3lame", "-q:a", "2", str(out),
    ], check=True, capture_output=True)
    return out


def render(project: str, out_path: Path | str) -> dict[int, float]:
    """Render the current manifest state to out_path.

    Returns measured real durations per chunk (in chunk order), which can be
    fed back to compute_sentences() so timestamps match the audio exactly.
    """
    proj = config.project_dir(project)
    out_path = Path(out_path)
    edits_all = {idx: effective_versions(project, idx) for idx in
                 (_chunk_index(cf) for cf in _chunk_files(project))}

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        paths: list[Path] = []
        prepend = proj / "prepend_audio.mp3"
        if prepend.exists():
            paths.append(prepend)
        for cf in _chunk_files(project):
            idx = _chunk_index(cf)
            edits = edits_all.get(idx, {})
            if edits:
                paths.append(_stitch_chunk(project, idx, edits, tmp))
            else:
                paths.append(cf)

        gap_ms = round(_gap_sec() * 1000)
        raw = concat_audio(paths, out_path, gap_ms=gap_ms, _tmp_dir=_chunk_dir(project))

    measured: dict[int, float] = {}
    chunk_paths = _chunk_files(project)
    prepend = proj / "prepend_audio.mp3"
    offset_in_raw = 1 if prepend.exists() else 0
    for i, cf in enumerate(chunk_paths):
        measured[_chunk_index(cf)] = raw[i + offset_in_raw]
    return measured


# ── Rebuild (audio + srt + sentence_map) ─────────────────────────────────────

def _words_to_segments(words: list[dict], *, max_words: int, max_seconds: float) -> list[dict]:
    segments: list[dict] = []
    cur: list[dict] = []

    def flush():
        if cur:
            segments.append({
                "text": " ".join(w["text"] for w in cur),
                "start": round(cur[0]["start_sec"], 3),
                "end": round(cur[-1]["end_sec"], 3),
            })

    for w in words:
        cur.append(w)
        duration = cur[-1]["end_sec"] - cur[0]["start_sec"]
        ends_sentence = w["text"].endswith(audio_fix.SENTENCE_ENDERS)
        if ends_sentence or len(cur) >= max_words or duration >= max_seconds:
            flush()
            cur = []

    flush()
    return segments


def _fmt_ts(seconds: float) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _segments_to_srt(segments: list[dict]) -> str:
    lines = []
    for i, seg in enumerate(segments, start=1):
        lines.append(str(i))
        lines.append(f"{_fmt_ts(seg['start'])} --> {_fmt_ts(seg['end'])}")
        lines.append(seg["text"])
        lines.append("")
    return "\n".join(lines)


def rebuild(project: str) -> dict:
    """Render audio.mp3 and rebuild script.srt + sentence_map.json.

    Timestamps are computed from the measured durations of the audio we just
    wrote, so the SRT/map always agree with the actual file.
    """
    proj = config.project_dir(project)
    audio_path = proj / "audio.mp3"

    measured = render(project, audio_path)

    sentences = compute_sentences(project, measured)
    tts_cfg = config.load()["tts"]
    words = [w for s in sentences for w in s["words"]]
    segments = _words_to_segments(
        words,
        max_words=tts_cfg.get("max_segment_words", 10),
        max_seconds=tts_cfg.get("max_segment_seconds", 5.0),
    )

    # Prepend audio's own SRT comes first (already trimmed to its audio).
    prepend_srt = proj / "prepend_audio.srt"
    if prepend_srt.exists():
        prepend_segs = [
            {"text": s["text"], "start": s["start"], "end": s["end"]}
            for s in srt_module.parse(prepend_srt)
        ]
        segments = prepend_segs + segments

    srt_path = proj / "script.srt"
    srt_path.write_text(_segments_to_srt(segments), encoding="utf-8")

    map_path = proj / "sentence_map.json"
    sentence_map.build_and_save(srt_path, map_path)

    return {"status": "ok", "segments": len(segments)}
