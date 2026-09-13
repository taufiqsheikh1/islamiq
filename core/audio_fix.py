"""
core/audio_fix.py — surgical audio sentence replacement.

Works at the chunk level: finds sentences within chunk alignment JSONs,
regenerates a single sentence via ElevenLabs, and stores the result as a
"version" clip. The chunk audio files themselves are never mutated — the
canonical timeline (core/timeline.py) renders audio.mp3 from pristine chunks
+ version clips + gaps, and derives all timestamps from REAL audio durations.

Version model (per sentence, in _tts_chunks/_versions/chunk_NNN/sent_MMM/):
    v0        the original take (extracted from the pristine chunk)
    v1, v2..  regenerated takes
    manifest.json -> {versions, active, applied}
        active   the version currently selected for preview
        applied  the version committed into the audio (None/v0 = pristine)

Usage:
  python -m core.audio_fix <project> find <word> [--chunk N] [--time <s>]
  python -m core.audio_fix <project> show <chunk> <sent>
  python -m core.audio_fix <project> save <chunk> <sent> [--new-text "..."]
  python -m core.audio_fix <project> fix <chunk> <sent> [--new-text "..."]
  python -m core.audio_fix <project> apply <chunk>
  python -m core.audio_fix <project> fix-bulk <chunk> <sent_ver_map.json>
  python -m core.audio_fix <project> migrate
"""
from __future__ import annotations
import json, shutil, subprocess, sys, tempfile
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
    """Extract a single sentence's audio from a pristine chunk MP3."""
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
    """Real audio duration in seconds of each saved version clip (ffprobe)."""
    vdir = _version_path(project, chunk_idx, sent_idx)
    durations = {}
    if not vdir.exists():
        return durations
    for vj in sorted(vdir.glob("v*.mp3")):
        try:
            out = subprocess.run(
                ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
                 "-of", "csv=p=0", str(vj)],
                capture_output=True, text=True
            ).stdout.strip()
            durations[vj.stem] = round(float(out), 3) if out else 0.0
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
    """Select (make active) a version for a sentence WITHOUT committing it.

    Only updates the manifest's `active` field so the GUI can preview/swap
    versions during playback. Chunk audio and audio.mp3 stay untouched until
    apply_all_pending() commits.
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


# ── Find ─────────────────────────────────────────────────────────────────────

def find(project: str, word: str, chunk_idx: int | None = None,
         time_sec: float | None = None) -> list[dict]:
    """Search chunk alignment JSONs for sentences containing `word`."""
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    if not chunk_dir.exists():
        raise FileNotFoundError(f"_tts_chunks/ not found in {proj}. Run TTS first.")

    chunk_files = sorted(chunk_dir.glob("chunk_*.json"))
    if not chunk_files:
        raise FileNotFoundError(f"No chunk alignment files in {chunk_dir}.")

    results = []
    for cf in chunk_files:
        c_idx = int(cf.stem.split("_")[1])
        if chunk_idx is not None and c_idx != chunk_idx:
            continue

        alignment = json.loads(cf.read_text(encoding="utf-8"))
        sentences = alignment_to_sentences(alignment)

        for s_idx, sent in enumerate(sentences):
            if word not in sent["text"]:
                continue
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

    if time_sec is not None and results:
        from core import timeline
        global_offsets = timeline.chunk_start_offsets(project)
        for r in results:
            offset = global_offsets.get(r["chunk"], 0)
            r["global_start"] = offset + r["start_sec"]
            r["global_end"] = offset + r["end_sec"]
        results.sort(key=lambda r: abs(r["global_start"] - time_sec))

    return results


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
    from core import timeline
    offsets = timeline.chunk_start_offsets(project)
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


# ── Save-only fix (GUI workflow) ────────────────────────────────────────────

def save_fix(project: str, chunk_idx: int, sent_idx: int,
             new_text: str | None = None) -> dict:
    """
    Generate a new version of one sentence and save it WITHOUT committing.

    The chunk is never touched. Later, apply_all_pending() commits the version
    and timeline.rebuild() re-renders audio.mp3 + script.srt + sentence_map.
    """
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    json_path = chunk_dir / f"chunk_{chunk_idx:03d}.json"

    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    sentences = alignment_to_sentences(alignment)

    if sent_idx >= len(sentences):
        raise IndexError(
            f"Sentence {sent_idx} not found. Chunk {chunk_idx} has "
            f"{len(sentences)} sentences (0-{len(sentences)-1})."
        )

    target = sentences[sent_idx]
    text_to_generate = new_text if new_text else target["text"]
    old_duration = target["end_sec"] - target["start_sec"]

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

        new_version = _next_version_name(manifest)
        _save_version(project, chunk_idx, sent_idx, new_version, new_b_path, new_alignment)
        manifest["versions"].append(new_version)
        manifest["active"] = new_version
        _save_manifest(project, chunk_idx, sent_idx, manifest)

    from core.audio_join import probe_duration
    new_b_dur = probe_duration(Path(proj) / _VERSION_DIR / f"chunk_{chunk_idx:03d}"
                               / f"sent_{sent_idx:03d}" / f"{new_version}.mp3")

    delta = new_b_dur - old_duration
    print(f"  [ok] sent[{sent_idx}] -> {new_version} saved (delta: {delta:+.3f}s, not committed)")

    return {
        "chunk": chunk_idx,
        "sentence": sent_idx,
        "old_duration": round(old_duration, 3),
        "new_duration": round(new_b_dur, 3),
        "delta": round(delta, 3),
        "versions": manifest["versions"],
        "active_version": manifest["active"],
    }


# ── Fix / commit ─────────────────────────────────────────────────────────────

def fix(project: str, chunk_idx: int, sent_idx: int,
        new_text: str | None = None) -> dict:
    """Generate a new version for a sentence AND commit it immediately."""
    result = save_fix(project, chunk_idx, sent_idx, new_text)
    manifest = _get_or_create_manifest(project, chunk_idx, sent_idx)
    manifest["applied"] = result["active_version"]
    _save_manifest(project, chunk_idx, sent_idx, manifest)
    from core import timeline
    timeline.rebuild(project)
    result["applied_version"] = result["active_version"]
    return result


def apply_all_pending(project: str, chunk_idx: int) -> dict:
    """Commit every pending (active-but-not-applied) version in a chunk.

    Committing only updates manifests — the audio is rebuilt separately via
    timeline.rebuild() (the GUI calls /rejoin after all chunks are committed).
    """
    proj = config.project_dir(project)
    json_path = proj / "_tts_chunks" / f"chunk_{chunk_idx:03d}.json"
    alignment = json.loads(json_path.read_text(encoding="utf-8"))
    sentences = alignment_to_sentences(alignment)

    count = 0
    for i in range(len(sentences)):
        manifest = _get_or_create_manifest(project, chunk_idx, i)
        active = manifest.get("active")
        if active and active in manifest.get("versions", []) and active != "v0":
            manifest["applied"] = active
            _save_manifest(project, chunk_idx, i, manifest)
            count += 1

    if count == 0:
        print(f"  [apply] chunk {chunk_idx}: no pending versions")
    else:
        print(f"  [apply] chunk {chunk_idx}: committed {count} version(s)")
    return {"status": "ok", "chunk": chunk_idx, "committed": count}


def apply_all(project: str) -> dict:
    """Commit every pending version across all chunks."""
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    total = 0
    for cf in sorted(chunk_dir.glob("chunk_*.json")):
        c_idx = int(cf.stem.split("_")[1])
        total += apply_all_pending(project, c_idx)["committed"]
    return {"status": "ok", "committed": total}


def fix_bulk(project: str, chunk_idx: int, version_map: dict[int, str]) -> dict:
    """Commit an explicit {sent_idx: version} map for a chunk and rebuild."""
    from core import timeline
    for sent_idx, version in version_map.items():
        manifest = _get_or_create_manifest(project, chunk_idx, sent_idx)
        if version not in manifest.get("versions", []):
            raise ValueError(f"Version {version} not saved for sent {sent_idx}")
        manifest["active"] = version
        manifest["applied"] = version
        _save_manifest(project, chunk_idx, sent_idx, manifest)
    timeline.rebuild(project)
    return {"status": "ok", "chunk": chunk_idx, "replacements": len(version_map)}


# ── Migration ────────────────────────────────────────────────────────────────

def migrate(project: str) -> dict:
    """Re-baseline a project created under the old splicing model.

    The old model baked applied versions INTO the chunk MP3s. Under the new
    model chunks are the immutable base, so any sentence with `applied != v0`
    is re-based: applied/active are reset to v0 and the baked chunk becomes
    the pristine base. Version clips (v1..) are kept for browsing/auditioning;
    re-selecting one is idempotent because the overlay replaces identical
    content.
    """
    proj = config.project_dir(project)
    chunk_dir = proj / "_tts_chunks"
    migrated = 0

    for cf in sorted(chunk_dir.glob("chunk_*.json")):
        c_idx = int(cf.stem.split("_")[1])
        alignment = json.loads(cf.read_text(encoding="utf-8"))
        sentences = alignment_to_sentences(alignment)
        for i in range(len(sentences)):
            manifest = list_versions(project, c_idx, i)
            applied = manifest.get("applied")
            if applied and applied != "v0":
                manifest["applied"] = "v0"
                manifest["active"] = "v0"
                _save_manifest(project, c_idx, i, manifest)
                migrated += 1

    marker = chunk_dir / "_migrated"
    marker.write_text("1", encoding="utf-8")
    print(f"  [migrate] re-based {migrated} applied sentence(s)")
    return {"status": "ok", "migrated": migrated}


def ensure_migrated(project: str) -> None:
    """Run migrate() once per project (idempotent, marker-guarded)."""
    marker = config.project_dir(project) / "_tts_chunks" / "_migrated"
    if marker.exists():
        return
    migrate(project)


# ── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python -m core.audio_fix <project> <op> [args...]")
        print("  find       <word> [--chunk N] [--time <s>]")
        print("  show       <chunk> <sent>")
        print("  save       <chunk> <sent> [--new-text \"...\"]   (version only, no commit)")
        print("  fix        <chunk> <sent> [--new-text \"...\"]   (version + commit + rebuild)")
        print("  apply      <chunk>                               (commit all pending versions)")
        print("  fix-bulk   <chunk> <sent_ver_map.json>           (commit explicit map + rebuild)")
        print("  migrate                                         (re-baseline old projects)")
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

    elif op == "show":
        if len(sys.argv) < 5:
            print("Usage: python -m core.audio_fix <project> show <chunk> <sent>")
            sys.exit(1)
        result = show(project, int(sys.argv[3]), int(sys.argv[4]))
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "save":
        if len(sys.argv) < 5:
            print("Usage: python -m core.audio_fix <project> save <chunk> <sent> [--new-text \"...\"]")
            sys.exit(1)
        new_text = None
        if "--new-text" in sys.argv:
            new_text = sys.argv[sys.argv.index("--new-text") + 1]
        result = save_fix(project, int(sys.argv[3]), int(sys.argv[4]), new_text=new_text)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "fix":
        if len(sys.argv) < 5:
            print("Usage: python -m core.audio_fix <project> fix <chunk> <sent> [--new-text \"...\"]")
            sys.exit(1)
        new_text = None
        if "--new-text" in sys.argv:
            new_text = sys.argv[sys.argv.index("--new-text") + 1]
        result = fix(project, int(sys.argv[3]), int(sys.argv[4]), new_text=new_text)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "apply":
        if len(sys.argv) < 4:
            print("Usage: python -m core.audio_fix <project> apply <chunk>")
            sys.exit(1)
        result = apply_all_pending(project, int(sys.argv[3]))
        from core import timeline
        timeline.rebuild(project)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "fix-bulk":
        if len(sys.argv) < 5:
            print("Usage: python -m core.audio_fix <project> fix-bulk <chunk> <sent_ver_map.json>")
            sys.exit(1)
        version_map = json.loads(sys.argv[4])
        version_map = {int(k): v for k, v in version_map.items()}
        result = fix_bulk(project, int(sys.argv[3]), version_map)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif op == "migrate":
        result = migrate(project)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    else:
        print(f"Unknown operation: {op}")
        sys.exit(1)
