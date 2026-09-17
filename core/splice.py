"""
core/splice.py — deterministic slot-based chunk rebuild for the Audio Fixer GUI.

WHY THIS EXISTS
---------------
The caption chain (chunk_NNN.json -> script.srt -> sentence_map.json) is a pure
derivation of each chunk's character-level alignment. Every downstream stage
(rejoin, remap) already reconciles cross-chunk offsets from *measured* ffprobe
durations. So the whole system stays in sync if and only if each chunk_NNN.json
matches its own chunk_NNN.mp3.

The old Apply path patched alignment arrays incrementally (epsilon-matched char
ranges, deltas taken from stale timestamps, ffmpeg re-encode drift). Every patch
accumulated error, so captions drifted out of sync.

THIS MODULE
-----------
Rebuilds a chunk cleanly from a ground-truth baseline:

  * A persistent *pristine* copy of the chunk is taken the first time it is
    touched, before any edit. Slot boundaries (char ranges) are derived from the
    pristine alignment deterministically from the word stream — never from
    time-epsilon matching.
  * rebuild_chunk() walks the slots once, resolves each slot's clip (a stored
    version, or the pristine slice), concatenates the clips into the new chunk
    audio, measures every clip with ffprobe, and rebuilds the alignment arrays
    from those measured durations. No incremental patching, no accumulation.

The result is deterministic and idempotent: the rebuilt chunk JSON and the
rebuilt chunk MP3 are both produced from the same list of clips and the same
measured durations, so they cannot drift apart.

STABLE — verified working sync engine (built doya / noor / shifa,
commit bbe9d97). Keep the slot-rebuild + single-encode discipline:
no per-clip re-encode, timestamps from measured audio only.
"""
from __future__ import annotations
import json
import subprocess
import tempfile
from pathlib import Path

from core import config, audio_join

SENTENCE_ENDERS = ("।", "?", "!", "॥")

# Max seconds of inter-sentence silence a replaced clip may eat per side so its
# edges land in clean silence instead of exactly on the caption boundary.
GAP_CAP = 0.150

_PRISTINE_DIR = "_pristine"
_VERSION_DIR = "_versions"


# ── Low-level alignment helpers ────────────────────────────────────────────────

def _char_words(alignment: dict) -> list[dict]:
    """Deterministic word extraction (no time matching).

    Returns [{text, start_char, end_char, start_sec, end_sec}, ...] where
    start_char/end_char are indices into the character arrays.
    """
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]

    words: list[dict] = []
    buf: list[str] = []
    start_idx = None
    wstart = None

    for i, (ch, s, e) in enumerate(zip(chars, starts, ends)):
        if ch.isspace():
            if buf:
                words.append({
                    "text": "".join(buf),
                    "start_char": start_idx,
                    "end_char": i - 1,
                    "start_sec": wstart,
                    "end_sec": ends[i - 1],
                })
                buf = []
                start_idx = None
                wstart = None
            continue
        if not buf:
            start_idx = i
            wstart = s
        buf.append(ch)

    if buf:
        words.append({
            "text": "".join(buf),
            "start_char": start_idx,
            "end_char": len(chars) - 1,
            "start_sec": wstart,
            "end_sec": ends[-1],
        })
    return words


def compute_slots(alignment: dict) -> list[dict]:
    """Compute the slot list from *pristine* character alignment.

    Slot char boundaries are derived from the word stream grouped by sentence
    enders — deterministic and stable across rebuilds.
    """
    words = _char_words(alignment)
    if not words:
        return []

    slots: list[dict] = []
    buf: list[dict] = []

    def flush(buf: list[dict], idx: int) -> dict:
        return {
            "sent_idx": idx,
            "text": " ".join(w["text"] for w in buf),
            "first_char": buf[0]["start_char"],
            "last_char": buf[-1]["end_char"],
            "start_sec": buf[0]["start_sec"],
            "end_sec": buf[-1]["end_sec"],
        }

    for w in words:
        buf.append(w)
        if w["text"].endswith(SENTENCE_ENDERS):
            slots.append(flush(buf, len(slots)))
            buf = []
    if buf:
        slots.append(flush(buf, len(slots)))
    return slots


def _slot_alignment(pristine: dict, slot: dict) -> dict:
    """Return the pristine alignment sliced to a slot, normalized to start at 0."""
    chars = pristine["characters"]
    starts = pristine["character_start_times_seconds"]
    ends = pristine["character_end_times_seconds"]

    first = slot["first_char"]
    last = slot["last_char"]
    base = starts[first]
    return {
        "characters": list(chars[first:last + 1]),
        "character_start_times_seconds": [
            round(s - base, 6) for s in starts[first:last + 1]
        ],
        "character_end_times_seconds": [
            round(e - base, 6) for e in ends[first:last + 1]
        ],
    }


def _normalize(alignment: dict) -> dict:
    """Best-effort normalize an alignment so its first char starts at 0."""
    starts = alignment.get("character_start_times_seconds") or []
    if not starts:
        return alignment
    base = starts[0]
    if base == 0:
        return alignment
    return {
        "characters": list(alignment["characters"]),
        "character_start_times_seconds": [
            round(s - base, 6) for s in starts
        ],
        "character_end_times_seconds": [
            round(e - base, 6) for e in (alignment.get("character_end_times_seconds") or [])
        ],
    }


# ── Path helpers ───────────────────────────────────────────────────────────────

def _chunk_dir(project: str) -> Path:
    return config.project_dir(project) / "_tts_chunks"


def _pristine_dir(project: str, chunk_idx: int) -> Path:
    return _chunk_dir(project) / _PRISTINE_DIR / f"chunk_{chunk_idx:03d}"


def _version_dir(project: str, chunk_idx: int, sent_idx: int) -> Path:
    return _chunk_dir(project) / _VERSION_DIR / f"chunk_{chunk_idx:03d}" / f"sent_{sent_idx:03d}"


def _load_manifest(project: str, chunk_idx: int, sent_idx: int) -> dict:
    mp = _version_dir(project, chunk_idx, sent_idx) / "manifest.json"
    if mp.exists():
        manifest = json.loads(mp.read_text(encoding="utf-8"))
        manifest.setdefault("applied", None)
        return manifest
    return {"versions": [], "active": None, "applied": None}


# ── Prepare (ground truth baseline) ────────────────────────────────────────────

def is_prepared(project: str, chunk_idx: int) -> bool:
    """True if a pristine snapshot exists for this chunk."""
    pdir = _pristine_dir(project, chunk_idx)
    return (pdir / "chunk.json").exists() and (pdir / "slots.json").exists()


def prepare_chunk(project: str, chunk_idx: int) -> None:
    """Snapshot the chunk's pristine alignment/audio and slot model (idempotent).

    Safe to call before any modification. If a pristine snapshot already exists
    it is left untouched.
    """
    cdir = _chunk_dir(project)
    pdir = _pristine_dir(project, chunk_idx)
    pdir.mkdir(parents=True, exist_ok=True)

    json_path = cdir / f"chunk_{chunk_idx:03d}.json"
    mp3_path = cdir / f"chunk_{chunk_idx:03d}.mp3"

    if not (pdir / "chunk.json").exists():
        if not json_path.exists():
            raise FileNotFoundError(f"{json_path} not found")
        pdir.joinpath("chunk.json").write_text(
            json_path.read_text(encoding="utf-8"), encoding="utf-8"
        )

    if not (pdir / "chunk.mp3").exists():
        if not mp3_path.exists():
            raise FileNotFoundError(f"{mp3_path} not found")
        shutil_copy(mp3_path, pdir / "chunk.mp3")

    if not (pdir / "slots.json").exists():
        pristine = json.loads((pdir / "chunk.json").read_text(encoding="utf-8"))
        slots = compute_slots(pristine)
        pdir.joinpath("slots.json").write_text(
            json.dumps(slots, ensure_ascii=False), encoding="utf-8"
        )


def shutil_copy(src: Path, dst: Path) -> None:
    import shutil
    shutil.copy2(str(src), str(dst))


# ── Rebuild ─────────────────────────────────────────────────────────────────────

def _applied_for(project: str, chunk_idx: int, slot: dict) -> str | None:
    """The version to bake for this slot, or None to use the pristine slice."""
    manifest = _load_manifest(project, chunk_idx, slot["sent_idx"])
    applied = manifest.get("applied")
    if applied and applied != "v0":
        return applied
    return None


def rebuild_chunk(project: str, chunk_idx: int) -> dict:
    """Rebuild a chunk's audio + alignment from scratch. Idempotent.

    Reads the pristine baseline, resolves each slot to a clip (applied version
    or the pristine original slice), concatenates all clips into the new chunk
    audio, measures each clip via ffprobe, and reconstructs the chunk alignment
    from those measured durations.
    """
    cdir = _chunk_dir(project)
    mp3_path = cdir / f"chunk_{chunk_idx:03d}.mp3"
    json_path = cdir / f"chunk_{chunk_idx:03d}.json"

    if not is_prepared(project, chunk_idx):
        prepare_chunk(project, chunk_idx)

    pdir = _pristine_dir(project, chunk_idx)
    pristine_json = json.loads((pdir / "chunk.json").read_text(encoding="utf-8"))
    pristine_audio = pdir / "chunk.mp3"
    slots = json.loads((pdir / "slots.json").read_text(encoding="utf-8"))
    if not slots:
        raise ValueError(f"Chunk {chunk_idx} has no slots (check pristine slots.json)")

    pristine_dur = audio_join.probe_duration(pristine_audio)
    n = len(slots)

    with tempfile.TemporaryDirectory(prefix="splice_") as tmp:
        tmpdir = Path(tmp)

        # ── 1. Resolve every slot to a clip + alignment ──
        clips: list[Path] = []
        aligns: list[dict] = []
        for i, slot in enumerate(slots):
            version = _resolve_version(project, chunk_idx, slot)
            if version:
                vdir = _version_dir(project, chunk_idx, slot["sent_idx"])
                clips.append(vdir / f"{version}.mp3")
                aligns.append(json.loads(
                    (vdir / f"{version}.json").read_text(encoding="utf-8")
                ))
            else:
                # pristine original slice [start_i, start_{i+1})
                start = slot["start_sec"]
                end = slots[i + 1]["start_sec"] if i + 1 < n else pristine_dur
                seg = tmpdir / f"s_{i:03d}.mp3"
                _cut(pristine_audio, start, end, seg, end == pristine_dur)
                clips.append(seg)
                aligns.append(_slot_alignment(pristine_json, slot))

        # ── 2. Concatenate the clips into the new chunk audio ──
        # concat_audio returns the raw (measured) duration of each input clip —
        # these are the offsets we use to rebuild the alignment.
        raw_durations = audio_join.concat_audio(clips, mp3_path, gap_ms=0, _tmp_dir=tmpdir)

        # ── 3. Rebuild the alignment arrays from the measured durations ──
        new_chars: list[str] = []
        new_starts: list[float] = []
        new_ends: list[float] = []
        cursor = 0.0
        for i, (align, dur) in enumerate(zip(aligns, raw_durations)):
            a = _normalize(align)
            if new_chars and not new_chars[-1].isspace() and a["characters"]:
                # Slot alignments slice [first..last] char of each word, which
                # drops the inter-sentence space. Re-insert it (zero-width, at
                # the slot boundary) so downstream sentence splitting works.
                new_chars.append(" ")
                new_starts.append(round(cursor, 6))
                new_ends.append(round(cursor, 6))
            for ch, s, e in zip(
                a["characters"],
                a["character_start_times_seconds"],
                a["character_end_times_seconds"],
            ):
                new_chars.append(ch)
                new_starts.append(round(s + cursor, 6))
                new_ends.append(round(e + cursor, 6))
            cursor += dur

        # ── 4. Write the rebuilt alignment ──
        rebuilt = {
            "characters": new_chars,
            "character_start_times_seconds": new_starts,
            "character_end_times_seconds": new_ends,
        }
        json_path.write_text(json.dumps(rebuilt, ensure_ascii=False), encoding="utf-8")

        replacements = sum(1 for slot in slots if _resolve_version(project, chunk_idx, slot))
        print(f"  [splice] chunk {chunk_idx}: rebuilt audio+alignment "
              f"({len(slots)} slots, {replacements} version(s), {cursor:.3f}s)")
        return {"status": "ok", "chunk": chunk_idx, "replacements": replacements}


def _resolve_version(project: str, chunk_idx: int, slot: dict) -> str | None:
    """Apply equality between applied version and the actual saved file."""
    manifest = _load_manifest(project, chunk_idx, slot["sent_idx"])
    applied = manifest.get("applied")
    if not applied or applied == "v0":
        return None
    vdir = _version_dir(project, chunk_idx, slot["sent_idx"])
    if not (vdir / f"{applied}.mp3").exists() or not (vdir / f"{applied}.json").exists():
        return None
    return applied


def _cut(src: Path, start: float, end: float, dst: Path, to_chunk_end: bool) -> None:
    """Extract [start, end] from src into dst (re-encode)."""
    cmd = ["ffmpeg", "-y", "-i", str(src), "-ss", f"{start:.6f}"]
    if not to_chunk_end:
        cmd += ["-to", f"{end:.6f}"]
    cmd += ["-c:a", "libmp3lame", "-q:a", "2", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg cut failed:\n{r.stderr[-2000:]}")


# ── PCM-based surgical cut-and-replace ─────────────────────────────────────────

def apply_versions_by_pcm(
    project: str,
    chunk_idx: int,
    version_map: dict[int, str],
) -> dict:
    """Replace sentences by cutting their caption boundary and slotting in a clip.

    version_map = {sent_idx: version_name, ...}. This is the "delete the old line's
    boundary range and insert the new piece" operation straight from the spec:

      1. Resolve the base to the deterministic *pristine* baseline if one exists
         (fallback: the current chunk). Each slot resolves to a clip: the applied
         version if the manifest has one, else the pristine original slice. Slots in
         version_map override the manifest.
      2. Decode that base audio to PCM once.
      3. For each slot, cut and insert that slot's clip PCM — replaced sentences
         get the version clip, untouched sentences get their pristine PCM verbatim.
         A replaced clip eats half of each flanking silence gap (capped at GAP_CAP)
         so its edges land in clean silence instead of exactly on the caption
         boundary; only its two neighboring slices move.
      4. Encode the assembled PCM once.
      5. Rebuild the alignment from each slot's alignment (version alignment, or
         the pristine slice) offset by the running measured duration.

    Nothing is ever re-encoded per-clip, so no MP3 encoder delay/padding can
    accumulate. The produced audio and JSON agree exactly (verified by pcm_duration
    == last char end in tests).
    """
    from core import config as _config
    from core import audio_join

    proj = _config.project_dir(project)
    cdir = proj / "_tts_chunks"
    mp3_path = cdir / f"chunk_{chunk_idx:03d}.mp3"
    json_path = cdir / f"chunk_{chunk_idx:03d}.json"

    pdir = _pristine_dir(project, chunk_idx)
    if is_prepared(project, chunk_idx):
        base_audio = pdir / "chunk.mp3"
        base_json = json.loads((pdir / "chunk.json").read_text(encoding="utf-8"))
        base_slots = json.loads((pdir / "slots.json").read_text(encoding="utf-8"))
    else:
        prepare_chunk(project, chunk_idx)
        base_audio = pdir / "chunk.mp3"
        base_json = json.loads((pdir / "chunk.json").read_text(encoding="utf-8"))
        base_slots = json.loads((pdir / "slots.json").read_text(encoding="utf-8"))

    if not base_slots:
        raise ValueError(f"Chunk {chunk_idx} has no slots")

    sr = audio_join.SAMPLE_RATE
    ch = audio_join.CHANNELS
    base_dur_samples = round(audio_join.pcm_duration(base_audio, sr) * sr)

    # Resolve every slot to its clip + alignment. version_map overrides manifests.
    clips_pcm: dict[int, bytes] = {}
    aligns: dict[int, dict] = {}
    resolved: dict[int, str | None] = {}
    for slot in base_slots:
        i = slot["sent_idx"]
        resolved[i] = _resolve_version(project, chunk_idx, slot)
        if i in version_map:
            resolved[i] = version_map[i]
        vn = resolved[i]
        if vn:
            vdir = _version_dir(project, chunk_idx, i)
            aligns[i] = json.loads((vdir / f"{vn}.json").read_text(encoding="utf-8"))
        else:
            aligns[i] = _slot_alignment(base_json, slot)

    with tempfile.TemporaryDirectory(prefix="splice_pcm_") as tmp:
        tmpdir = Path(tmp)

        # ── 1. Decode base audio once. ──
        base_pcm_path = tmpdir / "base.s16le"
        audio_join.decode_to_pcm(base_audio, base_pcm_path, sr)
        base_bytes = base_pcm_path.read_bytes()

        # ── 2. Decode every version clip that will be used. ──
        for slot in base_slots:
            i = slot["sent_idx"]
            vn = resolved[i]
            if not vn:
                continue
            clip_pcm = tmpdir / f"v_{i:03d}.s16le"
            audio_join.decode_to_pcm(_version_dir(project, chunk_idx, i) / f"{vn}.mp3", clip_pcm, sr)
            clips_pcm[i] = clip_pcm.read_bytes()

        # ── 3. Assemble audio: each slot is its clip's PCM; untouched slots are
        #       cut verbatim from pristine. ──
        base_dur_sec = base_dur_samples / sr

        # Gap-occupying cuts: a replaced clip eats half of each flanking silence
        # gap (capped) instead of being cut exactly at the caption boundary, so
        # its edges sit in clean silence and never double up against a
        # mis-aligned neighbor letter.
        left_cuts: dict[int, float] = {}
        right_cuts: dict[int, float] = {}
        for idx, slot in enumerate(base_slots):
            i = slot["sent_idx"]
            if i not in clips_pcm:
                continue
            if idx > 0:
                left_gap = max(0.0, slot["start_sec"] - base_slots[idx - 1]["end_sec"])
                left_cuts[i] = max(0.0, slot["start_sec"] - min(left_gap / 2, GAP_CAP))
            else:
                left_cuts[i] = 0.0
            if idx + 1 < len(base_slots):
                right_gap = max(0.0, base_slots[idx + 1]["start_sec"] - slot["end_sec"])
                right_cuts[i] = min(base_dur_sec, slot["end_sec"] + min(right_gap / 2, GAP_CAP))
            else:
                right_cuts[i] = base_dur_sec

        pieces: list[tuple[int, int, int, bytes]] = []
        slice_start_sec: dict[int, float] = {}
        for idx, slot in enumerate(base_slots):
            i = slot["sent_idx"]
            next_start = base_slots[i + 1]["start_sec"] if i + 1 < len(base_slots) else None
            clip = clips_pcm.get(i)
            if clip is not None:
                pieces.append((0, 0, clip))
                continue
            start_sec = right_cuts[i - 1] if i - 1 in right_cuts else slot["start_sec"]
            end_sec = left_cuts[i + 1] if i + 1 in left_cuts else (
                next_start if next_start is not None else base_dur_sec
            )
            slice_start_sec[i] = start_sec
            start_s = round(start_sec * sr)
            end_s = round(end_sec * sr)
            pieces.append((start_s, end_s, base_bytes[start_s * 2 * ch:end_s * 2 * ch]))

        # Rebuild the audio slot-by-slot (PCM, lossless for untouched slots).
        out_parts: list[bytes] = []
        for start_s, end_s, clip in pieces:
            out_parts.append(clip)
        new_bytes = b"".join(out_parts)

        # ── 4. Encode once. ──
        out_pcm = tmpdir / "out.s16le"
        out_pcm.write_bytes(new_bytes)
        audio_join.pcm_to_mp3(out_pcm, mp3_path, sr)

        # ── 5. Rebuild alignment from each slot's alignment + measured durations. ──
        final_chars: list[str] = []
        final_starts: list[float] = []
        final_ends: list[float] = []
        cursor = 0.0
        for slot in base_slots:
            i = slot["sent_idx"]
            a = _normalize(aligns[i])
            # A slot whose slice begins in leading silence (the previous replaced
            # slot ate half the gap) shifts its captions so the first letter
            # stays locked to the audio.
            lead = (slot["start_sec"] - slice_start_sec[i]) if i in slice_start_sec else 0.0
            if final_chars and not final_chars[-1].isspace() and a["characters"]:
                t = final_ends[-1] if final_ends else 0.0
                final_chars.append(" ")
                final_starts.append(round(t, 6))
                final_ends.append(round(t, 6))
            for ch_, s, e in zip(
                a["characters"],
                a["character_start_times_seconds"],
                a["character_end_times_seconds"],
            ):
                final_chars.append(ch_)
                final_starts.append(round(s + cursor + lead, 6))
                final_ends.append(round(e + cursor + lead, 6))
            piece_dur = len(out_parts[i]) / (2 * ch * sr)
            cursor += piece_dur

        rebuilt = {
            "characters": final_chars,
            "character_start_times_seconds": final_starts,
            "character_end_times_seconds": final_ends,
        }
        json_path.write_text(json.dumps(rebuilt, ensure_ascii=False), encoding="utf-8")

    print(f"  [splice] chunk {chunk_idx}: PCM slot rebuild "
          f"({len(base_slots)} slots, {len(version_map)} changed, {cursor:.3f}s)")
    return {"status": "ok", "chunk": chunk_idx, "replacements": len(version_map)}