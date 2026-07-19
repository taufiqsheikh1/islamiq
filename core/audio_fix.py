"""
core/audio_fix.py — surgical audio sentence replacement.

Works at the chunk level: finds sentences within chunk alignment JSONs,
cuts out a single sentence, regenerates it via ElevenLabs, stitches the
chunk back together, and updates the alignment data. Rejoin afterward.

Usage:
  python -m core.audio_fix <project> find <word> [--chunk N] [--time <s>]
  python -m core.audio_fix <project> fix <chunk> <sent> [--new-text "..."]
  python -m core.audio_fix <project> show <chunk> <sent>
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

    # Compute character indices for each sentence
    chars = alignment["characters"]
    starts_arr = alignment["character_start_times_seconds"]
    ends_arr = alignment["character_end_times_seconds"]

    for sent in sentences:
        first_idx = None
        last_idx = None
        for i, (s, e) in enumerate(zip(starts_arr, ends_arr)):
            if e >= sent["start_sec"] and first_idx is None:
                first_idx = i
            if s <= sent["end_sec"]:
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
        new_text: str | None = None) -> dict:
    """
    Surgically replace one sentence in a chunk.

    1. Cut chunk into 3 parts at sentence boundaries
    2. Regenerate the middle sentence via ElevenLabs
    3. Stitch back together and update alignment JSON
    4. Return duration delta

    Without new_text, regenerates same text for pronunciation fix.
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
    cut_start = target["start_sec"]
    cut_end = target["end_sec"]
    old_duration = cut_end - cut_start
    text_to_generate = new_text if new_text else target["text"]

    print(f"  ✂ Cutting chunk {chunk_idx}, sentence {sent_idx}")
    print(f"     Text: {text_to_generate[:80]}...")
    print(f"     Cut: {cut_start:.3f}s -> {cut_end:.3f}s ({(old_duration):.3f}s)")

    # ── 1. Extract parts A and C ──
    with tempfile.TemporaryDirectory() as tmp:
        part_a = Path(tmp) / "part_a.mp3"
        part_c = Path(tmp) / "part_c.mp3"

        # Part A: everything before the sentence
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

        # Part C: everything after the sentence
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
        print(f"  🎙️  Regenerating ({len(text_to_generate)} chars)...")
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

        # ── 3. Stitch ──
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

        # Replace the chunk
        shutil.move(str(output_mp3), str(mp3_path))

        # ── 4. Splice alignment JSON ──
        _splice_alignment(alignment, new_alignment, target, cut_start)
        json_path.write_text(json.dumps(alignment, ensure_ascii=False), encoding="utf-8")

    delta = new_b_dur - old_duration
    print(f"  ✓ Chunk {chunk_idx} updated (delta: {delta:+.3f}s)")

    return {
        "chunk": chunk_idx,
        "sentence": sent_idx,
        "old_duration": round(old_duration, 3),
        "new_duration": round(new_b_dur, 3),
        "delta": round(delta, 3),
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

    print(f"  ✂ Cutting chunk {chunk_idx}, sentence {sent_idx}, words {first_word_idx}-{last_word_idx}")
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
    print(f"  ✓ Chunk {chunk_idx} word fix applied (delta: {delta:+.3f}s)")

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
    new_dur = new_ends[-1] - new_starts[0] if new_ends else 0.0

    old_dur = ends[last_char] - starts[first_char]
    delta = new_dur - old_dur if new_ends else 0.0

    post_chars = chars[last_char + 1:]
    post_starts = [ts + delta for ts in starts[last_char + 1:]]
    post_ends = [ts + delta for ts in ends[last_char + 1:]]

    alignment["characters"] = pre_chars + new_chars + post_chars
    alignment["character_start_times_seconds"] = pre_starts + new_starts + post_starts
    alignment["character_end_times_seconds"] = pre_ends + new_ends + post_ends


def _splice_alignment(alignment: dict, new_alignment: dict,
                      target_sentence: dict, cut_start: float):
    """Splice new_alignment into alignment at target_sentence position."""
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]

    pre_end_idx = target_sentence["first_char_idx"]
    post_start_idx = target_sentence["last_char_idx"] + 1
    pre_duration = cut_start

    # Part A: unchanged (up to first_char_idx)
    pre_chars = chars[:pre_end_idx]
    pre_starts = starts[:pre_end_idx]
    pre_ends = ends[:pre_end_idx]

    # The new sentence's alignment, offset by pre_duration
    new_chars = list(new_alignment["characters"])
    new_starts = [ts + pre_duration for ts in new_alignment["character_start_times_seconds"]]
    new_ends = [ts + pre_duration for ts in new_alignment["character_end_times_seconds"]]
    new_dur = new_ends[-1] - new_starts[0] if new_ends else 0.0

    # Part C: after last_char_idx, shifted by delta
    old_sent_dur = target_sentence["end_sec"] - target_sentence["start_sec"]
    delta = new_dur - old_sent_dur if new_ends else 0.0
    post_chars = chars[post_start_idx:]
    post_starts = [ts + delta for ts in starts[post_start_idx:]]
    post_ends = [ts + delta for ts in ends[post_start_idx:]]

    alignment["characters"] = pre_chars + new_chars + post_chars
    alignment["character_start_times_seconds"] = pre_starts + new_starts + post_starts
    alignment["character_end_times_seconds"] = pre_ends + new_ends + post_ends


# ── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python -m core.audio_fix <project> <op> [args...]")
        print("  find       <word> [--chunk N] [--time <s>]")
        print("  fix        <chunk> <sent> [--new-text \"...\"]")
        print("  fix-words  <chunk> <sent> <first_word> <last_word> [--new-text \"...\"]")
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

    elif op == "cleanup":
        _cleanup_backups(project)
        print("Backup files cleaned up.")

    else:
        print(f"Unknown operation: {op}")
        sys.exit(1)
