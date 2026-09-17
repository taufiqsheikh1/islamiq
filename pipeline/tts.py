"""pipeline/tts.py — script.txt -> audio.mp3 + script.srt (via ElevenLabs).

eleven_v3 has a hard 5,000-char request cap, and audio quality degrades and
generations truncate mid-script well before that on longer inputs. ElevenLabs
support recommends splitting into ~20-30s chunks and concatenating, so:

  script.txt -> core.chunker splits on Bangla sentence enders (। ॥ ? !) into
  ~300-char pieces -> one ElevenLabs call per chunk -> optional prepend audio
  prepended -> chunk audio files concatenated with optional silence gaps
  (core.audio_join) -> per-chunk SRT segments offset onto a single continuous
  timeline -> audio.mp3 + script.srt.

Every downstream stage (planner, etc.) is unaffected — it only ever sees the
final merged audio.mp3 + script.srt.

Note: eleven_v3 does NOT support previous_text / next_text context fields — the
API returns 400 if they are sent. They are not used here.

Gap toggle
----------
gap_ms controls silence inserted between chunks:
  0   -> raw concat — no silence at all. SRT offsets are purely cumulative chunk
        durations. Use this to test whether ElevenLabs' own trailing space at
        sentence boundaries is sufficient (--gap-ms 0 on CLI).
  >0  -> N ms of silence inserted between every pair of chunks via ffmpeg.

Configure in config.json -> tts.chunking.gap_ms (default 250).
Override per-run via --gap-ms N on the CLI.

Prepend audio
-------------
Place prepend_audio.mp3 + prepend_audio.srt in the project directory before
running tts. The stage will detect them, prepend the audio before all chunks,
and merge the SRT into the global timeline automatically. The SRT must already
be trimmed to match the audio (use `python trim.py` for that).

Keep-chunks toggle
------------------
Chunks are kept by default (config.json -> tts.chunking.keep_chunks: true).
This lets you listen to individual chunk_NNN.mp3 files to determine whether a
truncation is ElevenLabs-side (inside the chunk itself) or a join artefact.
Set keep_chunks: false to auto-delete after a successful join.
Pass --keep-chunks on the CLI to force-keep even when config says false.
"""
from pathlib import Path
from core import config, elevenlabs, chunker, audio_join, audio_fix, srt as srt_module

SENTENCE_ENDERS = ("।", "?", "!", "॥")


def run(project: str, keep_chunks: bool = False, gap_ms_override: int | None = None):
    cfg = config.load()
    tts_cfg = cfg["tts"]
    proj = config.project_dir(project)

    text_path  = proj / "script.txt"
    audio_path = proj / "audio.mp3"
    srt_path   = proj / "script.srt"

    if not text_path.exists():
        raise FileNotFoundError(f"script.txt not found in {proj}")

    text = text_path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"script.txt in {proj} is empty")

    chunk_cfg    = tts_cfg.get("chunking", {})
    target_chars = chunk_cfg.get("target_chars", 300)
    hard_max     = chunk_cfg.get("hard_max_chars", 480)
    keep_chunks  = keep_chunks or chunk_cfg.get("keep_chunks", True)

    # gap_ms: CLI --gap-ms takes precedence over config.json
    if gap_ms_override is not None:
        gap_ms = gap_ms_override
        gap_source = "CLI"
    else:
        gap_ms = chunk_cfg.get("gap_ms", 250)
        gap_source = "config"

    gap_sec = gap_ms / 1000.0
    gap_label = f"{gap_ms} ms (from {gap_source})" if gap_ms > 0 else f"0 ms — raw concat (from {gap_source})"

    # ------------------------------------------------------------------
    # 1. Chunk the script
    # ------------------------------------------------------------------
    chunks = chunker.chunk_script(text, target_chars=target_chars, hard_max_chars=hard_max)
    print(f"  [text] {len(text)} characters -> {len(chunks)} chunk(s) "
          f"(~{target_chars} chars target, gap: {gap_label})")

    chunk_dir = proj / "_tts_chunks"
    chunk_dir.mkdir(exist_ok=True)

    chunk_audio_paths: list[Path] = []
    chunk_segment_lists: list[list[dict]] = []

    # ------------------------------------------------------------------
    # 2. Prepend audio (optional)
    # ------------------------------------------------------------------
    prepend_audio = proj / "prepend_audio.mp3"
    prepend_srt   = proj / "prepend_audio.srt"
    has_prepend   = prepend_audio.exists()

    if has_prepend:
        if not prepend_srt.exists():
            raise FileNotFoundError(
                f"prepend_audio.mp3 found but prepend_audio.srt is missing in {proj}. "
                "Trim your SRT to match the audio with `python trim.py` then retry."
            )
        print(f"  [prepend] prepend_audio.mp3 found -- will prepend before generated chunks")
        prepend_segments = srt_module.parse(prepend_srt)
        prepend_segs_normalised = [
            {"text": s["text"], "start": s["start"], "end": s["end"]}
            for s in prepend_segments
        ]
        chunk_audio_paths.append(prepend_audio)
        chunk_segment_lists.append(prepend_segs_normalised)

    # ------------------------------------------------------------------
    # 3. ElevenLabs call per chunk (verify-and-resume: only skip if text matches)
    # ------------------------------------------------------------------
    import json as _json

    for i, chunk_text in enumerate(chunks, start=1):
        chunk_audio_path = chunk_dir / f"chunk_{i:03d}.mp3"
        align_path       = chunk_dir / f"chunk_{i:03d}.json"

        # Verify saved text matches current chunk. If config changed
        # between runs (different target_chars), the same index covers
        # different text — skip would produce garbled audio.
        can_resume = False
        if chunk_audio_path.exists() and align_path.exists():
            saved_data  = _json.loads(align_path.read_text(encoding="utf-8"))
            saved_chars = "".join(saved_data.get("characters", []))
            if saved_chars.strip() == chunk_text.strip():
                can_resume = True
            else:
                print(
                    f"  [warn] Chunk {i}/{len(chunks)} text differs from saved "
                    f"(config may have changed). Regenerating instead of reusing."
                )

        if can_resume:
            print(f"  [skip] Chunk {i}/{len(chunks)} — already generated, reusing")
            alignment = _json.loads(align_path.read_text(encoding="utf-8"))
        else:
            print(f"  [gen]  Chunk {i}/{len(chunks)} ({len(chunk_text)} chars)"
                  + f" — calling ElevenLabs ({tts_cfg['model_id']})...")

            response = elevenlabs.synthesize_with_timestamps(chunk_text)
            if response is None:
                raise RuntimeError(
                    f"ElevenLabs TTS call failed after retries on chunk {i}/{len(chunks)}."
                )

            alignment  = response.get("alignment")
            audio_b64  = response.get("audio_base64")
            if alignment is None or audio_b64 is None:
                raise RuntimeError(
                    f"ElevenLabs response missing 'alignment' or 'audio_base64' (chunk {i})."
                )

            elevenlabs.save_audio(audio_b64, chunk_audio_path)
            align_path.write_text(_json.dumps(alignment, ensure_ascii=False), encoding="utf-8")

        chunk_audio_paths.append(chunk_audio_path)

        words    = audio_fix.characters_to_words(alignment)
        segments = _words_to_segments(
            words,
            max_words=tts_cfg.get("max_segment_words", 10),
            max_seconds=tts_cfg.get("max_segment_seconds", 5.0),
        )
        chunk_segment_lists.append(segments)

    # ------------------------------------------------------------------
    # 4. Concatenate audio (with gaps)
    # ------------------------------------------------------------------
    all_paths = chunk_audio_paths   # prepend (if any) + generated chunks

    print(f"  [join] Concatenating {len(all_paths)} file(s) -> audio.mp3 "
          f"(gap: {gap_label})...")

    tmp_dir_arg = chunk_dir if keep_chunks else None

    raw_durations = audio_join.concat_audio(
        all_paths, audio_path,
        gap_ms=gap_ms,
        _tmp_dir=tmp_dir_arg,
    )
    print("  [OK] audio.mp3 written")

    # ------------------------------------------------------------------
    # 5. Merge SRT segments onto the global timeline
    # ------------------------------------------------------------------
    segments = audio_join.merge_segments(
        chunk_segment_lists,
        raw_durations,
        gap_sec=gap_sec,
    )

    srt_text = _segments_to_srt(segments)
    srt_path.write_text(srt_text, encoding="utf-8")

    # ------------------------------------------------------------------
    # 6. Clean up chunk files (unless keeping)
    # ------------------------------------------------------------------
    generated_chunk_paths = [
        p for p in chunk_audio_paths
        if p.parent == chunk_dir
    ]

    if keep_chunks:
        print(f"  [keep] Chunks kept in {chunk_dir.relative_to(proj.parent)}/")
    else:
        for p in generated_chunk_paths:
            p.unlink(missing_ok=True)
            p.with_suffix(".json").unlink(missing_ok=True)
        try:
            chunk_dir.rmdir()
        except OSError:
            pass

    total_duration = segments[-1]["end"] if segments else 0.0
    print(f"  [OK] script.srt -> {len(segments)} segments, {total_duration:.1f}s total")



# ---------------------------------------------------------------------------
# Rejoin — re-merge existing chunks without re-calling ElevenLabs
# ---------------------------------------------------------------------------

def rejoin(project: str, gap_ms_override: int | None = None,
           out_audio: Path | str | None = None, rebuild_srt: bool = True):
    """
    Re-concatenate already-generated chunks from _tts_chunks/ and rebuild
    audio.mp3 + script.srt — without calling ElevenLabs at all.

    Use this to experiment with different gap_ms values after a `tts` run.
    Requires that chunks were kept (keep_chunks: true, the default).

    The chunk audio files (chunk_NNN.mp3) are the source of truth for audio.
    The per-chunk alignment data is stored as chunk_NNN.json alongside each
    chunk audio file — these are re-read here to rebuild the SRT.

    Prepend audio (prepend_audio.mp3 + prepend_audio.srt) is also re-merged
    if present, exactly as in the normal tts run.

    out_audio:   optional alternative output path (e.g. a preview file). If
                 omitted, audio.mp3 is written as usual.
    rebuild_srt: set False to skip writing script.srt (used for previews).
    """
    cfg = config.load()
    tts_cfg = cfg["tts"]
    proj = config.project_dir(project)

    audio_path = proj / "audio.mp3" if out_audio is None else Path(out_audio)
    srt_path   = proj / "script.srt"
    chunk_dir  = proj / "_tts_chunks"

    if not chunk_dir.exists():
        raise FileNotFoundError(
            f"_tts_chunks/ not found in {proj}. "
            "Run `tts` first with keep_chunks enabled (the default)."
        )

    # Resolve gap
    if gap_ms_override is not None:
        gap_ms = gap_ms_override
        gap_source = "CLI"
    else:
        gap_ms = tts_cfg.get("chunking", {}).get("gap_ms", 250)
        gap_source = "config"

    gap_sec   = gap_ms / 1000.0
    gap_label = (f"{gap_ms} ms (from {gap_source})" if gap_ms > 0
                 else f"0 ms — raw concat (from {gap_source})")

    # ------------------------------------------------------------------
    # 1. Discover chunk files in order
    # ------------------------------------------------------------------
    import json as _json
    chunk_audio_files = sorted(chunk_dir.glob("chunk_*.mp3"))
    if not chunk_audio_files:
        raise FileNotFoundError(
            f"No chunk_NNN.mp3 files found in {chunk_dir}. "
            "Re-run `tts` to regenerate them."
        )

    print(f"  [found] Found {len(chunk_audio_files)} chunk(s) in _tts_chunks/")

    # ------------------------------------------------------------------
    # 2. Load per-chunk alignment JSON to rebuild SRT segments
    # ------------------------------------------------------------------
    chunk_audio_paths:    list[Path]       = []
    chunk_segment_lists:  list[list[dict]] = []

    # Prepend audio (optional) — same logic as tts.run()
    prepend_audio = proj / "prepend_audio.mp3"
    prepend_srt   = proj / "prepend_audio.srt"
    has_prepend   = prepend_audio.exists()

    if has_prepend:
        if not prepend_srt.exists():
            raise FileNotFoundError(
                f"prepend_audio.mp3 found but prepend_audio.srt missing in {proj}."
            )
        print(f"  [prepend] prepend_audio.mp3 found — will prepend before chunks")
        prepend_segs = srt_module.parse(prepend_srt)
        chunk_audio_paths.append(prepend_audio)
        chunk_segment_lists.append([
            {"text": s["text"], "start": s["start"], "end": s["end"]}
            for s in prepend_segs
        ])

    for chunk_path in chunk_audio_files:
        align_path = chunk_path.with_suffix(".json")
        if not align_path.exists():
            raise FileNotFoundError(
                f"Alignment data {align_path.name} missing from _tts_chunks/. "
                "Re-run `tts` to regenerate — rejoin needs the .json files."
            )
        alignment = _json.loads(align_path.read_text(encoding="utf-8"))
        words    = audio_fix.characters_to_words(alignment)
        segments = _words_to_segments(
            words,
            max_words=tts_cfg.get("max_segment_words", 10),
            max_seconds=tts_cfg.get("max_segment_seconds", 5.0),
        )
        chunk_audio_paths.append(chunk_path)
        chunk_segment_lists.append(segments)

    # ------------------------------------------------------------------
    # 3. Concatenate audio
    # ------------------------------------------------------------------
    print(f"  [join] Concatenating {len(chunk_audio_paths)} file(s) -> {audio_path.name} "
          f"(gap: {gap_label})...")

    raw_durations = audio_join.concat_audio(
        chunk_audio_paths, audio_path,
        gap_ms=gap_ms,
        _tmp_dir=chunk_dir,
    )
    print(f"  [OK] {audio_path.name} written")

    # ------------------------------------------------------------------
    # 4. Rebuild SRT (skipped for preview builds)
    # ------------------------------------------------------------------
    total_duration = 0.0
    if rebuild_srt:
        merged = audio_join.merge_segments(
            chunk_segment_lists,
            raw_durations,
            gap_sec=gap_sec,
        )
        srt_text = _segments_to_srt(merged)
        srt_path.write_text(srt_text, encoding="utf-8")

        total_duration = merged[-1]["end"] if merged else 0.0
        print(f"  [OK] script.srt -> {len(merged)} segments, {total_duration:.1f}s total")
    else:
        n = len(raw_durations)
        total_duration = sum(raw_durations) + gap_sec * max(0, n - 1)
        print(f"  [skip] script.srt not rebuilt (preview build, {total_duration:.1f}s)")

    return total_duration


def _words_to_segments(
    words: list[dict], *, max_words: int, max_seconds: float
) -> list[dict]:
    segments: list[dict] = []
    cur: list[dict] = []

    def flush():
        if cur:
            segments.append({
                "text":  " ".join(w["text"] for w in cur),
                "start": cur[0]["start"],
                "end":   cur[-1]["end"],
            })

    for w in words:
        cur.append(w)
        duration      = cur[-1]["end"] - cur[0]["start"]
        ends_sentence = w["text"].endswith(SENTENCE_ENDERS)
        if ends_sentence or len(cur) >= max_words or duration >= max_seconds:
            flush()
            cur = []

    flush()
    return segments


def _segments_to_srt(segments: list[dict]) -> str:
    lines = []
    for i, seg in enumerate(segments, start=1):
        lines.append(str(i))
        lines.append(f"{_fmt_ts(seg['start'])} --> {_fmt_ts(seg['end'])}")
        lines.append(seg["text"])
        lines.append("")
    return "\n".join(lines)


def _fmt_ts(seconds: float) -> str:
    ms = round(seconds * 1000)
    h,  ms = divmod(ms, 3600000)
    m,  ms = divmod(ms, 60000)
    s,  ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
