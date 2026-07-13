"""
core/tree_plan.py — compile design.yaml → production_plan.json

Usage: python -m core.tree_plan <project>

OpenCode writes projects/<project>/design.yaml during planning.
This compiler reads that file and produces production_plan.json.
No hardcoded video data — all cognitive decisions live in design.yaml.
"""
import json, math, yaml
from pathlib import Path
from core import config
from core.plan_tools import load_sentence_map, sync_overlay_timings, normalise_paths

FPS = 30
FR = lambda s: round(s * FPS)

# ── Animation Presets ─────────────────────────────────────────────────────────

PRESETS = {
    "sacred_arabic":      {"type": "scaleIn", "dur_f": 35, "delay_f": 0,  "from_y": None},
    "sacred_translation": {"type": "fadeIn",  "dur_f": 30, "delay_f": 30, "from_y": None},
    "section_header":     {"type": "scaleIn", "dur_f": 30, "delay_f": 0,  "from_y": None},
    "body_fade":          {"type": "fadeIn",  "dur_f": 30, "delay_f": 0,  "from_y": None},
    "list_title":         {"type": "fadeIn",  "dur_f": 25, "delay_f": 0,  "from_y": None},
    "list_item":          {"type": "fadeIn",  "dur_f": 25, "delay_f": 0,  "from_y": None},
    "critique_item":      {"type": "slideUp", "dur_f": 20, "delay_f": 0,  "from_y": 30},
    "branching_item":     {"type": "slideUp", "dur_f": 25, "delay_f": 0,  "from_y": 20},
    "warning_header":     {"type": "scaleIn", "dur_f": 30, "delay_f": 0,  "from_y": None},
    "dua_body":           {"type": "fadeIn",  "dur_f": 35, "delay_f": 0,  "from_y": None},
}


def anim(preset_name, target_idx=0, delay_f=0):
    p = PRESETS[preset_name].copy()
    return {
        "target_index": target_idx,
        "type": p["type"],
        "start_frame_from_scene_start": delay_f,
        "duration_frames": p["dur_f"],
        "from_y": p["from_y"],
        "to_y": None,
    }


def text(txt, style="body", delay_f=0):
    return {"text": txt, "style": style, "delay_frames": delay_f}


def default_transition():
    return {"type": "fade", "frames": 15}


# ── Load Image Concepts ────────────────────────────────────────────────────────

def load_image_concepts() -> dict:
    """Load shared image concept library."""
    path = Path(__file__).parent / "image_concepts.yaml"
    if path.exists():
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {}


# ── Compile design.yaml → production_plan.json ─────────────────────────────────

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

    for branch in branches:
        bi = branch.get("image_id", len(image_layers))
        concept_key = branch["image"]
        concept_text = concepts.get(concept_key, concept_key)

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
            "path": f"assets/scene_{bi}_base.png",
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
            for i, tdata in enumerate(ov.get("texts", [])):
                text_str, style, preset = tdata[0], tdata[1], tdata[2]
                base_delay = ov.get("stagger", 0)
                d_f = base_delay + (i * ov.get("stagger_per_item", 25))
                texts_list.append(text(text_str, style, d_f))
                anims_list.append(anim(preset, target_idx=i, delay_f=d_f))

            overlay_blocks.append({
                "id": overlay_id,
                "start_frame": s_f,
                "duration_frames": e_f - s_f,
                "start_sec": round(ss, 3),
                "end_sec": round(ee, 3),
                "layout": ov["layout"],
                "texts": texts_list,
                "animations": anims_list,
                "background_css": None,
                "transition_in": default_transition(),
                "transition_out": default_transition(),
                "style_summary": ov.get("summary", ""),
                "sentence_start_idx": si,
                "sentence_end_idx": ei,
                "start_offset_sec": 0.0,
                "end_offset_sec": 0.0,
            })
            overlay_id += 1

    plan = {
        "meta": {
            "fps": FPS,
            "resolution": {"width": 1920, "height": 1080},
            "audio_path": "audio.mp3",
            "total_duration_sec": total_dur,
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
    print(f"Compiled design.yaml → production_plan.json")
    print(f"  {len(plan['image_layers'])} images, {len(plan['overlay_blocks'])} overlays")
    for ov in plan["overlay_blocks"]:
        print(f"  [{ov['id']:2d}] {ov['layout']:20s} "
              f"sents {ov['sentence_start_idx']:3d}-{ov['sentence_end_idx']:3d} | "
              f"{ov['start_sec']:.1f}s-{ov['end_sec']:.1f}s | "
              f"{ov['style_summary'][:60]}")
