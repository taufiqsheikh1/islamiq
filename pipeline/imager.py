"""pipeline/imager.py — slides.json image concepts → images/slide_N.png

One LLM call per slide to expand its one-sentence concept into a full cinematic
prompt, then calls Nano Banana (or falls back to manual prompts.txt).
"""

import json
from math import gcd
from pathlib import Path
from core import llm, config, image_gen


def _aspect_ratio_str(w: int, h: int) -> str:
    d = gcd(w, h)
    return f"{w // d}:{h // d}"


def _expand_concept(concept: str, cfg_llm: dict) -> str:
    prompt_tpl = (Path(__file__).parent.parent / "prompts" / "imager_expand.txt").read_text(encoding="utf-8")
    prompt = prompt_tpl.replace("{concept}", concept)

    model = cfg_llm.get("model_design", cfg_llm["model_plan"])
    expanded = llm.ask(prompt, model=model, temperature=0.6, max_tokens=512)
    if expanded:
        return expanded.strip()
    return concept


def run(project: str, slide_id: int | None = None):
    cfg = config.load()
    proj = config.project_dir(project)

    slides_path = proj / "slides.json"
    if not slides_path.exists():
        raise FileNotFoundError(f"slides.json not found in {proj} — run plan first.")

    slides_data = json.loads(slides_path.read_text(encoding="utf-8"))
    slides = slides_data["slides"]

    img_cfg = cfg["image_gen"]
    out_w, out_h = cfg["resolution"]["width"], cfg["resolution"]["height"]
    aspect_ratio = _aspect_ratio_str(out_w, out_h)

    images_dir = proj / "images"
    images_dir.mkdir(exist_ok=True)

    target = []
    for s in slides:
        sid = s["id"]
        if slide_id is not None and sid != slide_id:
            continue
        concept = s.get("image_concept", "").strip()
        if not concept:
            print(f"  ⚠ Slide {sid}: no image_concept — skipping")
            continue
        out_path = images_dir / f"slide_{sid}.png"
        if out_path.exists():
            print(f"  ✓ slide_{sid}.png already exists — skipping")
            continue
        target.append((sid, concept, out_path))

    if not target:
        print("  ✓ all slides already have images")
        return

    mode = img_cfg.get("mode", "manual")
    pending = []

    for sid, concept, out_path in target:
        print(f"  🎨 Slide {sid}: expanding concept → prompt...")
        full_prompt = _expand_concept(concept, cfg["llm"])

        if mode == "auto":
            print(f"  🖼  Generating slide_{sid}.png via Nano Banana...")
            ok = image_gen.generate(full_prompt, out_path, aspect_ratio)
            if ok:
                print(f"  ✓ slide_{sid}.png")
            else:
                pending.append((sid, full_prompt, out_path))
        else:
            pending.append((sid, full_prompt, out_path))

    if pending:
        prompts_path = images_dir / "prompts.txt"
        lines = []
        for sid, prompt, out_path in pending:
            lines.append(f"--- Slide {sid} ({aspect_ratio}) ---")
            lines.append(prompt)
            lines.append(f"→ save as: images/slide_{sid}.png\n")
        prompts_path.write_text("\n".join(lines), encoding="utf-8")
        print(f"  📝 {len(pending)} image prompt(s) written to images/prompts.txt")
