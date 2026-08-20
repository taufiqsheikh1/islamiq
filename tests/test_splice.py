"""tests/test_splice.py — unit + sync-invariant tests for core.splice.

The redesign's core invariant: a rebuilt chunk_NNN.json must match its own
chunk_NNN.mp3. We synthesize a scratch project (real MP3 silence + synthetic
character alignment), prepare a baseline, add a version, rebuild, and assert
the alignment and audio cannot drift apart.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from core import config, splice  # noqa: E402

TEST_PROJECT = "__splice_test__"


# ── Fixtures ───────────────────────────────────────────────────────────────────

def _project_dir() -> Path:
    return config.project_dir(TEST_PROJECT)


def _chunk_dir() -> Path:
    return _project_dir() / "_tts_chunks"


def _make_silent_mp3(path: Path, dur: float):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi",
         "-i", f"aevalsrc=0:s=44100:c=stereo:d={dur:.3f}",
         "-c:a", "libmp3lame", "-q:a", "2", str(path)],
        check=True, capture_output=True,
    )


def _write_alignment(path: Path, chars, starts, ends):
    path.write_text(json.dumps({
        "characters": chars,
        "character_start_times_seconds": starts,
        "character_end_times_seconds": ends,
    }, ensure_ascii=False), encoding="utf-8")


def _make_chunk(chars, starts, ends, audio_dur):
    cdir = _chunk_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    _write_alignment(cdir / "chunk_001.json", chars, starts, ends)
    _make_silent_mp3(cdir / "chunk_001.mp3", audio_dur)


def _chunk_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True,
    )
    return float(out.stdout.strip())


def _reload_chunk():
    return json.loads((_chunk_dir() / "chunk_001.json").read_text(encoding="utf-8"))


def _reset_chunk():
    """Full isolation: wipe chunk 001 state (audio, json, pristine, versions, backups)."""
    cdir = _chunk_dir()
    for pat in ("chunk_001.mp3", "chunk_001.json"):
        p = cdir / pat
        if p.exists():
            p.unlink()
    for sub in (splice._PRISTINE_DIR, splice._VERSION_DIR, "_backups"):
        d = cdir / sub
        if d.exists():
            shutil.rmtree(str(d))


def setup_module():
    cdir = _chunk_dir()
    if cdir.exists():
        shutil.rmtree(str(cdir))
    cdir.mkdir(parents=True, exist_ok=True)


def teardown_module():
    cdir = _chunk_dir()
    if cdir.exists():
        shutil.rmtree(str(cdir))


# ── Tests ──────────────────────────────────────────────────────────────────────

def test_compute_slots_groups_sentences():
    alignment = {
        "characters": ["a", " ", "b", "।", " ", "c", " ", "d", "?"],
        "character_start_times_seconds": [0, 0.1, 0.2, 0.5, 0.6, 0.7, 0.8, 0.9, 1.2],
        "character_end_times_seconds": [0.09, 0.19, 0.29, 0.6, 0.69, 0.79, 0.89, 0.99, 1.3],
    }
    slots = splice.compute_slots(alignment)
    assert len(slots) == 2
    assert slots[0]["text"].startswith("a")
    assert slots[0]["last_char"] == 3
    assert slots[1]["last_char"] == 8


def test_prepare_snapshots_pristine_and_is_idempotent():
    _reset_chunk()
    _make_chunk(["k", "।"], [0.0], [0.5], 0.6)
    splice.prepare_chunk(TEST_PROJECT, 1)

    pdir = splice._pristine_dir(TEST_PROJECT, 1)
    assert (pdir / "chunk.json").exists()
    assert (pdir / "chunk.mp3").exists()
    assert (pdir / "slots.json").exists()

    before = (pdir / "chunk.json").read_text(encoding="utf-8")
    splice.prepare_chunk(TEST_PROJECT, 1)  # idempotent
    assert (pdir / "chunk.json").read_text(encoding="utf-8") == before


def test_rebuild_syncs_alignment_to_measured_audio():
    """Core invariant: slot offsets == cumulative measured clip durations.

    For a 2-slot chunk (no versions), slot 1's start in the rebuilt alignment
    must equal the measured duration of slot 0's audio slice, and the rebuilt
    chunk audio must measure to the sum of its clip durations.
    """
    _reset_chunk()
    _make_chunk(
        ["এ", "ক", "।", " ", "দ", "ু", "ই", "।"],
        [0.0, 0.10, 0.20, 0.35, 0.45, 0.55, 0.65, 0.75],
        [0.08, 0.18, 0.30, 0.44, 0.54, 0.64, 0.74, 0.85],
        0.95,
    )
    splice.prepare_chunk(TEST_PROJECT, 1)
    result = splice.rebuild_chunk(TEST_PROJECT, 1)

    rebuilt = _reload_chunk()
    assert result["status"] == "ok"
    assert result["replacements"] == 0

    # slot 1 starts where slot 0's measured audio ends (slot0 = 3 chars, then
    # the restored boundary space, so slot1's first char is rebuilt index 4)
    slot0 = splice.compute_slots(_pristine_alignment())[0]
    expected = _measure_pristine_slice(slot0)
    actual = rebuilt["character_start_times_seconds"][4]
    assert abs(actual - expected) < 0.05

    # full rebuilt chunk audio measures to the sum of clip durations
    total = sum(
        _measure_pristine_slice(s)
        for s in splice.compute_slots(_pristine_alignment())
    )
    assert abs(_chunk_duration(_chunk_dir() / "chunk_001.mp3") - total) < 0.05


def _pristine_alignment():
    pdir = splice._pristine_dir(TEST_PROJECT, 1)
    return json.loads((pdir / "chunk.json").read_text(encoding="utf-8"))


def _measure_pristine_slice(slot):
    """Measured duration of slot i's clip in the pristine audio."""
    pdir = splice._pristine_dir(TEST_PROJECT, 1)
    audio = pdir / "chunk.mp3"
    slots = splice.compute_slots(_pristine_alignment())
    idx = slot["sent_idx"]
    end = slots[idx + 1]["start_sec"] if idx + 1 < len(slots) else _chunk_duration(audio)
    return round(end - slot["start_sec"], 3)


def test_rebuild_preserves_unmodified_slot_timing():
    """No version applied -> rebuilt start times match the pristine offsets."""
    _reset_chunk()
    _make_chunk(
        ["এ", "ক", "।", " ", "দ", "ু", "ই", "।"],
        [0.0, 0.10, 0.20, 0.35, 0.45, 0.55, 0.65, 0.75],
        [0.08, 0.18, 0.30, 0.44, 0.54, 0.64, 0.74, 0.85],
        0.95,
    )
    splice.prepare_chunk(TEST_PROJECT, 1)
    splice.rebuild_chunk(TEST_PROJECT, 1)

    rebuilt = _reload_chunk()
    assert rebuilt["character_start_times_seconds"][0] == 0.0
    # slot0 = chars 0..2, then boundary space, slot1 first char at index 4 == pristine 0.45
    assert abs(rebuilt["character_start_times_seconds"][4] - 0.45) < 0.05


def test_rebuild_slots_in_applied_version_and_shifts_following():
    """Apply a version to slot 0; slot 1 must shift past the version's audio."""
    _reset_chunk()
    _make_chunk(
        ["এ", "ক", "।", " ", "দ", "ু", "ই", "।"],
        [0.0, 0.10, 0.20, 0.35, 0.45, 0.55, 0.65, 0.75],
        [0.08, 0.18, 0.30, 0.44, 0.54, 0.64, 0.74, 0.85],
        0.6,
    )
    slots = splice.compute_slots(_reload_chunk())
    assert len(slots) == 2
    splice.prepare_chunk(TEST_PROJECT, 1)

    vdir = splice._version_dir(TEST_PROJECT, 1, 0)
    vdir.mkdir(parents=True, exist_ok=True)
    _write_alignment(vdir / "v1.json", ["নের", "!", "!"], [0.0, 0.2, 0.4], [0.19, 0.39, 0.7])
    _make_silent_mp3(vdir / "v1.mp3", 0.7)
    (vdir / "manifest.json").write_text(
        json.dumps({"versions": ["v1"], "active": "v1", "applied": "v1"}),
        encoding="utf-8",
    )

    result = splice.rebuild_chunk(TEST_PROJECT, 1)
    assert result["replacements"] == 1

    rebuilt = _reload_chunk()
    assert rebuilt["character_start_times_seconds"][0] == 0.0
    # slot0 = 3 chars (v1), then boundary space, slot1's first char at index 4
    # and must start after the applied clip's measured 0.7s
    assert rebuilt["character_start_times_seconds"][4] >= 0.7


def test_rebuild_restores_inter_sentence_spaces():
    """Boundary spaces dropped by slot slicing must be re-inserted on rebuild.

    Without this, the last char of slot 0 ('।') fuses with slot 1's first char,
    so audio_fix.alignment_to_sentences collapses the whole chunk into one
    sentence and the subtitles merge onto a single line.
    """
    _reset_chunk()
    _make_chunk(
        ["এ", "ক", "।", " ", "দ", "ু", "ই", "।"],
        [0.0, 0.10, 0.20, 0.35, 0.45, 0.55, 0.65, 0.75],
        [0.08, 0.18, 0.30, 0.44, 0.54, 0.64, 0.74, 0.85],
        0.95,
    )
    splice.prepare_chunk(TEST_PROJECT, 1)
    splice.rebuild_chunk(TEST_PROJECT, 1)

    rebuilt = _reload_chunk()
    assert rebuilt["characters"][3] == " "

    from core import audio_fix
    sents = audio_fix.alignment_to_sentences(rebuilt)
    assert [s["text"] for s in sents] == ["এক।", "দুই।"]


def test_apply_all_pending_uses_splice():
    """The GUI apply path (apply_all_pending) is idempotent and sets applied."""
    from core import audio_fix

    _reset_chunk()
    _make_chunk(
        ["এ", "ক", "।", "দ", "ু", "ই", "।"],
        [0.0, 0.10, 0.20, 0.35, 0.45, 0.55, 0.65],
        [0.08, 0.18, 0.30, 0.44, 0.54, 0.64, 0.75],
        0.85,
    )
    splice.prepare_chunk(TEST_PROJECT, 1)

    # mark slot 0 active (pending) via a saved version
    vdir = splice._version_dir(TEST_PROJECT, 1, 0)
    vdir.mkdir(parents=True, exist_ok=True)
    _write_alignment(vdir / "v1.json", ["ন"] , [0.0], [0.3])
    _make_silent_mp3(vdir / "v1.mp3", 0.3)
    (vdir / "manifest.json").write_text(
        json.dumps({"versions": ["v0", "v1"], "active": "v1", "applied": None}),
        encoding="utf-8",
    )

    audio_fix.apply_all_pending(TEST_PROJECT, 1)
    rebuilt = _reload_chunk()
    assert rebuilt["character_start_times_seconds"][0] == 0.0
    (vdir / "manifest.json").read_text  # applied now set
    manifest = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["applied"] == "v1"


def test_apply_pcm_eats_half_gap_and_locks_next_captions():
    """Replaced clips eat half the flanking silence; the next slot's captions
    shift by the same amount so they stay locked to the audio.

    chunk_001: slot0 = "ক।" [0.0, 0.15], slot1 = "দ।" [0.3, 0.45], gap 0.15.
    Replace slot0 with a 0.2s clip. The clip eats half the gap (0.075), so
    slot1's slice starts at 0.225 and its first letter lands at cursor(0.2)
    + lead(0.075) == 0.275.
    """
    _reset_chunk()
    _make_chunk(
        ["ক", "।", " ", "দ", "।"],
        [0.0, 0.10, 0.20, 0.30, 0.40],
        [0.09, 0.15, 0.29, 0.39, 0.45],
        0.50,
    )
    splice.prepare_chunk(TEST_PROJECT, 1)

    vdir = splice._version_dir(TEST_PROJECT, 1, 0)
    vdir.mkdir(parents=True, exist_ok=True)
    _write_alignment(vdir / "v1.json", ["ন"], [0.0], [0.2])
    _make_silent_mp3(vdir / "v1.mp3", 0.2)
    (vdir / "manifest.json").write_text(
        json.dumps({"versions": ["v0", "v1"], "active": "v1", "applied": "v1"}),
        encoding="utf-8",
    )

    result = splice.apply_versions_by_pcm(TEST_PROJECT, 1, {0: "v1"})
    assert result["replacements"] == 1

    rebuilt = _reload_chunk()
    # rebuilt chars: 0="ন" (clip), 1=" " (boundary space), 2="দ", 3="।"
    assert rebuilt["character_start_times_seconds"][0] == 0.0
    assert abs(rebuilt["character_start_times_seconds"][2] - 0.275) < 0.05
    # total audio == clip (0.2) + slot1 slice pristine[0.225, 0.5] (0.275)
    assert abs(_chunk_duration(_chunk_dir() / "chunk_001.mp3") - 0.475) < 0.05