"""pipeline/phase2_plan.py — Phase 2: Plan (per-scene design + Quranic integration).

Input:  projects/<name>/design_tree.json + sentence_map.json
Output: projects/<name>/production_plan.json
"""
from __future__ import annotations
import json
import re
import time
from pathlib import Path
from typing import Any

import requests

from core import config, llm
from schemas.fractal import FractalTree, FractalNode
from schemas.production import (
    ProductionPlan, ProductionMeta, SceneEntry, MotionBlueprint,
    MotionText, Animation
)
from schemas.sentence import SentenceMap


QURAN_API_BASE = "https://api.alquran.cloud/v1/ayah"

# Regexes that catch verse references in both Bengali numeric and Arabic forms.
_VERSE_RE_PATTERNS = [
    # Bengali: "সূরা আন-নাহল ১৬:৯৮" or "সূরা আল-বাকারা ২:১৫৯"
    re.compile(r"সূরা\s+[\w\-']+\s+(\d+)[:\s]+(\d+)"),
    # Arabic: "سورة البقرة 2:159" or "سورة البقرة:159"
    re.compile(r"سورة\s+[\w\-']+\s*(\d+)[:\s]+(\d+)"),
    # Generic fallback: X:Y when preceded by সূরা or سورة within 30 chars.
    re.compile(r"(?:সূরা|سورة)\s+(?:[\w\-']+\s+)?(\d+)[:\s]+(\d+)"),
]

_BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def _load_prompt(name: str) -> str:
    path = Path(__file__).parent.parent / "prompts" / f"{name}.txt"
    return path.read_text(encoding="utf-8")


def _detect_verse_refs(text: str) -> list[dict[str, int]]:
    """Scan text for surah:ayah references and return deduplicated list."""
    refs: list[dict[str, int]] = []
    for pattern in _VERSE_RE_PATTERNS:
        for m in pattern.finditer(text):
            surah = m.group(1).translate(_BENGALI_DIGITS)
            ayah = m.group(2).translate(_BENGALI_DIGITS)
            try:
                refs.append({"surah": int(surah), "ayah": int(ayah)})
            except ValueError:
                continue
    # Deduplicate while preserving order.
    seen = set()
    unique = []
    for r in refs:
        key = (r["surah"], r["ayah"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def fetch_arabic_ayah(surah: int, ayah: int) -> str | None:
    """Fetch exact Arabic text from api.alquran.cloud."""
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


def _format_verse_refs(refs: list[dict[str, int]]) -> str:
    if not refs:
        return "none"
    return ", ".join(f"{r['surah']}:{r['ayah']}" for r in refs)


def _build_previous_context(previous: SceneEntry | None) -> str:
    if previous is None:
        return "This is the first scene. No previous context."
    motion = previous.motion
    style = motion.style_summary if motion and hasattr(motion, "style_summary") else "unknown"
    return (
        f"Previous scene used modality '{previous.modality}' and style: {style}. "
        "Make the transition visually coherent."
    )


def _build_llm_plan(director_note: str, previous: SceneEntry | None,
                    sm: SentenceMap, node: FractalNode,
                    verse_refs: list[dict[str, int]]) -> dict[str, Any] | None:
    segment_text = sm.text_for_range(node.range.start_idx, node.range.end_idx)
    duration = node.duration_sec
    previous_context = _build_previous_context(previous)

    prompt = _load_prompt("modality_plan").format(
        director_note=director_note,
        previous_context=previous_context,
        start_idx=node.range.start_idx,
        end_idx=node.range.end_idx,
        duration_sec=duration,
        segment_text=segment_text,
        verse_refs=_format_verse_refs(verse_refs),
    )

    return llm.ask_json(prompt, temperature=0.4, max_tokens=1024)


def _normalize_plan(raw: dict[str, Any] | None, verse_refs: list[dict[str, int]],
                    segment_text: str) -> dict[str, Any]:
    """Validate and fill sensible defaults for a raw LLM plan."""
    if raw is None:
        raw = {}

    modality = raw.get("modality", "HTML_ONLY")
    if modality not in ("STATIC_IMAGE", "HTML_ONLY", "HYBRID_HTML"):
        modality = "HTML_ONLY"

    image_concept = raw.get("image_concept", "")
    style_summary = raw.get("style_summary", f"{modality} scene")

    texts: list[dict[str, Any]] = []
    for t in raw.get("text_overlay", []) or []:
        texts.append({
            "text": str(t.get("text", "")),
            "style": t.get("style", "body"),
            "delay_frames": int(t.get("delay_frames", 0)),
        })

    # If verse refs exist but Arabic isn't in text_overlay, prepend it.
    existing_arabic = any(t.get("style") == "arabic" for t in texts)
    if verse_refs and not existing_arabic:
        for ref in reversed(verse_refs):
            arabic = fetch_arabic_ayah(ref["surah"], ref["ayah"])
            if arabic:
                texts.insert(0, {
                    "text": arabic,
                    "style": "arabic",
                    "delay_frames": 0,
                })
                texts.insert(1, {
                    "text": f"({ref['surah']}:{ref['ayah']})",
                    "style": "translation",
                    "delay_frames": 30,
                })
                time.sleep(0.2)

    # Generate simple staggered animations if the LLM didn't provide any.
    animations: list[dict[str, Any]] = []
    raw_animations = raw.get("animations", []) or []
    if raw_animations:
        for a in raw_animations:
            animations.append({
                "target_index": int(a.get("target_index", 0)),
                "type": a.get("type", "fadeIn"),
                "start_frame_from_scene_start": int(a.get("start_frame_from_scene_start", 0)),
                "duration_frames": int(a.get("duration_frames", 30)),
            })
    else:
        for i, t in enumerate(texts):
            animations.append({
                "target_index": i,
                "type": "fadeIn",
                "start_frame_from_scene_start": t.get("delay_frames", i * 30),
                "duration_frames": 30,
            })

    return {
        "modality": modality,
        "image_concept": image_concept,
        "style_summary": style_summary,
        "texts": texts,
        "animations": animations,
    }


def _sec_to_frames(sec: float, fps: int) -> int:
    return int(sec * fps)


def run(project: str, *, skip_llm: bool = False) -> ProductionPlan:
    """Build the production plan for a project."""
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
    print(f"  📝 Planning {len(leaves)} scene(s)...")

    scenes: list[SceneEntry] = []
    previous: SceneEntry | None = None

    for scene_id, node in enumerate(leaves):
        segment_text = sm.text_for_range(node.range.start_idx, node.range.end_idx)
        verse_refs = _detect_verse_refs(segment_text)

        if skip_llm:
            raw_plan = {
                "modality": "HTML_ONLY",
                "text_overlay": [{"text": segment_text[:120], "style": "body", "delay_frames": 0}],
                "style_summary": "fallback text-only scene",
            }
        else:
            raw_plan = _build_llm_plan(tree.director_note, previous, sm, node, verse_refs)

        plan = _normalize_plan(raw_plan, verse_refs, segment_text)

        start_frame = _sec_to_frames(node.range.start_sec, fps)
        end_frame = _sec_to_frames(node.range.end_sec, fps)
        duration_frames = end_frame - start_frame

        base_image = None
        if plan["modality"] in ("STATIC_IMAGE", "HYBRID_HTML"):
            base_image = f"assets/scene_{scene_id}_base.png"

        motion = MotionBlueprint(
            template="KineticText" if plan["texts"] else "StaticScene",
            texts=[MotionText(**t) for t in plan["texts"]],
            animations=[Animation(**a) for a in plan["animations"]],
            background_css=None,
        )
        # Attach style_summary for transition context (not part of schema, but handy).
        object.__setattr__(motion, "style_summary", plan["style_summary"])

        scene = SceneEntry(
            id=scene_id,
            modality=plan["modality"],
            start_sec=node.range.start_sec,
            end_sec=node.range.end_sec,
            start_frame=start_frame,
            duration_frames=duration_frames,
            base_image=base_image,
            image_concept=plan["image_concept"] or None,
            motion=motion,
        )
        scenes.append(scene)
        previous = scene

    production = ProductionPlan(
        meta=ProductionMeta(
            fps=fps,
            resolution=resolution,
            audio_path=audio_path,
            total_duration_sec=total_duration,
        ),
        scenes=scenes,
        director_note=tree.director_note,
    )

    plan_path = proj / "production_plan.json"
    plan_path.write_text(
        json.dumps(production.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"  ✓ production_plan.json written ({len(scenes)} scene(s))")
    return production


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.phase2_plan <project_name>")
        sys.exit(1)
    run(sys.argv[1])
