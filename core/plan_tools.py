"""
core/plan_tools.py — reusable tools for manipulating production_plan.json.

All functions are project-agnostic. They operate on file paths or raw dicts.
Use these instead of writing throwaway scripts per project.
"""
from __future__ import annotations
import json, shutil
from pathlib import Path

from core.config import project_dir, load as load_config

ROOT = Path(__file__).parent.parent
FPS = 30


# ── Sentence Map Utilities ───────────────────────────────────────────────────

def load_sentence_map(project: str) -> dict:
    """Load sentence_map.json for a project."""
    path = project_dir(project) / "sentence_map.json"
    if not path.exists():
        raise FileNotFoundError(f"Missing {path} — run TTS or generate from SRT first.")
    return json.loads(path.read_text(encoding="utf-8"))


def sentence_time_range(sentence_map: dict, start_idx: int, end_idx: int) -> tuple[float, float]:
    """Return (start_sec, end_sec) for inclusive sentence range."""
    sentences = sentence_map["sentences"]
    s = sentences[start_idx]
    e = sentences[end_idx]
    return s["start_sec"], e["end_sec"]


def sec_to_frame(sec: float, fps: int = FPS) -> int:
    return round(sec * fps)


# ── Plan Manipulation ─────────────────────────────────────────────────────────

def sync_overlay_timings(plan: dict, sentence_map: dict) -> dict:
    """
    Recursively set every overlay block's start_sec, end_sec, start_frame,
    and duration_frames from sentence_map sentence boundaries.

    Returns the mutated plan dict (also modified in place).
    """
    sentences = sentence_map["sentences"]
    fps = plan.get("meta", {}).get("fps", FPS)
    for block in plan.get("overlay_blocks", []):
        si = block.get("sentence_start_idx")
        ei = block.get("sentence_end_idx")
        if si is None or ei is None:
            continue
        start_s, end_s = sentence_time_range(sentence_map, si, ei)
        block["start_sec"] = round(start_s, 3)
        block["end_sec"] = round(end_s, 3)
        block["start_frame"] = sec_to_frame(start_s, fps)
        block["duration_frames"] = sec_to_frame(end_s, fps) - block["start_frame"]

    plan["meta"]["total_duration_sec"] = sentences[-1]["end_sec"]
    return plan


def normalise_paths(plan: dict) -> dict:
    """
    Fix asset paths for Remotion's staticFile():
    - image paths -> bare filenames (e.g. 'scene_0_base.png')
    - audio_path -> 'audio.mp3'
    """
    for img in plan.get("image_layers", []):
        if img.get("path"):
            img["path"] = f"scene_{img['id']}_base.png"
    plan["meta"]["audio_path"] = "audio.mp3"
    return plan


def validate_plan(plan: dict) -> bool:
    """Validate plan against the Pydantic ProductionPlan schema. Returns True if valid."""
    try:
        from schemas.production import ProductionPlan
        ProductionPlan.parse_obj(plan)
        return True
    except Exception as e:
        print(f"  Validation error: {e}")
        return False


# ── Staging ───────────────────────────────────────────────────────────────────

def stage_to_public(project: str) -> Path:
    """
    Copy assets (images, audio, plan) from projects/<name>/ into
    render-engine/public/ with paths normalised for Remotion.

    Returns the path to the public/ production_plan.json.
    """
    proj = project_dir(project)
    public = ROOT / "render-engine" / "public"
    public.mkdir(parents=True, exist_ok=True)

    plan_path = proj / "production_plan.json"
    if not plan_path.exists():
        raise FileNotFoundError(f"Missing {plan_path}")

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan = normalise_paths(plan)

    # Clean stale scene images before copying new ones
    for f in public.glob("scene_*_base.png"):
        f.unlink()

    # Copy real images, fall back to placeholders
    for img in plan.get("image_layers", []):
        src = proj / "assets" / f"scene_{img['id']}_base.png"
        dst = public / f"scene_{img['id']}_base.png"
        if src.exists():
            shutil.copy2(src, dst)

    # Audio
    audio_src = proj / "audio.mp3"
    if audio_src.exists():
        shutil.copy2(audio_src, public / "audio.mp3")

    # Plan
    pub_plan = public / "production_plan.json"
    pub_plan.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")

    # Props
    props = {"plan": plan}
    (public / "props.json").write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")

    # Also save normalised plan back to project
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"  Staged {len(plan['image_layers'])} images + audio + plan -> render-engine/public/")
    return pub_plan


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m core.plan_tools <project> [sync|stage|validate]")
        sys.exit(1)

    project = sys.argv[1]
    cmd = sys.argv[2] if len(sys.argv) > 2 else "stage"

    if cmd == "sync":
        sm = load_sentence_map(project)
        plan_path = project_dir(project) / "production_plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        sync_overlay_timings(plan, sm)
        plan = normalise_paths(plan)
        plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  Synced {len(plan['overlay_blocks'])} overlay blocks from sentence_map")

    elif cmd == "stage":
        stage_to_public(project)
        print("  Use: npx remotion studio src/Root.tsx --props=public/props.json")

    elif cmd == "validate":
        plan = json.loads((project_dir(project) / "production_plan.json").read_text(encoding="utf-8"))
        ok = validate_plan(plan)
        if ok:
            print("  Plan validates against schema.")
