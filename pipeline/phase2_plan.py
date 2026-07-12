"""pipeline/phase2_plan.py — Phase 2: Plan (dual-track design + Quranic integration).

Input:  projects/<name>/design_tree.json + sentence_map.json
Output: projects/<name>/production_plan.json

The LLM now outputs image_layers and overlay_blocks as independent parallel tracks.
Each leaf node from the fractal tree is a segment for the LLM to design.
"""
from __future__ import annotations
import json
import re
import time
from pathlib import Path
from typing import Any

import requests

from core import config, llm
from schemas.fractal import FractalTree
from schemas.production import (
    ProductionPlan, ProductionMeta, ImageLayer, OverlayBlock,
    MotionText, Animation, TransitionSpec,
)
from schemas.sentence import SentenceMap


QURAN_API_BASE = "https://api.alquran.cloud/v1/ayah"

_VERSE_RE_PATTERNS = [
    re.compile(r"সূরা\s+[\w\-']+\s+(\d+)[:\s]+(\d+)"),
    re.compile(r"سورة\s+[\w\-']+\s*(\d+)[:\s]+(\d+)"),
    re.compile(r"(?:সূরা|سورة)\s+(?:[\w\-']+\s+)?(\d+)[:\s]+(\d+)"),
]

_BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def _load_prompt(name: str) -> str:
    path = Path(__file__).parent.parent / "prompts" / f"{name}.txt"
    return path.read_text(encoding="utf-8")


VALID_STYLES = {"title", "body", "arabic", "translation", "bullet"}
VALID_LAYOUTS = {
    "centered_title", "verse_card", "bullet_list",
    "cinematic_body", "split_panel", "minimal_body",
}


def _sanitize_style(value: str) -> str:
    if value in VALID_STYLES:
        return value
    if value in VALID_LAYOUTS:
        return "body"
    return "body"


def _sanitize_layout(value: str) -> str:
    if value in VALID_LAYOUTS:
        return value
    return "minimal_body"


def _detect_verse_refs(text: str) -> list[dict[str, int]]:
    refs: list[dict[str, int]] = []
    for pattern in _VERSE_RE_PATTERNS:
        for m in pattern.finditer(text):
            surah = m.group(1).translate(_BENGALI_DIGITS)
            ayah = m.group(2).translate(_BENGALI_DIGITS)
            try:
                refs.append({"surah": int(surah), "ayah": int(ayah)})
            except ValueError:
                continue
    seen = set()
    unique = []
    for r in refs:
        key = (r["surah"], r["ayah"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def fetch_arabic_ayah(surah: int, ayah: int) -> str | None:
    url = f"{QURAN_API_BASE}/{surah}:{ayah}"
    try:
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            data = r.json().get("data", {})
            return data.get("text") or data.get("data", {}).get("text")
        print(f"  ⚠ Quran API {r.status_code} for {surah}:{ayah}")
    except Exception as e:
        print(f"  ⚠ Quran API error for {surah}:{ayah}: {type(e).__name__}")
    return None


def _build_previous_context(prev_summary: str | None) -> str:
    if not prev_summary:
        return "This is the first segment. No previous visual context."
    return f"Previous segment visual style: {prev_summary}. Ensure visual continuity."


def _format_verse_refs(refs: list[dict[str, int]]) -> str:
    if not refs:
        return "none"
    return ", ".join(f"{r['surah']}:{r['ayah']}" for r in refs)


def _sec_to_frames(sec: float, fps: int) -> int:
    return int(sec * fps)


def _inject_arabic_and_compute_frames(
    raw: dict[str, Any],
    segment_start_sec: float,
    fps: int,
    segment_text: str,
) -> tuple[list[dict], list[dict], str]:
    """Parse LLM output, inject Arabic, compute frames from seconds."""
    raw_images = raw.get("image_layers", []) or []
    raw_overlays = raw.get("overlay_blocks", []) or []
    verse_refs = raw.get("verse_references", []) or []
    style_summary = raw.get("style_summary", "default")

    # Fetch Arabic for all verse refs in this segment
    arabic_map: dict[tuple[int, int], str] = {}
    for ref in verse_refs:
        arabic = fetch_arabic_ayah(ref["surah"], ref["ayah"])
        if arabic:
            arabic_map[(ref["surah"], ref["ayah"])] = arabic
        time.sleep(0.15)

    image_layers = []
    for idx, img in enumerate(raw_images):
        start_sec = img.get("start_sec", 0.0)
        end_sec = img.get("end_sec", start_sec + 1.0)
        image_layers.append({
            "id": img.get("id", idx),
            "start_frame": _sec_to_frames(segment_start_sec + start_sec, fps),
            "duration_frames": _sec_to_frames(end_sec - start_sec, fps),
            "start_sec": segment_start_sec + start_sec,
            "end_sec": segment_start_sec + end_sec,
            "concept": img.get("concept", ""),
            "path": None,
            "transition_in": {
                "type": img.get("transition_in", "fade"),
                "frames": 15,
            },
            "transition_out": {
                "type": img.get("transition_out", "fade"),
                "frames": 15,
            },
        })

    overlay_blocks = []
    for idx, blk in enumerate(raw_overlays):
        start_sec = blk.get("start_sec", 0.0)
        end_sec = blk.get("end_sec", start_sec + 1.0)
        layout = _sanitize_layout(blk.get("layout", "minimal_body"))
        texts_raw = blk.get("texts", []) or []
        anims_raw = blk.get("animations", []) or []

        texts = []
        for t in texts_raw:
            style = _sanitize_style(t.get("style", "body"))
            txt = t.get("text", "")

            # If it's an arabic slot and we have fetched Arabic, inject it
            if style == "arabic" and not txt and verse_refs:
                for ref in verse_refs:
                    fetched = arabic_map.get((ref["surah"], ref["ayah"]))
                    if fetched:
                        txt = fetched
                        break

            texts.append({
                "text": txt,
                "style": style,
                "delay_frames": int(t.get("delay_frames", 0)),
            })

        animations = []
        for a in anims_raw:
            animations.append({
                "target_index": int(a.get("target_index", 0)),
                "type": a.get("type", "fadeIn"),
                "start_frame_from_scene_start": int(a.get("start_frame_from_scene_start", 0)),
                "duration_frames": int(a.get("duration_frames", 30)),
            })

        # Auto-generate animations if none provided
        if not animations and texts:
            for ti, t in enumerate(texts):
                animations.append({
                    "target_index": ti,
                    "type": "fadeIn",
                    "start_frame_from_scene_start": t.get("delay_frames", ti * 30),
                    "duration_frames": 30,
                })

        overlay_blocks.append({
            "id": blk.get("id", idx),
            "start_frame": _sec_to_frames(segment_start_sec + start_sec, fps),
            "duration_frames": _sec_to_frames(end_sec - start_sec, fps),
            "start_sec": segment_start_sec + start_sec,
            "end_sec": segment_start_sec + end_sec,
            "layout": layout,
            "texts": texts,
            "animations": animations,
            "background_css": blk.get("background_css"),
            "transition_in": {
                "type": blk.get("transition_in", "fade"),
                "frames": 15,
            },
            "transition_out": {
                "type": blk.get("transition_out", "fade"),
                "frames": 15,
            },
            "style_summary": style_summary,
        })

    return image_layers, overlay_blocks, style_summary


def _call_llm_for_segment(
    director_note: str, prev_summary: str | None,
    sm: SentenceMap, start_idx: int, end_idx: int,
    duration_sec: float,
) -> dict[str, Any] | None:
    segment_text = sm.text_for_range(start_idx, end_idx)
    verse_refs = _detect_verse_refs(segment_text)
    prev_ctx = _build_previous_context(prev_summary)

    prompt = _load_prompt("modality_plan").format(
        director_note=director_note,
        previous_context=prev_ctx,
        start_idx=start_idx,
        end_idx=end_idx,
        duration_sec=duration_sec,
        segment_text=segment_text,
        verse_refs=_format_verse_refs(verse_refs),
    )

    return llm.ask_json(prompt, temperature=0.4, max_tokens=1500)


def run(project: str, *, skip_llm: bool = False) -> ProductionPlan:
    proj = config.project_dir(project)
    tree_path = proj / "design_tree.json"
    sm_path = proj / "sentence_map.json"

    if not tree_path.exists():
        raise FileNotFoundError(f"design_tree.json not found in {proj}")
    if not sm_path.exists():
        raise FileNotFoundError(f"sentence_map.json not found in {proj}")

    tree = FractalTree.model_validate_json(tree_path.read_text(encoding="utf-8"))
    sm = SentenceMap.model_validate_json(sm_path.read_text(encoding="utf-8"))

    cfg = config.load()
    fps = cfg.get("framerate", 30)
    resolution = cfg["resolution"]
    audio_path = str(proj / "audio.mp3")
    total_duration = sm.duration_sec

    leaves = tree.leaves()
    print(f"  📝 Planning {len(leaves)} segment(s) with dual-track design...")

    all_image_layers: list[dict] = []
    all_overlay_blocks: list[dict] = []
    prev_summary: str | None = None
    global_img_id = 0
    global_ovl_id = 0

    for leaf in leaves:
        segment_start = leaf.range.start_sec
        segment_duration = leaf.range.end_sec - segment_start

        if skip_llm:
            raw = {
                "image_layers": [],
                "overlay_blocks": [],
                "style_summary": "fallback",
            }
        else:
            raw = _call_llm_for_segment(
                tree.director_note, prev_summary, sm,
                leaf.range.start_idx, leaf.range.end_idx,
                segment_duration,
            )

        if raw is None:
            raw = {"image_layers": [], "overlay_blocks": [], "style_summary": "error"}

        images, overlays, summary = _inject_arabic_and_compute_frames(
            raw, segment_start, fps,
            sm.text_for_range(leaf.range.start_idx, leaf.range.end_idx),
        )

        # Renumber IDs globally
        for img in images:
            img["id"] = global_img_id
            global_img_id += 1
            all_image_layers.append(img)

        for ovl in overlays:
            ovl["id"] = global_ovl_id
            global_ovl_id += 1
            all_overlay_blocks.append(ovl)

        prev_summary = summary

    # Post-process: eliminate gaps between image layers.
    # Extend each image to fill to the next image's start.
    if all_image_layers:
        all_image_layers.sort(key=lambda i: i["start_frame"])
        # First image starts at 0
        all_image_layers[0]["start_frame"] = 0
        all_image_layers[0]["start_sec"] = 0.0
        # Stitch consecutive images
        for i in range(1, len(all_image_layers)):
            prev_end = all_image_layers[i - 1]["start_frame"] + all_image_layers[i - 1]["duration_frames"]
            curr_start = all_image_layers[i]["start_frame"]
            if curr_start > prev_end:
                # Extend previous image to fill the gap
                all_image_layers[i - 1]["duration_frames"] += (curr_start - prev_end)
                all_image_layers[i - 1]["end_sec"] = all_image_layers[i]["start_sec"]
            if all_image_layers[i]["start_frame"] < prev_end:
                # Overlap: push current image forward
                all_image_layers[i]["start_frame"] = prev_end
                all_image_layers[i]["start_sec"] = all_image_layers[i - 1]["end_sec"]
            # Ensure current image starts exactly where previous ends
            all_image_layers[i]["start_frame"] = (
                all_image_layers[i - 1]["start_frame"] + all_image_layers[i - 1]["duration_frames"]
            )
            all_image_layers[i]["start_sec"] = all_image_layers[i - 1]["end_sec"]
        # Last image extends to end of video
        last = all_image_layers[-1]
        total_frames_needed = int(total_duration * fps)
        last_frame = last["start_frame"] + last["duration_frames"]
        if last_frame < total_frames_needed:
            last["duration_frames"] = total_frames_needed - last["start_frame"]
            last["end_sec"] = total_duration

    production = ProductionPlan(
        meta=ProductionMeta(
            fps=fps,
            resolution=resolution,
            audio_path=audio_path,
            total_duration_sec=total_duration,
        ),
        image_layers=[ImageLayer(**i) for i in all_image_layers],
        overlay_blocks=[OverlayBlock(**o) for o in all_overlay_blocks],
        director_note=tree.director_note,
    )

    plan_path = proj / "production_plan.json"
    plan_path.write_text(
        json.dumps(production.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"  ✓ production_plan.json written "
          f"({len(all_image_layers)} image(s), {len(all_overlay_blocks)} overlay(s))")
    return production


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.phase2_plan <project_name>")
        sys.exit(1)
    run(sys.argv[1])
