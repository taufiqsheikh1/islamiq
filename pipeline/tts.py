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
from core import config, elevenlabs, chunker


def run(project: str, keep_chunks: bool = False, gap_ms_override: int | None = None):
    cfg = config.load()
    tts_cfg = cfg["tts"]
    proj = config.project_dir(project)

    text_path  = proj / "script.txt"

    if not text_path.exists():
        raise FileNotFoundError(f"script.txt not found in {proj}")

    text = text_path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"script.txt in {proj} is empty")

    chunk_cfg    = tts_cfg.get("chunking", {})
    target_chars = chunk_cfg.get("target_chars", 300)
    hard_max     = chunk_cfg.get("hard_max_chars", 480)
    keep_chunks  = keep_chunks or chunk_cfg.get("keep_chunks", True)

    # gap_ms is fixed by config in the canonical timeline model (core/timeline.py).
    # A CLI override would make the freshly-generated audio disagree with any
    # later rejoin/fix — warn and ignore it, exactly like rejoin does.
    if gap_ms_override is not None:
        print(f"  [warn] gap_ms override ignored — gap is fixed by config in the timeline model")
    gap_ms   = chunk_cfg.get("gap_ms", 250)
    gap_label = f"{gap_ms} ms (from config)" if gap_ms > 0 else "0 ms — raw concat (from config)"

    # ------------------------------------------------------------------
    # 1. Chunk the script
    # ------------------------------------------------------------------
    chunks = chunker.chunk_script(text, target_chars=target_chars, hard_max_chars=hard_max)
    print(f"  [text] {len(text)} characters -> {len(chunks)} chunk(s) "
          f"(~{target_chars} chars target, gap: {gap_label})")

    chunk_dir = proj / "_tts_chunks"
    chunk_dir.mkdir(exist_ok=True)

    # ------------------------------------------------------------------
    # 2. Prepend audio (optional) — validated, but rendered by the timeline
    # ------------------------------------------------------------------
    prepend_audio = proj / "prepend_audio.mp3"
    prepend_srt   = proj / "prepend_audio.srt"

    if prepend_audio.exists():
        if not prepend_srt.exists():
            raise FileNotFoundError(
                f"prepend_audio.mp3 found but prepend_audio.srt is missing in {proj}. "
                "Trim your SRT to match the audio with `python trim.py` then retry."
            )
        print(f"  [prepend] prepend_audio.mp3 found -- will prepend before generated chunks")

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

    # ------------------------------------------------------------------
    # 4. Render audio.mp3 + script.srt + sentence_map.json from chunks
    #    via the canonical timeline (the SAME code path the audio-fixer
    #    uses) so freshly-generated and edited audio can never disagree.
    # ------------------------------------------------------------------
    print(f"  [join] Concatenating chunks -> audio.mp3 (gap: {gap_label})...")

    from core import timeline
    result = timeline.rebuild(project)

    # ------------------------------------------------------------------
    # 5. Clean up chunk files (unless keeping)
    # ------------------------------------------------------------------
    if keep_chunks:
        print(f"  [keep] Chunks kept in {chunk_dir.relative_to(proj.parent)}/")
    else:
        for p in sorted(chunk_dir.glob("chunk_*.mp3")) + sorted(chunk_dir.glob("chunk_*.json")):
            p.unlink(missing_ok=True)
        try:
            chunk_dir.rmdir()
        except OSError:
            pass

    segments = result.get("segments", 0)
    total_duration = _rebuilt_duration(project)
    print(f"  [OK] audio.mp3 + script.srt + sentence_map.json -> {segments} segments, "
          f"{total_duration:.1f}s total")



# ---------------------------------------------------------------------------
# Rejoin — re-merge existing chunks without re-calling ElevenLabs
# ---------------------------------------------------------------------------

def rejoin(project: str, gap_ms_override: int | None = None,
           out_audio: Path | str | None = None, rebuild_srt: bool = True):
    """
    Rebuild audio.mp3 + script.srt + sentence_map.json from pristine chunks
    plus any committed version clips — without calling ElevenLabs at all.

    Delegates to core.timeline.rebuild(), which is the SAME code path the
    audio-fixer uses, so edited and fresh audio can never disagree about
    timing.

    gap_ms_override: the gap is now fixed by config (tts.chunking.gap_ms) in
        the canonical timeline model; an override is ignored with a warning.
    out_audio:   optional alternative output path (audio only). If omitted,
                 audio.mp3 is rendered and script.srt + sentence_map.json are
                 rebuilt.
    rebuild_srt: ignored when out_audio is given (a bare audio render never
                 rewrites the SRT).
    """
    from core import timeline

    if gap_ms_override is not None:
        print(f"  [warn] gap_ms override ignored — gap is fixed by config in the timeline model")

    proj = config.project_dir(project)

    if out_audio is not None and Path(out_audio) != (proj / "audio.mp3"):
        measured = timeline.render(project, Path(out_audio))
        total_duration = sum(measured.values())
        n = len(measured) + (1 if (proj / "prepend_audio.mp3").exists() else 0)
        total_duration += _gap_sec() * max(0, n - 1)
        print(f"  [OK] {Path(out_audio).name} written ({total_duration:.1f}s)")
        return total_duration

    result = timeline.rebuild(project)
    total_duration = _rebuilt_duration(project)
    print(f"  [OK] audio.mp3 + script.srt + sentence_map.json rebuilt "
          f"({total_duration:.1f}s, {result.get('segments', 0)} segments)")
    return total_duration


def _gap_sec() -> float:
    return config.load()["tts"]["chunking"].get("gap_ms", 250) / 1000.0


def _rebuilt_duration(project: str) -> float:
    """Total duration of the rebuilt sentence_map (for CLI feedback)."""
    proj = config.project_dir(project)
    map_path = proj / "sentence_map.json"
    if not map_path.exists():
        return 0.0
    import json as _json
    data = _json.loads(map_path.read_text(encoding="utf-8"))
    sentences = data.get("sentences") or []
    return sentences[-1]["end_sec"] if sentences else 0.0
