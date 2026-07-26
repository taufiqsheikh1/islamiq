"""
core/tree_plan.py — compile design.yaml -> production_plan.json

Usage: python -m core.tree_plan <project>

OpenCode writes projects/<project>/design.yaml during planning.
This compiler reads that file and produces production_plan.json.
No hardcoded video data — all cognitive decisions live in design.yaml.
"""
import json, math, subprocess, yaml
from pathlib import Path
from core import config
from core.plan_tools import load_sentence_map, sync_overlay_timings, normalise_paths

FPS = 30
FR = lambda s: round(s * FPS)

# ── Animation Presets ─────────────────────────────────────────────────────────

PRESETS = {
    "sacred_arabic":      {"type": "scaleIn", "dur_f": 35, "delay_f": 0,  "from_y": None},
    "sacred_translation": {"type": "fadeIn",  "dur_f": 30, "delay_f": 30, "from_y": None},
    "sacred_reference":   {"type": "fadeIn",  "dur_f": 20, "delay_f": 0,  "from_y": None},
    "body_fade":          {"type": "fadeIn",  "dur_f": 30, "delay_f": 0,  "from_y": None},
}


def anim(preset_name, target_idx=0, delay_f=0):
    p = PRESETS.get(preset_name, {"type": "fadeIn", "dur_f": 30, "delay_f": 0, "from_y": None}).copy()
    return {
        "target_index": target_idx,
        "type": p["type"],
        "start_frame_from_scene_start": delay_f,
        "duration_frames": p["dur_f"],
        "from_y": p["from_y"],
        "to_y": None,
    }


def text(txt, style=None, delay_f=0):
    d = {"text": txt, "delay_frames": delay_f}
    if style:
        d["style"] = style
    return d


def default_transition():
    return {"type": "fade", "frames": 15}


# ── Load Image Concepts ────────────────────────────────────────────────────────

def load_image_concepts() -> dict:
    """Load shared image concept library."""
    path = Path(__file__).parent / "image_concepts.yaml"
    if path.exists():
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {}


# ── Brand (intro/outro) detection ──────────────────────────────────────────────

BRAND_DIR = Path(__file__).parent.parent / "brand"


def _probe_duration(path: Path) -> float:
    """Get video duration in seconds via ffprobe."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
             str(path)],
            capture_output=True, text=True, timeout=30,
        )
        return float(result.stdout.strip()) if result.stdout.strip() else 0.0
    except Exception:
        return 0.0


def get_brand_duration(name: str) -> float:
    path = BRAND_DIR / name
    return _probe_duration(path) if path.exists() else 0.0


PROGRESSIVE_LAYOUTS = {"dynamic"}


def _match_text_to_sentence(text_str: str, sentences: list, si: int, ei: int) -> tuple[int, float]:
    """Find the sentence that best matches a text item by content overlap,
    then find the best matching word within that sentence for sub-second precision.
    Returns (sentence_index, word_level_start_sec)."""
    # Normalize query: strip punctuation and Bengali digits, keep alpha+space
    q = "".join(ch for ch in text_str if ch.isalpha() or ch.isspace()).strip()
    q_words = set(q.split())
    if not q_words:
        s = sentences[si]
        w = s.get("words", [])
        return si, (w[0]["start_sec"] if w else s["start_sec"])

    best_idx = si
    best_score = -1

    for idx in range(si, ei + 1):
        s = sentences[idx]
        st = s["text"]
        s_words = set("".join(ch for ch in st if ch.isalpha() or ch.isspace()).split())
        overlap = len(q_words & s_words)
        # Bonus for prefix match
        prefix = text_str[:6].strip()
        if prefix and prefix in st:
            overlap += 3
        if overlap > best_score:
            best_score = overlap
            best_idx = idx

    best_s = sentences[best_idx]
    words = best_s.get("words", [])

    # ─── Word-level precision: find the first word with content overlap ───
    best_word_start = best_s["start_sec"]
    for w in words:
        wt = "".join(ch for ch in w["text"] if ch.isalpha() or ch.isspace()).strip()
        if wt and wt in q:
            best_word_start = w["start_sec"]
            break

    return best_idx, best_word_start


MIN_GAP_FRAMES = 15

def _compute_item_timing(texts_list, sentences, si, ei, overlay_start_frame):
    """Map each text item to its word-level start frame via content matching."""
    text_count = len(texts_list)
    if text_count <= 1:
        return None

    timing = []

    for i in range(text_count):
        text_str = texts_list[i]["text"]
        _, word_start = _match_text_to_sentence(text_str, sentences, si, ei)
        frame = FR(word_start) - overlay_start_frame

        # Enforce minimum gap from previous item to prevent duplicate/collided frames
        if timing:
            prev_frame = timing[-1]["start_frame"]
            if frame < prev_frame + MIN_GAP_FRAMES:
                frame = prev_frame + MIN_GAP_FRAMES

        timing.append({"text_index": i, "start_frame": max(0, frame)})

    return timing


# ── Compile design.yaml -> production_plan.json ─────────────────────────────────

def compile_design(project: str) -> dict:
    """
    Read projects/<project>/design.yaml and compile to a production_plan dict.
    Timings are resolved later by sync_overlay_timings().
    """
    proj = config.project_dir(project)
    design_path = proj / "design.yaml"

    if not design_path.exists():
        raise FileNotFoundError(
            f"{design_path} not found. OpenCode writes this file during planning."
        )

    design = yaml.safe_load(design_path.read_text(encoding="utf-8")) or {}
    branches = design.get("branches", [])

    # Merge image concepts: library defaults + per-project overrides
    concepts = load_image_concepts()
    concepts.update(design.get("image_concepts", {}))

    # Sentence map for duration
    sm = load_sentence_map(project)
    sentences = sm["sentences"]
    total_dur = sentences[-1]["end_sec"]

    director_note = design.get("meta", {}).get("director_note", "")

    image_layers = []
    overlay_blocks = []
    overlay_id = 0

    # Track image assignments: branch_id -> (scene_index, scene_path)
    image_assignments: dict = {}

    for branch in branches:
        branch_id = branch["id"]

        if "image_prompt" in branch:
            # New unique image — craft its own layer
            bi = len(image_layers)
            concept_text = str(branch["image_prompt"]).strip()
            scene_path = f"assets/scene_{bi}_base.png"
            image_assignments[branch_id] = (bi, scene_path)
        elif "image" in branch:
            # Share another branch's image
            ref_id = branch["image"]
            if ref_id not in image_assignments:
                raise ValueError(
                    f"Branch '{branch_id}' references image of '{ref_id}' "
                    f"but '{ref_id}' hasn't been assigned an image yet. "
                    f"Ensure referenced branches come first in design.yaml."
                )
            bi, scene_path = image_assignments[ref_id]
            concept_text = ""
        else:
            raise ValueError(
                f"Branch '{branch_id}' has neither 'image_prompt' nor 'image'. "
                f"Each branch must specify one."
            )

        si_branch, ei_branch = branch["sentence_range"]
        s_img = sentences[si_branch]["start_sec"]
        e_img = sentences[ei_branch]["end_sec"]
        sf_img = FR(s_img)
        ef_img = FR(e_img)

        image_layers.append({
            "id": bi,
            "start_frame": sf_img,
            "duration_frames": ef_img - sf_img,
            "start_sec": round(s_img, 3),
            "end_sec": round(e_img, 3),
            "concept": concept_text,
            "path": scene_path,
            "transition_in": default_transition(),
            "transition_out": default_transition(),
        })

        for ov in branch.get("overlays", []):
            si, ei = ov["sent"]
            ss = sentences[si]["start_sec"]
            ee = sentences[ei]["end_sec"]
            s_f = FR(ss)
            e_f = FR(ee)

            texts_list = []
            anims_list = []
            is_dynamic = ov.get("layout") == "dynamic"

            for i, tdata in enumerate(ov.get("texts", [])):
                if isinstance(tdata, dict):
                    t_obj = text(tdata["text"], None, tdata.get("delay_frames", 0))
                    if tdata.get("css"):
                        t_obj["css"] = tdata["css"]
                    if tdata.get("style"):
                        t_obj["style"] = tdata["style"]
                    texts_list.append(t_obj)

                    if is_dynamic:
                        anims_list.append(anim("body_fade", target_idx=i, delay_f=tdata.get("delay_frames", 0)))
                    else:
                        anims_list.append(anim("body_fade", target_idx=i, delay_f=tdata.get("delay_frames", 0)))
                else:
                    # Old tuple format: ["text", style, preset]
                    text_str, style, preset = tdata[0], tdata[1], tdata[2]
                    base_delay = ov.get("stagger", 0)
                    sip = ov.get("stagger_per_item", 25)
                    d_f = base_delay + (i * sip)
                    texts_list.append(text(text_str, style, d_f))
                    anims_list.append(anim(preset, target_idx=i, delay_f=d_f))

            text_count = len(texts_list)
            item_timing = _compute_item_timing(
                texts_list, sentences, si, ei, s_f
            ) if ov.get("layout") in PROGRESSIVE_LAYOUTS and text_count > 1 else None

            if item_timing:
                for it in item_timing:
                    idx = it["text_index"]
                    texts_list[idx]["delay_frames"] = it["start_frame"]
                    for a in anims_list:
                        if a["target_index"] == idx:
                            a["start_frame_from_scene_start"] = it["start_frame"]

            block_dur_f = e_f - s_f

            trans_in_frames = 15
            if block_dur_f < 90:
                trans_in_frames = 3
            elif block_dur_f < 180:
                trans_in_frames = 8

            for a in anims_list:
                max_anim = max(10, int(block_dur_f * 0.25))
                if a["duration_frames"] > max_anim:
                    a["duration_frames"] = max_anim

            container_css = ov.get("container_css") if is_dynamic else None

            overlay_blocks.append({
                "id": overlay_id,
                "start_frame": s_f,
                "duration_frames": block_dur_f,
                "start_sec": round(ss, 3),
                "end_sec": round(ee, 3),
                "layout": ov["layout"],
                "texts": texts_list,
                "animations": anims_list,
                "background_css": ov.get("background_css"),
                "container_css": container_css,
                "transition_in": {"type": "fade", "frames": trans_in_frames},
                "transition_out": {"type": "fade", "frames": trans_in_frames},
                "style_summary": ov.get("summary", ""),
                "sentence_start_idx": si,
                "sentence_end_idx": ei,
                "start_offset_sec": 0.0,
                "end_offset_sec": 0.0,
                "item_timing": item_timing,
            })
            overlay_id += 1

    intro_sec = get_brand_duration("intro.mp4")
    outro_sec = get_brand_duration("outro.mp4")

    plan = {
        "meta": {
            "fps": FPS,
            "resolution": {"width": 1920, "height": 1080},
            "audio_path": "audio.mp3",
            "total_duration_sec": total_dur,
            "intro_seconds": intro_sec,
            "outro_seconds": outro_sec,
        },
        "image_layers": image_layers,
        "overlay_blocks": overlay_blocks,
        "director_note": director_note,
    }

    plan = sync_overlay_timings(plan, sm)
    plan = normalise_paths(plan)
    return plan


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m core.tree_plan <project>")
        sys.exit(1)

    project = sys.argv[1]
    proj = config.project_dir(project)

    plan = compile_design(project)

    out = proj / "production_plan.json"
    out.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Compiled design.yaml -> production_plan.json")
    if plan["meta"]["intro_seconds"] or plan["meta"]["outro_seconds"]:
        print(f"  brand: {plan['meta']['intro_seconds']:.1f}s intro + {plan['meta']['outro_seconds']:.1f}s outro")
    print(f"  {len(plan['image_layers'])} images, {len(plan['overlay_blocks'])} overlays")
    for ov in plan["overlay_blocks"]:
        print(f"  [{ov['id']:2d}] {ov['layout']:20s} "
              f"sents {ov['sentence_start_idx']:3d}-{ov['sentence_end_idx']:3d} | "
              f"{ov['start_sec']:.1f}s-{ov['end_sec']:.1f}s | "
              f"{ov['style_summary'][:60]}")
