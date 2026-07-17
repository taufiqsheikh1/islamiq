"""core/audio_join.py — concatenate per-chunk TTS audio into one file, and offset/merge
the SRT segments that came from each chunk's own word-timing alignment.

Used by pipeline/tts.py once a script has been split (core/chunker.py) and each piece
has been sent through ElevenLabs separately. Every downstream stage (planner, etc.)
expects a single audio.mp3 + script.srt with one continuous timeline, so this is the
glue that makes the chunking invisible past the tts step.

Gap support
-----------
ElevenLabs v3 TTS clips start and end exactly at the audio boundary — no natural room
tone at sentence breaks. A short silent gap between chunks gives the narration space
to breathe at sentence boundaries without introducing any audible processing artefacts.

gap_ms is configurable in config.json -> tts.chunking.gap_ms (default 250 ms).
Set to 0 to disable entirely and fall back to the fast stream-copy concat path.

The same gap duration is fed into merge_segments so subtitle timing always matches the
real audio — segments for chunk N+1 are offset by the sum of all prior chunk durations
*plus* (N × gap_duration_seconds).

Prepend-audio support
---------------------
If prepend_audio.mp3 exists in the project directory it is placed before all generated
chunks. Its matching prepend_audio.srt (manually trimmed by the user) is prepended and
offset-merged so the final script.srt has one continuous global timeline from second 0.
A gap is inserted after the prepend audio just like between any two chunks.
"""
import subprocess
import tempfile
from pathlib import Path


# ---------------------------------------------------------------------------
# Probing
# ---------------------------------------------------------------------------

def probe_duration(path: Path) -> float:
    """Real duration of an audio file via ffprobe, in seconds."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, timeout=15,
    )
    return float(out.stdout.strip())


# ---------------------------------------------------------------------------
# Silence generation
# ---------------------------------------------------------------------------

def make_silence(duration_ms: int, out_path: Path) -> None:
    """Generate a short silent MP3 of exactly `duration_ms` milliseconds."""
    dur_sec = duration_ms / 1000.0
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"aevalsrc=0:s=44100:c=stereo:d={dur_sec:.4f}",
        "-c:a", "libmp3lame", "-q:a", "9",
        str(out_path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg silence gen failed:\n{r.stderr[-2000:]}")


# ---------------------------------------------------------------------------
# Concatenation
# ---------------------------------------------------------------------------

def concat_audio(
    chunk_paths: list[Path],
    out_path: Path,
    gap_ms: int = 0,
    _tmp_dir: Path | None = None,
) -> list[float]:
    """
    Concatenate MP3 files in order into a single file at out_path.

    gap_ms   — milliseconds of silence inserted between every pair of chunks.
               0 = no gap (raw stream-copy concat, fastest path).
    _tmp_dir — optional scratch directory for the silence clip. Passed in by
               tts.py when keep_chunks is True so scratch stays alongside the
               kept chunks. When None a system temp dir is used and cleaned up
               automatically.

    Returns a list of the *raw* chunk durations (measured before any gap is
    added). tts.py passes this list straight to merge_segments, which handles
    the gap accounting separately via gap_sec — keeping the two concerns apart.
    """
    if not chunk_paths:
        raise ValueError("concat_audio: no chunk files given")

    # Measure raw durations for every chunk up front.
    raw_durations = [probe_duration(p) for p in chunk_paths]

    if len(chunk_paths) == 1 and gap_ms == 0:
        out_path.write_bytes(chunk_paths[0].read_bytes())
        return raw_durations

    if gap_ms == 0:
        # Fast path: no gaps — stream-copy concat, no temp files needed.
        _stream_copy_concat(chunk_paths, out_path)
        return raw_durations

    # --- Gap path: interleave a silence clip between every pair of chunks ---
    use_external_tmp = _tmp_dir is not None
    if use_external_tmp:
        tmp = _tmp_dir
        tmp.mkdir(exist_ok=True)
        silence_path = tmp / "_gap_silence.mp3"
        cleanup_silence = True
    else:
        _td = tempfile.TemporaryDirectory()
        tmp = Path(_td.name)
        silence_path = tmp / "_gap_silence.mp3"
        cleanup_silence = False   # TemporaryDirectory handles it

    try:
        make_silence(gap_ms, silence_path)

        # Build ordered file list: chunk, silence, chunk, silence, ..., chunk
        ordered: list[Path] = []
        for idx, chunk_path in enumerate(chunk_paths):
            ordered.append(chunk_path)
            if idx < len(chunk_paths) - 1:
                ordered.append(silence_path)

        _stream_copy_concat(ordered, out_path)

    finally:
        if cleanup_silence:
            silence_path.unlink(missing_ok=True)
        elif not use_external_tmp:
            _td.cleanup()

    return raw_durations


def _stream_copy_concat(paths: list[Path], out_path: Path) -> None:
    """Inner concat using ffmpeg concat demuxer, with re-encode fallback."""
    list_path = out_path.parent / f"_{out_path.stem}_concat_list.txt"
    list_path.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in paths),
        encoding="utf-8",
    )
    try:
        cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0",
               "-i", str(list_path), "-c", "copy", str(out_path)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            # Mismatched MP3 framing -> re-encode fallback
            cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0",
                   "-i", str(list_path), "-c:a", "libmp3lame", "-q:a", "2", str(out_path)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"ffmpeg concat failed:\n{r.stderr[-2000:]}")
    finally:
        list_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# SRT merging
# ---------------------------------------------------------------------------

def merge_segments(
    chunk_segments: list[list[dict]],
    chunk_durations: list[float],
    gap_sec: float = 0.0,
) -> list[dict]:
    """
    Merge per-chunk SRT segment lists into one global-timeline list.

    chunk_durations are the raw audio durations (as returned by concat_audio).
    gap_sec matches the gap that was inserted between chunks in the audio, so
    subtitle offsets stay in sync with the actual concatenated file.

    A gap is added after every chunk except the last — same rule as concat_audio.
    Prepend segments work naturally: pass them as chunk_segments[0] with their
    real duration as chunk_durations[0] and the gap is applied after them too.
    """
    merged = []
    offset = 0.0
    for i, (segments, duration) in enumerate(zip(chunk_segments, chunk_durations)):
        for seg in segments:
            merged.append({
                "text":  seg["text"],
                "start": round(seg["start"] + offset, 3),
                "end":   round(seg["end"]   + offset, 3),
            })
        offset += duration
        if i < len(chunk_durations) - 1:
            offset += gap_sec
    return merged
