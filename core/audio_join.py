"""core/audio_join.py — concatenate per-chunk TTS audio into one file, and offset/merge
the SRT segments that came from each chunk's own word-timing alignment.

Used by pipeline/tts.py once a script has been split (core/chunker.py) and each piece
has been sent through ElevenLabs separately. Every downstream stage (planner, etc.)
expects a single audio.mp3 + script.srt with one continuous timeline, so this is the
glue that makes the chunking invisible past the tts step.

STABLE — verified working join (built doya / noor / shifa, commit bbe9d97).
Do NOT replace the PCM gap path with MP3 stream-copy concatenation:
glued MP3 frames disagree with caption math and mix channel modes,
which breaks sync and stops browser playback.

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
import shutil
from pathlib import Path

SAMPLE_RATE = 44100
CHANNELS = 2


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


def pcm_sample_count(path: Path, sample_rate: int = SAMPLE_RATE) -> int:
    """Exact decoded sample count of an audio file.

    MMP3 container durations are frame-quantized (encoder delay + padding),
    so ffprobe duration is never exact. Counting the decoded PCM samples is
    the deterministic ground truth.
    """
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-f", "s16le", "-ac", str(CHANNELS), "-ar", str(sample_rate), "-"],
        capture_output=True, timeout=120,
    )
    if out.returncode != 0:
        raise RuntimeError(f"ffmpeg decode failed for {path}:\n{out.stderr[-2000:]}")
    return len(out.stdout) // (2 * CHANNELS)


def pcm_duration(path: Path, sample_rate: int = SAMPLE_RATE) -> float:
    """Exact decoded duration of an audio file, in seconds."""
    return pcm_sample_count(path, sample_rate) / sample_rate


def decode_to_pcm(src: Path, dst: Path, sample_rate: int = SAMPLE_RATE) -> None:
    """Decode src to raw stereo s16le PCM at dst (deterministic ground truth)."""
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src),
         "-f", "s16le", "-ac", str(CHANNELS), "-ar", str(sample_rate),
         "-acodec", "pcm_s16le", str(dst)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg PCM decode failed:\n{r.stderr[-2000:]}")


def pcm_to_mp3(pcm_path: Path, out_path: Path, sample_rate: int = SAMPLE_RATE) -> None:
    """Encode a raw stereo s16le PCM file to MP3 in a single pass."""
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "s16le", "-ac", str(CHANNELS), "-ar", str(sample_rate),
         "-i", str(pcm_path),
         "-c:a", "libmp3lame", "-q:a", "2", str(out_path)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg PCM encode failed:\n{r.stderr[-2000:]}")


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

    Returns a list of the *raw* chunk durations. When gap_ms == 0 these are the
    file's real (measured) durations. When gap_ms > 0 the durations are the
    exact PCM sample counts of each chunk (decoded) — the silence is added as
    exactly `gap_ms/1000 * SAMPLE_RATE` zero samples per boundary, so the
    returned durations plus the *exact* gap always reproduce the output file.
    """
    if not chunk_paths:
        raise ValueError("concat_audio: no chunk files given")

    # Measure raw durations for every chunk up front.
    raw_durations = [probe_duration(p) for p in chunk_paths]

    if len(chunk_paths) == 1 and gap_ms == 0:
        out_path.write_bytes(chunk_paths[0].read_bytes())
        return raw_durations

    if gap_ms > 0:
        return _concat_with_exact_pcm_gap(chunk_paths, out_path, gap_ms, _tmp_dir)

    # Fast path: no gaps — stream-copy concat, no temp files needed.
    _stream_copy_concat(chunk_paths, out_path)
    return raw_durations


def _concat_with_exact_pcm_gap(
    chunk_paths: list[Path],
    out_path: Path,
    gap_ms: int,
    _tmp_dir: Path | None,
) -> list[float]:
    """Decode chunks to PCM, splice EXACT zero-samples of silence, encode once.

    This is the deterministic path: the silence between two chunks is exactly
    `gap_ms/1000 * SAMPLE_RATE` samples — no frame rounding, no encoder delay,
    no post-hoc measurement. The whole assembled PCM stream is encoded to MP3
    in a single pass.
    """
    gap_samples = round(gap_ms / 1000.0 * SAMPLE_RATE)
    silence = b"\x00" * (gap_samples * 2 * CHANNELS)

    pcm_dir = _tmp_dir if _tmp_dir is not None else None
    manifest_tmp = None
    if pcm_dir is None:
        manifest_tmp = tempfile.TemporaryDirectory()
        pcm_dir = Path(manifest_tmp.name)
    pcm_dir.mkdir(exist_ok=True)

    chunks_pcm: list[Path] = []
    durations: list[float] = []
    assembled = None
    try:
        for i, chunk in enumerate(chunk_paths):
            pcm_path = pcm_dir / f"_pcm_{i:03d}.s16le"
            r = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(chunk),
                 "-f", "s16le", "-ac", str(CHANNELS), "-ar", str(SAMPLE_RATE),
                 "-acodec", "pcm_s16le", str(pcm_path)],
                capture_output=True, text=True,
            )
            if r.returncode != 0:
                raise RuntimeError(f"ffmpeg PCM decode failed:\n{r.stderr[-2000:]}")
            n_bytes = pcm_path.stat().st_size
            durations.append(round(n_bytes / (2 * CHANNELS) / SAMPLE_RATE, 6))
            chunks_pcm.append(pcm_path)

        # Interleave PCM chunks with exact silence blocks.
        assembled = pcm_dir / "_assembled.s16le"
        with open(assembled, "wb") as fout:
            for i, pcm_path in enumerate(chunks_pcm):
                with open(pcm_path, "rb") as fin:
                    shutil.copyfileobj(fin, fout)
                if i < len(chunks_pcm) - 1:
                    fout.write(silence)

        r = subprocess.run(
            ["ffmpeg", "-y", "-v", "error",
             "-f", "s16le", "-ac", str(CHANNELS), "-ar", str(SAMPLE_RATE),
             "-i", str(assembled),
             "-c:a", "libmp3lame", "-q:a", "2",
             str(out_path)],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg encode failed:\n{r.stderr[-2000:]}")
    finally:
        for pcm_path in chunks_pcm:
            pcm_path.unlink(missing_ok=True)
        if assembled is not None:
            assembled.unlink(missing_ok=True)
        if manifest_tmp is not None:
            manifest_tmp.cleanup()

    return durations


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
