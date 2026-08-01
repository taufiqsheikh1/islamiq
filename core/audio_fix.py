"""
core/audio_fix.py — surgical audio sentence replacement.

Works at the chunk level: finds sentences within chunk alignment JSONs,
cuts out a single sentence, regenerates it via ElevenLabs, stitches the
chunk back together, and updates the alignment data. Rejoin afterward.

Usage:
  python -m core.audio_fix <project> find <word> [--chunk N] [--time <s>]
  python -m core.audio_fix <project> fix <chunk> <sent> [--new-text "..."]
  python -m core.audio_fix <project> save <chunk> <sent> [--new-text "..."]
  python -m core.audio_fix <project> apply <chunk>
  python -m core.audio_fix <project> show <chunk> <sent>
"""
from __future__ import annotations
import json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

from core import config

SENTENCE_ENDERS = ("।", "?", "!", "॥")


# ── Alignment Parsing ────────────────────────────────────────────────────────

def characters_to_words(alignment: dict) -> list[dict]:
    """Reconstruct word-level timestamps from ElevenLabs character arrays."""
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]

    words = []
    buf: list[str] = []
    word_start = None
    prev_end = 0.0

    for ch, s, e in zip(chars, starts, ends):
        if ch.isspace():
            if buf:
                words.append({"text": "".join(buf), "start": word_start, "end": prev_end})
                buf = []
                word_start = None
            continue
        if word_start is None:
            word_start = s
        buf.append(ch)
        prev_end = e

    if buf:
        words.append({"text": "".join(buf), "start": word_start, "end": prev_end})

    return words


def alignment_to_sentences(alignment: dict) -> list[dict]:
    """
    Group words from a chunk alignment JSON into sentences.
    Returns [{text, start_sec, end_sec, first_char_idx, last_char_idx}, ...].
    """
    words = characters_to_words(alignment)
    if not words:
        return []

    sentences = []
    buf: list[dict] = []

    for w in words:
        buf.append(w)
        if w["text"].endswith(SENTENCE_ENDERS):
            sentences.append({
                "text": " ".join(w2["text"] for w2 in buf),
                "start_sec": buf[0]["start"],
                "end_sec": buf[-1]["end"],
            })
            buf = []

    if buf:
        sentences.append({
            "text": " ".join(w2["text"] for w2 in buf),
            "start_sec": buf[0]["start"],
            "end_sec": buf[-1]["end"],
        })

    # Compute character indices for each sentence
    chars = alignment["characters"]
    starts_arr = alignment["character_start_times_seconds"]
    ends_arr = alignment["character_end_times_seconds"]

    eps = 1e-4
    for sent in sentences:
        first_idx = None
        last_idx = None
        for i, (s, e) in enumerate(zip(starts_arr, ends_arr)):
            if s >= sent["start_sec"] - eps and first_idx is None:
                first_idx = i
            if e <= sent["end_sec"] + eps:
                last_idx = i
        sent["first_char_idx"] = first_idx or 0
        sent["last_char_idx"] = last_idx or 0

    return sentences


def _word_char_ranges(alignment: dict) -> list[dict]:
    """Return [{start_char, end_char, start_sec, end_sec}, ...] for each word."""
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]

    words = []
    buf = []
    for i, (ch, s, e) in enumerate(zip(chars, starts, ends)):
        if ch.isspace():
            if buf:
                words.append({
                    "start_char": buf[0],
                    "end_char": buf[-1],
                    "start_sec": starts[buf[0]],
                    "end_sec": ends[buf[-1]],
                })
                buf = []
            continue
        buf.append(i)

    if buf:
        words.append({
            "start_char": buf[0],
            "end_char": buf[-1],
            "start_sec": starts[buf[0]],
            "end_sec": ends[buf[-1]],
        })

    return words


def _word_indices_in_sentence(alignment: dict, sentence_idx: int) -> list[dict]:
    """Return word char ranges that fall within a given sentence."""
    sent_first, sent_last = 0, len(alignment["characters"]) - 1
    sentences = alignment_to_sentences(alignment)
    if sentence_idx < len(sentences):
        sent_first = sentences[sentence_idx]["first_char_idx"]
        sent_last = sentences[sentence_idx]["last_char_idx"]
    all_words = _word_char_ranges(alignment)
    return [w for w in all_words if w["start_char"] >= sent_first and w["end_char"] <= sent_last]


# ── Backup ────────────────────────────────────────────────────────────────────

def _backup_chunk(project: str, chunk_idx: int):
    """Backup chunk files before modification (first backup only)."""
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    backup_dir = chunk_dir / "_backups"
    backup_dir.mkdir(exist_ok=True)

    for ext in [".mp3", ".json"]:
        src = chunk_dir / f"chunk_{chunk_idx:03d}{ext}"
        dst = backup_dir / f"chunk_{chunk_idx:03d}{ext}"
        if src.exists() and not dst.exists():
            shutil.copy2(str(src), str(dst))


def _restore_chunk(project: str, chunk_idx: int):
    """Restore chunk files from backup."""
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    backup_dir = chunk_dir / "_backups"

    for ext in [".mp3", ".json"]:
        backup = backup_dir / f"chunk_{chunk_idx:03d}{ext}"
        if not backup.exists():
            raise FileNotFoundError(f"No backup for chunk {chunk_idx} ({ext})")
        shutil.copy2(str(backup), str(chunk_dir / f"chunk_{chunk_idx:03d}{ext}"))
        backup.unlink()


def _cleanup_backups(project: str):
    """Remove all backup directories for a project."""
    proj = config.project_dir(project)
    backup_dir = proj / "_tts_chunks" / "_backups"
    if backup_dir.exists():
        shutil.rmtree(str(backup_dir))


# ── Version Storage ─────────────────────────────────────────

_VERSION_DIR = "_tts_chunks/_versions"


def _version_path(project: str, chunk_idx: int, sent_idx: int) -> Path:
    proj = config.project_dir(project)
    return proj / _VERSION_DIR / f"chunk_{chunk_idx:03d}" / f"sent_{sent_idx:03d}"


def _get_or_create_manifest(project: str, chunk_idx: int, sent_idx: int) -> dict:
    vdir = _version_path(project, chunk_idx, sent_idx)
    vdir.mkdir(parents=True, exist_ok=True)
    manifest_path = vdir / "manifest.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = {"versions": [], "active": None, "applied": None}
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def _save_manifest(project: str, chunk_idx: int, sent_idx: int, manifest: dict):
    vdir = _version_path(project, chunk_idx, sent_idx)
    (vdir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _next_version_name(manifest: dict) -> str:
    existing = manifest.get("versions", [])
    if not existing:
        return "v0"
    max_num = max(int(v[1:]) for v in existing)
    return f"v{max_num + 1}"


def _extract_sentence_audio(project: str, chunk_idx: int, sent_idx: int, output_path: Path):
    """Extract a single sentence's audio from a chunk MP3."""
    proj = config.project_dir(project)
    mp3_path = proj / "_tts_chunks" / f"chunk_{chunk_idx:03d}.mp3"
    json_path = proj / "_tts_chunks" / f"chunk_{chunk_idx:03d}.json"
    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    sentences = alignment_to_sentences(alignment)
    if sent_idx >= len(sentences):
        raise IndexError(f"Sentence {sent_idx} not found (chunk has {len(sentences)})")
    target = sentences[sent_idx]
    subprocess.run([
        "ffmpeg", "-y", "-i", str(mp3_path),
        "-ss", f"{target['start_sec']:.6f}", "-to", f"{target['end_sec']:.6f}",
        "-c:a", "libmp3lame", "-q:a", "2",
        str(output_path)
    ], check=True, capture_output=True)


def _extract_sentence_alignment(alignment: dict, sent_idx: int) -> tuple[dict, dict]:
    """Extract alignment data for a single sentence, normalized timestamps to 0."""
    sentences = alignment_to_sentences(alignment)
    if sent_idx >= len(sentences):
        raise IndexError(f"Sentence {sent_idx} not found")
    target = sentences[sent_idx]
    first_idx = target["first_char_idx"]
    last_idx = target["last_char_idx"]
    cut_start = target["start_sec"]
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    return {
        "characters": list(chars[first_idx:last_idx + 1]),
        "character_start_times_seconds": [round(ts - cut_start, 6) for ts in starts[first_idx:last_idx + 1]],
        "character_end_times_seconds": [round(ts - cut_start, 6) for ts in ends[first_idx:last_idx + 1]],
    }, target


def _save_version(project: str, chunk_idx: int, sent_idx: int,
                  version_name: str, mp3_path: Path, alignment: dict):
    vdir = _version_path(project, chunk_idx, sent_idx)
    vdir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(mp3_path), str(vdir / f"{version_name}.mp3"))
    (vdir / f"{version_name}.json").write_text(
        json.dumps(alignment, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def list_versions(project: str, chunk_idx: int, sent_idx: int) -> dict:
    """Get the version manifest for a sentence (never creates dirs)."""
    vdir = _version_path(project, chunk_idx, sent_idx)
    manifest_path = vdir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if "applied" not in manifest:
            manifest["applied"] = None
        return manifest
    return {"versions": [], "active": None, "applied": None}


def version_durations(project: str, chunk_idx: int, sent_idx: int) -> dict[str, float]:
    """Duration in seconds of each saved version, from its alignment JSON."""
    vdir = _version_path(project, chunk_idx, sent_idx)
    durations = {}
    if not vdir.exists():
        return durations
    for vj in sorted(vdir.glob("v*.json")):
        try:
            data = json.loads(vj.read_text(encoding="utf-8"))
            ends = data.get("character_end_times_seconds") or []
            starts = data.get("character_start_times_seconds") or []
            if ends:
                durations[vj.stem] = round(float(ends[-1]) - float(starts[0]), 3)
        except Exception:
            continue
    return durations


def version_words(project: str, chunk_idx: int, sent_idx: int) -> dict[str, list[dict]]:
    """Word-level timings for each saved version, in the version clip's own timebase."""
    vdir = _version_path(project, chunk_idx, sent_idx)
    if not vdir.exists():
        return {}
    result = {}
    for vj in sorted(vdir.glob("v*.json")):
        try:
            data = json.loads(vj.read_text(encoding="utf-8"))
            result[vj.stem] = [
                {"text": w["text"], "start_sec": round(w["start"], 3), "end_sec": round(w["end"], 3)}
                for w in characters_to_words(data)
            ]
        except Exception:
            continue
    return result


def select_version(project: str, chunk_idx: int, sent_idx: int, version_name: str) -> dict:
    """Select (make active) a version for a sentence WITHOUT patching the chunk.

    Unlike apply_version(), this only updates the manifest's `active` field so the
    GUI can preview/swap versions during playback. The chunk and audio.mp3 are left
    untouched until apply_all_pending() is run.
    """
    vdir = _version_path(project, chunk_idx, sent_idx)
    if not (vdir / f"{version_name}.mp3").exists():
        raise FileNotFoundError(f"Version {version_name} MP3 not found")
    manifest = _get_or_create_manifest(project, chunk_idx, sent_idx)
    if version_name not in manifest["versions"]:
        raise ValueError(f"Version {version_name} is not saved for sent {sent_idx}")
    manifest["active"] = version_name
    _save_manifest(project, chunk_idx, sent_idx, manifest)
    return {"status": "ok", "chunk": chunk_idx, "sentence": sent_idx, "version": version_name}


def apply_version(project: str, chunk_idx: int, sent_idx: int, version_name: str) -> dict:
    """Replace the current sentence in the chunk with a stored version."""
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    mp3_path = chunk_dir / f"chunk_{chunk_idx:03d}.mp3"
    json_path = chunk_dir / f"chunk_{chunk_idx:03d}.json"

    vdir = _version_path(project, chunk_idx, sent_idx)
    version_mp3 = vdir / f"{version_name}.mp3"
    version_json = vdir / f"{version_name}.json"
    if not version_mp3.exists():
        raise FileNotFoundError(f"Version {version_name} MP3 not found")
    if not version_json.exists():
        raise FileNotFoundError(f"Version {version_name} alignment not found")

    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    sentences = alignment_to_sentences(alignment)
    if sent_idx >= len(sentences):
        raise IndexError(f"Sentence {sent_idx} not found")
    target = sentences[sent_idx]

    # Use character-level timestamps for audio cutting
    starts_arr = alignment["character_start_times_seconds"]
    ends_arr   = alignment["character_end_times_seconds"]
    first_idx, last_idx = _find_sentence_char_range(
        starts_arr, ends_arr, target["start_sec"], target["end_sec"]
    )
    cut_start = starts_arr[first_idx]
    cut_end   = ends_arr[last_idx]

    new_alignment = json.loads(version_json.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as tmp:
        part_a = Path(tmp) / "part_a.mp3"
        part_c = Path(tmp) / "part_c.mp3"
        has_a = cut_start > 0.05
        if has_a:
            subprocess.run([
                "ffmpeg", "-y", "-i", str(mp3_path),
                "-ss", "0", "-to", f"{cut_start:.6f}",
                "-c:a", "libmp3lame", "-q:a", "2", str(part_a)
            ], check=True, capture_output=True)

        chunk_dur = float(subprocess.run([
            "ffprobe", "-v", "quiet", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(mp3_path)
        ], capture_output=True, text=True).stdout.strip() or "0")
        has_c = chunk_dur - cut_end > 0.05
        if has_c:
            subprocess.run([
                "ffmpeg", "-y", "-i", str(mp3_path),
                "-ss", f"{cut_end:.6f}",
                "-c:a", "libmp3lame", "-q:a", "2", str(part_c)
            ], check=True, capture_output=True)

        _splice_alignment(alignment, new_alignment, target, cut_start)
        json_path.write_text(json.dumps(alignment, ensure_ascii=False), encoding="utf-8")

        concat_list = Path(tmp) / "concat.txt"
        lines = []
        if has_a:
            lines.append(f"file '{part_a}'")
        lines.append(f"file '{str(version_mp3)}'")
        if has_c:
            lines.append(f"file '{part_c}'")
        concat_list.write_text("\n".join(lines))
        output_mp3 = Path(tmp) / "output.mp3"
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list), "-c:a", "libmp3lame", "-q:a", "2", str(output_mp3)
        ], check=True, capture_output=True)
        shutil.move(str(output_mp3), str(mp3_path))

    manifest = _get_or_create_manifest(project, chunk_idx, sent_idx)
    manifest["active"] = version_name
    manifest["applied"] = version_name
    _save_manifest(project, chunk_idx, sent_idx, manifest)

    return {"status": "ok", "chunk": chunk_idx, "sentence": sent_idx, "version": version_name}


# ── Find ─────────────────────────────────────────────────────────────────────

def find(project: str, word: str, chunk_idx: int | None = None,
         time_sec: float | None = None) -> list[dict]:
    """
    Search chunk alignment JSONs for sentences containing `word`.
    Returns [{chunk, sent, text, start_sec, end_sec, prev_text, next_text}, ...].
    """
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    if not chunk_dir.exists():
        raise FileNotFoundError(f"_tts_chunks/ not found in {proj}. Run TTS first.")

    chunk_files = sorted(chunk_dir.glob("chunk_*.json"))
    if not chunk_files:
        raise FileNotFoundError(f"No chunk alignment files in {chunk_dir}.")

    results = []
    for cf in chunk_files:
        c_idx = int(cf.stem.split("_")[1])  # chunk_001 -> 1
        if chunk_idx is not None and c_idx != chunk_idx:
            continue

        alignment = json.loads(cf.read_text(encoding="utf-8"))
        sentences = alignment_to_sentences(alignment)

        for s_idx, sent in enumerate(sentences):
            if word not in sent["text"]:
                continue

            if time_sec is not None:
                # Map this chunk's sentence to global time
                # We need to know this chunk's start offset in the full audio
                # For simplicity, if --time is given, check against sentence's
                # approximate global time (computed from chunk order)
                pass  # handled below

            prev_text = sentences[s_idx - 1]["text"] if s_idx > 0 else ""
            next_text = sentences[s_idx + 1]["text"] if s_idx + 1 < len(sentences) else ""

            results.append({
                "chunk": c_idx,
                "sentence": s_idx,
                "sentences_in_chunk": len(sentences),
                "text": sent["text"],
                "start_sec": sent["start_sec"],
                "end_sec": sent["end_sec"],
                "prev_text": prev_text,
                "next_text": next_text,
            })

    # If time_sec provided, filter to closest match
    if time_sec is not None and results:
        # Compute approximate global time for each result
        global_offsets = _chunk_global_offsets(project)
        for r in results:
            offset = global_offsets.get(r["chunk"], 0)
            r["global_start"] = offset + r["start_sec"]
            r["global_end"] = offset + r["end_sec"]

        results.sort(key=lambda r: abs(r["global_start"] - time_sec))

    return results


def _chunk_global_offsets(project: str) -> dict[int, float]:
    """Compute the global start offset of each chunk in seconds."""
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    chunk_mp3s = sorted(chunk_dir.glob("chunk_*.mp3"))
    offsets = {}
    cumulative = 0.0
    gap_sec = config.load()["tts"]["chunking"].get("gap_ms", 250) / 1000.0

    for mp3 in chunk_mp3s:
        c_idx = int(mp3.stem.split("_")[1])
        offsets[c_idx] = cumulative

        # Probe duration via ffprobe
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(mp3)],
            capture_output=True, text=True
        )
        dur = float(result.stdout.strip()) if result.stdout.strip() else 0.0
        cumulative += dur + gap_sec

    return offsets


# ── Show ─────────────────────────────────────────────────────────────────────

def show(project: str, chunk_idx: int, sent_idx: int) -> dict:
    """Return details for a specific sentence in a chunk."""
    proj = config.project_dir(project)
    align_path = proj / "_tts_chunks" / f"chunk_{chunk_idx:03d}.json"
    if not align_path.exists():
        raise FileNotFoundError(f"{align_path} not found.")

    alignment = json.loads(align_path.read_text(encoding="utf-8"))
    sentences = alignment_to_sentences(alignment)
    if sent_idx >= len(sentences):
        raise IndexError(f"Sentence {sent_idx} not found (chunk has {len(sentences)} sentences).")

    sent = sentences[sent_idx]
    offsets = _chunk_global_offsets(project)
    global_offset = offsets.get(chunk_idx, 0)

    return {
        "chunk": chunk_idx,
        "sentence": sent_idx,
        "total_sentences": len(sentences),
        "text": sent["text"],
        "start_sec": sent["start_sec"],
        "end_sec": sent["end_sec"],
        "duration_sec": round(sent["end_sec"] - sent["start_sec"], 3),
        "global_start": round(global_offset + sent["start_sec"], 3),
        "global_end": round(global_offset + sent["end_sec"], 3),
        "chunk_global_offset": round(global_offset, 3),
        "prev_text": sentences[sent_idx - 1]["text"] if sent_idx > 0 else "",
        "next_text": sentences[sent_idx + 1]["text"] if sent_idx + 1 < len(sentences) else "",
    }


# ── Fix ──────────────────────────────────────────────────────────────────────

def fix(project: str, chunk_idx: int, sent_idx: int,
        new_text: str | None = None,
        save_only: bool = False) -> dict:
    """
    Surgically replace one sentence in a chunk with version tracking.

    1. Check for existing versions; if first fix, extract original as v0
    2. Cut chunk into 3 parts at sentence boundaries
    3. Regenerate the middle sentence via ElevenLabs
    4. Save regenerated audio as new version
    5. If save_only=False: stitch back together and update alignment JSON
    6. Return duration delta + version info

    When save_only=True, only the version files are saved — the chunk is
    left unchanged. Call apply_versions_bulk() later to apply all saved
    versions simultaneously (no cascade drift).
    """
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    mp3_path = chunk_dir / f"chunk_{chunk_idx:03d}.mp3"
    json_path = chunk_dir / f"chunk_{chunk_idx:03d}.json"

    if not mp3_path.exists():
        raise FileNotFoundError(f"{mp3_path} not found.")
    if not json_path.exists():
        raise FileNotFoundError(f"{json_path} not found.")

    _backup_chunk(project, chunk_idx)

    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    sentences = alignment_to_sentences(alignment)

    if sent_idx >= len(sentences):
        raise IndexError(
            f"Sentence {sent_idx} not found. Chunk {chunk_idx} has "
            f"{len(sentences)} sentences (0-{len(sentences)-1})."
        )

    target = sentences[sent_idx]
    text_to_generate = new_text if new_text else target["text"]

    # Use character-level timestamps for audio cutting (more precise than
    # word-level sentence timing, which can drift after previous splices).
    starts_arr = alignment["character_start_times_seconds"]
    ends_arr   = alignment["character_end_times_seconds"]
    first_idx, last_idx = _find_sentence_char_range(
        starts_arr, ends_arr, target["start_sec"], target["end_sec"]
    )
    cut_start = starts_arr[first_idx]
    cut_end   = ends_arr[last_idx]
    old_duration = cut_end - cut_start

    # ── Save original as v0 if this is the first fix ──
    manifest = _get_or_create_manifest(project, chunk_idx, sent_idx)
    if not manifest["versions"]:
        with tempfile.TemporaryDirectory() as _tmp:
            orig_mp3 = Path(_tmp) / "orig.mp3"
            _extract_sentence_audio(project, chunk_idx, sent_idx, orig_mp3)
            orig_align, _ = _extract_sentence_alignment(alignment, sent_idx)
            _save_version(project, chunk_idx, sent_idx, "v0", orig_mp3, orig_align)
        manifest["versions"].append("v0")
        _save_manifest(project, chunk_idx, sent_idx, manifest)

    print(f"  [cut] chunk {chunk_idx}, sentence {sent_idx}")
    try:
        print(f"     Text: {text_to_generate[:60]}...")
    except UnicodeEncodeError:
        print(f"     Text: ({len(text_to_generate)} chars, non-ASCII)")
    print(f"     Cut: {cut_start:.3f}s -> {cut_end:.3f}s ({(old_duration):.3f}s)")

    # ── 1. Extract parts A and C ──
    with tempfile.TemporaryDirectory() as tmp:
        part_a = Path(tmp) / "part_a.mp3"
        part_c = Path(tmp) / "part_c.mp3"

        if cut_start > 0.05:
            subprocess.run([
                "ffmpeg", "-y", "-i", str(mp3_path),
                "-ss", "0", "-to", f"{cut_start:.6f}",
                "-c:a", "libmp3lame", "-q:a", "2",
                str(part_a)
            ], check=True, capture_output=True)
            has_a = True
        else:
            has_a = False

        chunk_dur = float(subprocess.run([
            "ffprobe", "-v", "quiet", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(mp3_path)
        ], capture_output=True, text=True).stdout.strip() or "0")

        if chunk_dur - cut_end > 0.05:
            subprocess.run([
                "ffmpeg", "-y", "-i", str(mp3_path),
                "-ss", f"{cut_end:.6f}",
                "-c:a", "libmp3lame", "-q:a", "2",
                str(part_c)
            ], check=True, capture_output=True)
            has_c = True
        else:
            has_c = False

        # ── 2. Regenerate the sentence ──
        from core import elevenlabs
        print(f"  [tts] regenerating ({len(text_to_generate)} chars)...")
        response = elevenlabs.synthesize_with_timestamps(text_to_generate)
        if response is None:
            raise RuntimeError("ElevenLabs TTS call failed.")

        audio_b64 = response.get("audio_base64")
        new_alignment = response.get("alignment")
        if not audio_b64 or not new_alignment:
            raise RuntimeError("ElevenLabs response missing audio or alignment.")

        new_b_path = Path(tmp) / "new_b.mp3"
        elevenlabs.save_audio(audio_b64, new_b_path)
        new_b_dur = float(subprocess.run([
            "ffprobe", "-v", "quiet", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(new_b_path)
        ], capture_output=True, text=True).stdout.strip() or "0")

        # ── 3. Save as new version ──
        new_version = _next_version_name(manifest)
        _save_version(project, chunk_idx, sent_idx, new_version, new_b_path, new_alignment)
        manifest["versions"].append(new_version)
        manifest["active"] = new_version
        _save_manifest(project, chunk_idx, sent_idx, manifest)

        if save_only:
            print(f"  [saved-only] sent[{sent_idx}] → {new_version} saved without patching")
            delta = new_b_dur - old_duration
            return {
                "chunk": chunk_idx,
                "sentence": sent_idx,
                "old_duration": round(old_duration, 3),
                "new_duration": round(new_b_dur, 3),
                "delta": round(delta, 3),
                "versions": manifest["versions"],
                "active_version": manifest["active"],
                "save_only": True,
            }

        # ── 4. Stitch ──
        concat_list = Path(tmp) / "concat.txt"
        lines = []
        if has_a:
            lines.append(f"file '{part_a}'")
        lines.append(f"file '{new_b_path}'")
        if has_c:
            lines.append(f"file '{part_c}'")
        concat_list.write_text("\n".join(lines))

        output_mp3 = Path(tmp) / "output.mp3"
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-c:a", "libmp3lame", "-q:a", "2",
            str(output_mp3)
        ], check=True, capture_output=True)

        shutil.move(str(output_mp3), str(mp3_path))

        # ── 5. Splice alignment JSON ──
        _splice_alignment(alignment, new_alignment, target, cut_start)
        json_path.write_text(json.dumps(alignment, ensure_ascii=False), encoding="utf-8")

    delta = new_b_dur - old_duration
    print(f"  [ok] Chunk {chunk_idx} updated (delta: {delta:+.3f}s)")

    return {
        "chunk": chunk_idx,
        "sentence": sent_idx,
        "old_duration": round(old_duration, 3),
        "new_duration": round(new_b_dur, 3),
        "delta": round(delta, 3),
        "versions": manifest["versions"],
        "active_version": manifest["active"],
    }


# ── Fix Words ────────────────────────────────────────────────────────────────

def _extract_words_text(alignment: dict, sentence_idx: int,
                        first_word_idx: int, last_word_idx: int) -> str:
    """Extract the raw text of a word range from the alignment characters."""
    words_in_sent = _word_indices_in_sentence(alignment, sentence_idx)
    target_words = words_in_sent[first_word_idx:last_word_idx + 1]
    if not target_words:
        raise IndexError(f"Word range [{first_word_idx}, {last_word_idx}] empty.")

    chars = alignment["characters"]
    first_c = target_words[0]["start_char"]
    last_c = target_words[-1]["end_char"]
    text = "".join(chars[first_c:last_c + 1]).strip()
    return text


def fix_words(project: str, chunk_idx: int, sent_idx: int,
              first_word_idx: int, last_word_idx: int,
              new_text: str | None = None) -> dict:
    """
    Surgically replace a word range within a sentence in a chunk.

    Cuts at word-level character boundaries, regenerates just the selected
    words via ElevenLabs, stitches back, and updates alignment JSON.
    """
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    mp3_path = chunk_dir / f"chunk_{chunk_idx:03d}.mp3"
    json_path = chunk_dir / f"chunk_{chunk_idx:03d}.json"

    if not mp3_path.exists():
        raise FileNotFoundError(f"{mp3_path} not found.")
    if not json_path.exists():
        raise FileNotFoundError(f"{json_path} not found.")

    _backup_chunk(project, chunk_idx)

    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    words_in_sent = _word_indices_in_sentence(alignment, sent_idx)
    if last_word_idx >= len(words_in_sent):
        raise IndexError(
            f"Word index {last_word_idx} out of range (sentence has {len(words_in_sent)} words)."
        )

    target_words = words_in_sent[first_word_idx:last_word_idx + 1]
    first_c = target_words[0]["start_char"]
    last_c = target_words[-1]["end_char"]

    cut_start = alignment["character_start_times_seconds"][first_c]
    cut_end = alignment["character_end_times_seconds"][last_c]
    old_duration = cut_end - cut_start
    text_to_generate = new_text if new_text else _extract_words_text(
        alignment, sent_idx, first_word_idx, last_word_idx
    )

    print(f"  [cut] chunk {chunk_idx}, sentence {sent_idx}, words {first_word_idx}-{last_word_idx}")
    print(f"     Text: {text_to_generate[:80]}...")
    print(f"     Cut: {cut_start:.3f}s -> {cut_end:.3f}s ({(old_duration):.3f}s)")

    with tempfile.TemporaryDirectory() as tmp:
        part_a = Path(tmp) / "part_a.mp3"
        part_c = Path(tmp) / "part_c.mp3"

        if cut_start > 0.05:
            subprocess.run([
                "ffmpeg", "-y", "-i", str(mp3_path),
                "-ss", "0", "-to", f"{cut_start:.6f}",
                "-c:a", "libmp3lame", "-q:a", "2",
                str(part_a)
            ], check=True, capture_output=True)
            has_a = True
        else:
            has_a = False

        chunk_dur = float(subprocess.run([
            "ffprobe", "-v", "quiet", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(mp3_path)
        ], capture_output=True, text=True).stdout.strip() or "0")

        if chunk_dur - cut_end > 0.05:
            subprocess.run([
                "ffmpeg", "-y", "-i", str(mp3_path),
                "-ss", f"{cut_end:.6f}",
                "-c:a", "libmp3lame", "-q:a", "2",
                str(part_c)
            ], check=True, capture_output=True)
            has_c = True
        else:
            has_c = False

        from core import elevenlabs
        print(f"  Generating ({len(text_to_generate)} chars)...")
        response = elevenlabs.synthesize_with_timestamps(text_to_generate)
        if response is None:
            raise RuntimeError("ElevenLabs TTS call failed.")

        audio_b64 = response.get("audio_base64")
        new_alignment = response.get("alignment")
        if not audio_b64 or not new_alignment:
            raise RuntimeError("ElevenLabs response missing audio or alignment.")

        new_b_path = Path(tmp) / "new_b.mp3"
        elevenlabs.save_audio(audio_b64, new_b_path)
        new_b_dur = float(subprocess.run([
            "ffprobe", "-v", "quiet", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(new_b_path)
        ], capture_output=True, text=True).stdout.strip() or "0")

        concat_list = Path(tmp) / "concat.txt"
        lines = []
        if has_a:
            lines.append(f"file '{part_a}'")
        lines.append(f"file '{new_b_path}'")
        if has_c:
            lines.append(f"file '{part_c}'")
        concat_list.write_text("\n".join(lines))

        output_mp3 = Path(tmp) / "output.mp3"
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-c:a", "libmp3lame", "-q:a", "2",
            str(output_mp3)
        ], check=True, capture_output=True)

        shutil.move(str(output_mp3), str(mp3_path))

        _splice_word_alignment(
            alignment, new_alignment, first_c, last_c, cut_start
        )
        json_path.write_text(json.dumps(alignment, ensure_ascii=False), encoding="utf-8")

    delta = new_b_dur - old_duration
    print(f"  [ok] Chunk {chunk_idx} word fix applied (delta: {delta:+.3f}s)")

    return {
        "chunk": chunk_idx,
        "sentence": sent_idx,
        "first_word": first_word_idx,
        "last_word": last_word_idx,
        "old_duration": round(old_duration, 3),
        "new_duration": round(new_b_dur, 3),
        "delta": round(delta, 3),
    }


def _splice_word_alignment(alignment: dict, new_alignment: dict,
                           first_char: int, last_char: int, cut_start: float):
    """Splice new_alignment at character-level word boundaries."""
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]

    pre_chars = chars[:first_char]
    pre_starts = starts[:first_char]
    pre_ends = ends[:first_char]

    new_chars = list(new_alignment["characters"])
    new_starts = [ts + cut_start for ts in new_alignment["character_start_times_seconds"]]
    new_ends = [ts + cut_start for ts in new_alignment["character_end_times_seconds"]]

    if pre_chars and new_chars and not pre_chars[-1].isspace() and not new_chars[0].isspace():
        t = pre_ends[-1]
        new_chars.insert(0, " ")
        new_starts.insert(0, t)
        new_ends.insert(0, t)

    new_dur = new_ends[-1] - new_starts[0] if new_ends else 0.0

    old_dur = ends[last_char] - starts[first_char]
    delta = new_dur - old_dur if new_ends else 0.0

    post_chars = chars[last_char + 1:]
    post_starts = [ts + delta for ts in starts[last_char + 1:]]
    post_ends = [ts + delta for ts in ends[last_char + 1:]]

    if new_chars and post_chars and not new_chars[-1].isspace() and not post_chars[0].isspace():
        t = new_ends[-1]
        new_chars.append(" ")
        new_starts.append(t)
        new_ends.append(t)

    alignment["characters"] = pre_chars + new_chars + post_chars
    alignment["character_start_times_seconds"] = pre_starts + new_starts + post_starts
    alignment["character_end_times_seconds"] = pre_ends + new_ends + post_ends


def _find_sentence_char_range(starts: list[float], ends: list[float],
                              start_sec: float, end_sec: float,
                              eps: float = 1e-4) -> tuple[int, int]:
    """Find first/last character index within a sentence's time range.

    Uses epsilon tolerance to avoid floating-point boundary misses where
    a character's end_time is infinitesimally below start_sec.

    For the END boundary, uses `end <= end_sec + eps` rather than
    `start <= end_sec + eps` — this prevents including pause/breath
    characters that the TTS inserts after the last word's character
    ends. Such pauses have `start == end_sec` but `end >> end_sec`,
    and including them inflates the splice delta, causing downstream
    drift on every fix.
    """
    first_idx = None
    last_idx = None
    for i, (s, e) in enumerate(zip(starts, ends)):
        if s >= start_sec - eps and first_idx is None:
            first_idx = i
        if e <= end_sec + eps:
            last_idx = i
    return first_idx or 0, last_idx or 0


def _splice_alignment(alignment: dict, new_alignment: dict,
                      target_sentence: dict, cut_start: float):
    """Splice new_alignment into alignment at target_sentence position."""
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]

    # Recompute character indices from time boundaries (not from stored
    # first/last_char_idx which can drift after previous splices modify the
    # character array size / spacing).
    first_idx, last_idx = _find_sentence_char_range(
        starts, ends, target_sentence["start_sec"], target_sentence["end_sec"]
    )
    pre_end_idx = first_idx
    post_start_idx = last_idx + 1
    pre_duration = cut_start

    # Part A: unchanged (up to first_char_idx)
    pre_chars = chars[:pre_end_idx]
    pre_starts = starts[:pre_end_idx]
    pre_ends = ends[:pre_end_idx]

    # The new sentence's alignment, offset by pre_duration
    new_chars = list(new_alignment["characters"])
    new_starts = [ts + pre_duration for ts in new_alignment["character_start_times_seconds"]]
    new_ends = [ts + pre_duration for ts in new_alignment["character_end_times_seconds"]]

    # Preserve word boundaries: insert space at left splice if both adjacent
    # chars are non-space (preventing cascading sentence merges when
    # regenerated text lacks whitespace the original had).
    if pre_chars and new_chars and not pre_chars[-1].isspace() and not new_chars[0].isspace():
        t = pre_ends[-1]
        new_chars.insert(0, " ")
        new_starts.insert(0, t)
        new_ends.insert(0, t)

    new_dur = new_ends[-1] - new_starts[0] if new_ends else 0.0

    # Part C: after last_char_idx, shifted by delta
    old_sent_dur = target_sentence["end_sec"] - target_sentence["start_sec"]
    delta = new_dur - old_sent_dur if new_ends else 0.0
    post_chars = chars[post_start_idx:]
    post_starts = [ts + delta for ts in starts[post_start_idx:]]
    post_ends = [ts + delta for ts in ends[post_start_idx:]]

    # Right splice boundary: insert space if both adjacent chars are non-space
    if new_chars and post_chars and not new_chars[-1].isspace() and not post_chars[0].isspace():
        t = new_ends[-1]
        new_chars.append(" ")
        new_starts.append(t)
        new_ends.append(t)

    alignment["characters"] = pre_chars + new_chars + post_chars
    alignment["character_start_times_seconds"] = pre_starts + new_starts + post_starts
    alignment["character_end_times_seconds"] = pre_ends + new_ends + post_ends


def apply_versions_bulk(project: str, chunk_idx: int,
                        version_map: dict[int, str],
                        commit_manifest: bool = True) -> dict:
    """
    Apply multiple version replacements to a chunk simultaneously.

    version_map = {sent_idx: version_name, ...}
    e.g. {0: "v1", 1: "v1", 8: "v1"}

    Cuts the ORIGINAL chunk audio at ALL sentence boundaries first,
    places ALL version MP3s, then stitches once — no cascade drift.

    commit_manifest=False performs the same audio/alignment splice but
    leaves the manifests untouched (used for non-destructive previews).
    """
    _backup_chunk(project, chunk_idx)
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    mp3_path = chunk_dir / f"chunk_{chunk_idx:03d}.mp3"
    json_path = chunk_dir / f"chunk_{chunk_idx:03d}.json"

    if not mp3_path.exists() or not json_path.exists():
        raise FileNotFoundError(f"chunk_{chunk_idx:03d} files not found.")

    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    sentences = alignment_to_sentences(alignment)

    sorted_idx = sorted(version_map.keys())

    # Load all version alignment data upfront
    v_data = []
    for sent_idx in sorted_idx:
        ver_name = version_map[sent_idx]
        if sent_idx >= len(sentences):
            raise IndexError(
                f"Sentence {sent_idx} not found (chunk has {len(sentences)})"
            )
        target = sentences[sent_idx]
        first_idx, last_idx = _find_sentence_char_range(
            starts, ends, target["start_sec"], target["end_sec"]
        )
        vdir = _version_path(project, chunk_idx, sent_idx)
        ver_json = vdir / f"{ver_name}.json"
        if not ver_json.exists():
            raise FileNotFoundError(
                f"Version {ver_name} for sent {sent_idx} not found"
            )
        v1a = json.loads(ver_json.read_text(encoding="utf-8"))
        v_data.append({
            "sent_idx": sent_idx, "ver_name": ver_name,
            "first_idx": first_idx, "last_idx": last_idx,
            "start_sec": target["start_sec"], "end_sec": target["end_sec"],
            "v1_alignment": v1a,
        })

    print(f"  [bulk] {len(v_data)} replacement(s) on chunk {chunk_idx}")
    for v in v_data:
        print(f"    sent[{v['sent_idx']}] {v['ver_name']}: chars {v['first_idx']}-{v['last_idx']}, "
              f"time {v['start_sec']:.3f}-{v['end_sec']:.3f}, "
              f"({len(v['v1_alignment']['characters'])} chars)")

    # ── 1. Direct-construct the alignment ──
    final_chars: list[str] = []
    final_starts: list[float] = []
    final_ends: list[float] = []
    offset = 0.0
    prev_last_idx = -1

    for v in v_data:
        first_idx = v["first_idx"]
        last_idx = v["last_idx"]
        v1a = v["v1_alignment"]

        # Inter-sentence gap between previous fix and this fix
        gap_start = prev_last_idx + 1
        gap_end = first_idx - 1
        if gap_start <= gap_end:
            gap_orig_start = starts[gap_start]
            for i in range(gap_start, gap_end + 1):
                shift = offset - gap_orig_start
                final_chars.append(chars[i])
                final_starts.append(starts[i] + shift)
                final_ends.append(ends[i] + shift)
            offset = final_ends[-1] if final_ends else offset

        # Left boundary space (prevent word merging)
        v1_chars = list(v1a["characters"])
        v1_starts = list(v1a["character_start_times_seconds"])
        v1_ends = list(v1a["character_end_times_seconds"])
        if (final_chars and v1_chars
                and not final_chars[-1].isspace()
                and not v1_chars[0].isspace()):
            t = final_ends[-1]
            final_chars.append(" ")
            final_starts.append(t)
            final_ends.append(t)

        # Version chars (offset by current time)
        for ch, s, e in zip(v1_chars, v1_starts, v1_ends):
            final_chars.append(ch)
            final_starts.append(s + offset)
            final_ends.append(e + offset)
        offset = final_ends[-1] if final_ends else offset
        prev_last_idx = last_idx

    # Final gap after last fix
    gap_start = prev_last_idx + 1
    if gap_start < len(chars):
        gap_orig_start = starts[gap_start]
        for i in range(gap_start, len(chars)):
            shift = offset - gap_orig_start
            final_chars.append(chars[i])
            final_starts.append(starts[i] + shift)
            final_ends.append(ends[i] + shift)

    # ── 2. Construct the audio ──
    import subprocess, tempfile

    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        concat_lines = []
        prev_end = 0.0

        for v in v_data:
            start_sec = v["start_sec"]
            end_sec = v["end_sec"]

            # Gap segment before this fix (from prev_end to start_sec)
            if prev_end < start_sec - 0.001:
                gp = tmpdir / f"gap_{v['sent_idx']}.mp3"
                subprocess.run([
                    "ffmpeg", "-y", "-i", str(mp3_path),
                    "-ss", f"{prev_end:.6f}", "-to", f"{start_sec:.6f}",
                    "-c:a", "libmp3lame", "-q:a", "2", str(gp)
                ], check=True, capture_output=True)
                concat_lines.append(f"file '{gp}'")

            # Version MP3
            ver_mp3 = (_version_path(project, chunk_idx, v["sent_idx"])
                       / f"{v['ver_name']}.mp3")
            if not ver_mp3.exists():
                raise FileNotFoundError(f"Version MP3 not found: {ver_mp3}")
            concat_lines.append(f"file '{ver_mp3}'")
            prev_end = end_sec

        # Final gap after last fix
        if prev_end < float(subprocess.run([
            "ffprobe", "-v", "quiet", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(mp3_path)
        ], capture_output=True, text=True).stdout.strip() or "0") - 0.001:
            gp = tmpdir / "gap_final.mp3"
            subprocess.run([
                "ffmpeg", "-y", "-i", str(mp3_path),
                "-ss", f"{prev_end:.6f}",
                "-c:a", "libmp3lame", "-q:a", "2", str(gp)
            ], check=True, capture_output=True)
            concat_lines.append(f"file '{gp}'")

        # Concatenate all parts
        concat_file = tmpdir / "concat.txt"
        concat_file.write_text("\n".join(concat_lines))
        output_mp3 = tmpdir / "output.mp3"
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_file),
            "-c:a", "libmp3lame", "-q:a", "2", str(output_mp3)
        ], check=True, capture_output=True)
        shutil.move(str(output_mp3), str(mp3_path))

    # ── 3. Write alignment ──
    alignment["characters"] = final_chars
    alignment["character_start_times_seconds"] = final_starts
    alignment["character_end_times_seconds"] = final_ends
    json_path.write_text(json.dumps(alignment, ensure_ascii=False), encoding="utf-8")

    # ── 4. Update manifests (skipped for preview builds) ──
    if commit_manifest:
        for v in v_data:
            manifest = _get_or_create_manifest(project, chunk_idx, v["sent_idx"])
            manifest["active"] = v["ver_name"]
            manifest["applied"] = v["ver_name"]
            _save_manifest(project, chunk_idx, v["sent_idx"], manifest)

    print(f"  [ok] Chunk {chunk_idx} rebuilt with {len(v_data)} replacement(s)")
    return {"status": "ok", "chunk": chunk_idx, "replacements": len(v_data)}


# ── Save-only fix (GUI workflow) ────────────────────────────────────────────

def save_fix(project: str, chunk_idx: int, sent_idx: int,
             new_text: str | None = None) -> dict:
    """
    Generate a new version of one sentence and save it WITHOUT patching the chunk.

    GUI calls this for each regen. Later, apply_all_pending() bulk-applies
    all saved versions simultaneously (no cascade drift).
    """
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    json_path = chunk_dir / f"chunk_{chunk_idx:03d}.json"

    _backup_chunk(project, chunk_idx)

    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    sentences = alignment_to_sentences(alignment)

    if sent_idx >= len(sentences):
        raise IndexError(
            f"Sentence {sent_idx} not found. Chunk {chunk_idx} has "
            f"{len(sentences)} sentences (0-{len(sentences)-1})."
        )

    target = sentences[sent_idx]
    text_to_generate = new_text if new_text else target["text"]

    starts_arr = alignment["character_start_times_seconds"]
    ends_arr   = alignment["character_end_times_seconds"]
    first_idx, last_idx = _find_sentence_char_range(
        starts_arr, ends_arr, target["start_sec"], target["end_sec"]
    )
    old_duration = ends_arr[last_idx] - starts_arr[first_idx]

    manifest = _get_or_create_manifest(project, chunk_idx, sent_idx)
    if not manifest["versions"]:
        with tempfile.TemporaryDirectory() as _tmp:
            orig_mp3 = Path(_tmp) / "orig.mp3"
            _extract_sentence_audio(project, chunk_idx, sent_idx, orig_mp3)
            orig_align, _ = _extract_sentence_alignment(alignment, sent_idx)
            _save_version(project, chunk_idx, sent_idx, "v0", orig_mp3, orig_align)
        manifest["versions"].append("v0")
        _save_manifest(project, chunk_idx, sent_idx, manifest)

    print(f"  [save] chunk {chunk_idx}, sentence {sent_idx}")
    try:
        print(f"     Text: {text_to_generate[:60]}...")
    except UnicodeEncodeError:
        print(f"     Text: ({len(text_to_generate)} chars, non-ASCII)")

    from core import elevenlabs
    print(f"  [tts] regenerating ({len(text_to_generate)} chars)...")
    response = elevenlabs.synthesize_with_timestamps(text_to_generate)
    if response is None:
        raise RuntimeError("ElevenLabs TTS call failed.")

    audio_b64 = response.get("audio_base64")
    new_alignment = response.get("alignment")
    if not audio_b64 or not new_alignment:
        raise RuntimeError("ElevenLabs response missing audio or alignment.")

    with tempfile.TemporaryDirectory() as tmp:
        new_b_path = Path(tmp) / "new_b.mp3"
        elevenlabs.save_audio(audio_b64, new_b_path)
        new_b_dur = float(subprocess.run([
            "ffprobe", "-v", "quiet", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(new_b_path)
        ], capture_output=True, text=True).stdout.strip() or "0")

        new_version = _next_version_name(manifest)
        _save_version(project, chunk_idx, sent_idx, new_version, new_b_path, new_alignment)
        manifest["versions"].append(new_version)
        manifest["active"] = new_version
        _save_manifest(project, chunk_idx, sent_idx, manifest)

    delta = new_b_dur - old_duration
    print(f"  [ok] sent[{sent_idx}] -> {new_version} saved (delta: {delta:+.3f}s, not applied)")

    return {
        "chunk": chunk_idx,
        "sentence": sent_idx,
        "old_duration": round(old_duration, 3),
        "new_duration": round(new_b_dur, 3),
        "delta": round(delta, 3),
        "versions": manifest["versions"],
        "active_version": manifest["active"],
    }


def apply_all_pending(project: str, chunk_idx: int) -> dict:
    """Auto-discover all saved versions in a chunk and bulk-apply them."""
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    json_path = chunk_dir / f"chunk_{chunk_idx:03d}.json"
    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    sentences = alignment_to_sentences(alignment)

    version_map = {}
    for i in range(len(sentences)):
        info = list_versions(project, chunk_idx, i)
        active = info.get("active")
        if active and active != "v0" and active in info.get("versions", []):
            version_map[i] = active

    if not version_map:
        raise ValueError(f"No pending versions found for chunk {chunk_idx}")

    print(f"  [apply] chunk {chunk_idx}: {len(version_map)} pending version(s)")
    for si, vn in sorted(version_map.items()):
        print(f"    sent[{si}] => {vn}")

    _backup_chunk(project, chunk_idx)
    _restore_chunk(project, chunk_idx)
    return apply_versions_bulk(project, chunk_idx, version_map)


# ── Preview (non-destructive) ────────────────────────────────────────────────

def build_preview(project: str) -> dict:
    """Build a temporary preview audio with selected (non-applied) versions spliced in.

    Splices the active versions into the chunks, rejoins to preview_audio.mp3,
    then restores the chunks from backup. Manifests are untouched — nothing is
    committed. Returns {"preview": None} when there is nothing to preview.
    """
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    chunk_files = sorted(chunk_dir.glob("chunk_*.json"))

    version_map: dict[int, dict[int, str]] = {}
    for cf in chunk_files:
        chunk_idx = int(re.search(r"chunk_(\d+)", cf.stem).group(1))
        alignment = json.loads(cf.read_text(encoding="utf-8"))
        sentences = alignment_to_sentences(alignment)
        for i in range(len(sentences)):
            info = list_versions(project, chunk_idx, i)
            active = info.get("active")
            applied = info.get("applied") or "v0"
            if active and active in info.get("versions", []) and active != applied:
                version_map.setdefault(chunk_idx, {})[i] = active

    if not version_map:
        return {"preview": None}

    affected = sorted(version_map.keys())
    preview_path = proj / "preview_audio.mp3"

    try:
        for chunk_idx in affected:
            _backup_chunk(project, chunk_idx)
            _restore_chunk(project, chunk_idx)
            apply_versions_bulk(project, chunk_idx, version_map[chunk_idx], commit_manifest=False)

        from pipeline import tts
        duration = tts.rejoin(project, out_audio=preview_path, rebuild_srt=False)
        print(f"  [preview] wrote {preview_path.name} ({duration:.1f}s)")
    finally:
        for chunk_idx in affected:
            _restore_chunk(project, chunk_idx)

    return {
        "preview": preview_path.name,
        "duration": round(duration, 3),
    }


# ── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python -m core.audio_fix <project> <op> [args...]")
        print("  find       <word> [--chunk N] [--time <s>]")
        print("  fix        <chunk> <sent> [--new-text \"...\"]")
        print("  fix-words  <chunk> <sent> <first_word> <last_word> [--new-text \"...\"]")
        print("  fix-bulk   <chunk> <sent_ver_map.json>")
        print("  save       <chunk> <sent> [--new-text \"...\"]   (version only, no patch)")
        print("  apply      <chunk>                               (bulk-apply all saved)")
        print("  show       <chunk> <sent>")
        print("  backup     <chunk>")
        print("  restore    <chunk>")
        print("  cleanup")
        sys.exit(1)

    project = sys.argv[1]
    op = sys.argv[2]

    if op == "find":
        if len(sys.argv) < 4:
            print("Usage: python -m core.audio_fix <project> find <word> [...]")
            sys.exit(1)
        word = sys.argv[3]
        chunk_arg = None
        time_arg = None
        i = 4
        while i < len(sys.argv):
            if sys.argv[i] == "--chunk" and i + 1 < len(sys.argv):
                chunk_arg = int(sys.argv[i + 1]); i += 2
            elif sys.argv[i] == "--time" and i + 1 < len(sys.argv):
                time_arg = float(sys.argv[i + 1]); i += 2
            else:
                i += 1

        results = find(project, word, chunk_idx=chunk_arg, time_sec=time_arg)
        print(json.dumps(results, indent=2, ensure_ascii=False))

    elif op == "fix":
        if len(sys.argv) < 5:
            print("Usage: python -m core.audio_fix <project> fix <chunk> <sent> [...]")
            sys.exit(1)
        chunk_arg = int(sys.argv[3])
        sent_arg = int(sys.argv[4])
        new_text = None
        if "--new-text" in sys.argv:
            idx = sys.argv.index("--new-text")
            if idx + 1 < len(sys.argv):
                new_text = sys.argv[idx + 1]

        result = fix(project, chunk_arg, sent_arg, new_text=new_text)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "fix-words":
        if len(sys.argv) < 7:
            print("Usage: python -m core.audio_fix <project> fix-words <chunk> <sent> <first_word> <last_word> [--new-text \"...\"]")
            sys.exit(1)
        chunk_arg = int(sys.argv[3])
        sent_arg = int(sys.argv[4])
        first_w = int(sys.argv[5])
        last_w = int(sys.argv[6])
        new_text = None
        if "--new-text" in sys.argv:
            idx = sys.argv.index("--new-text")
            if idx + 1 < len(sys.argv):
                new_text = sys.argv[idx + 1]

        result = fix_words(project, chunk_arg, sent_arg, first_w, last_w, new_text=new_text)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "fix-bulk":
        if len(sys.argv) < 5:
            print("Usage: python -m core.audio_fix <project> fix-bulk <chunk> <sent_ver_map.json>")
            sys.exit(1)
        chunk_arg = int(sys.argv[3])
        version_map = json.loads(sys.argv[4])
        version_map = {int(k): v for k, v in version_map.items()}
        result = apply_versions_bulk(project, chunk_arg, version_map)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "show":
        if len(sys.argv) < 5:
            print("Usage: python -m core.audio_fix <project> show <chunk> <sent>")
            sys.exit(1)
        chunk_arg = int(sys.argv[3])
        sent_arg = int(sys.argv[4])
        result = show(project, chunk_arg, sent_arg)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "backup":
        if len(sys.argv) < 4:
            print("Usage: python -m core.audio_fix <project> backup <chunk>")
            sys.exit(1)
        _backup_chunk(project, int(sys.argv[3]))
        print(f"Backed up chunk {sys.argv[3]}")

    elif op == "restore":
        if len(sys.argv) < 4:
            print("Usage: python -m core.audio_fix <project> restore <chunk>")
            sys.exit(1)
        try:
            _restore_chunk(project, int(sys.argv[3]))
            print(f"Restored chunk {sys.argv[3]} from backup")
        except FileNotFoundError as e:
            print(f"Error: {e}")

    elif op == "save":
        if len(sys.argv) < 5:
            print("Usage: python -m core.audio_fix <project> save <chunk> <sent> [--new-text \"...\"]")
            sys.exit(1)
        chunk_arg = int(sys.argv[3])
        sent_arg = int(sys.argv[4])
        new_text = None
        if "--new-text" in sys.argv:
            idx = sys.argv.index("--new-text")
            if idx + 1 < len(sys.argv):
                new_text = sys.argv[idx + 1]
        result = save_fix(project, chunk_arg, sent_arg, new_text=new_text)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "apply":
        if len(sys.argv) < 4:
            print("Usage: python -m core.audio_fix <project> apply <chunk>")
            sys.exit(1)
        result = apply_all_pending(project, int(sys.argv[3]))
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "cleanup":
        _cleanup_backups(project)
        print("Backup files cleaned up.")

    else:
        print(f"Unknown operation: {op}")
        sys.exit(1)
