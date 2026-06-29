"""pipeline/imager.py — generate background images for blocks that need them.

v3: design.json now only holds a short image CONCEPT per block (one sentence,
written by the art-director LLM in designer.py, with full canvas context).
This step expands each concept into a full 5-8 sentence cinematic prompt with
its OWN LLM call — one call per image block, made right before generation, so
the prompt can be specific to that block's exact shape/role without forcing
the whole-canvas design pass to write long prose for every block up front.

config.json → image_gen.mode:
  "auto"   — call the image API. On failure, fall back to manual prompt output.
  "manual" — skip the API, print prompts and save to images/prompts.txt.

Either way, blocks whose image already exists on disk are skipped (and their
concept is not re-expanded, to avoid burning an LLM call for nothing).
"""
import json
from math import gcd
from pathlib import Path
from core import image_gen, llm, config


def _expand_concept(concept: str, role: str, topic: str, model: str) -> str | None:
    prompt_tpl = (Path(__file__).parent.parent / "prompts" / "imager_expand.txt").read_text(encoding="utf-8")
    prompt = (prompt_tpl
              .replace("{role}",           role)
              .replace("{topic}",          topic)
              .replace("{image_concept}",  concept))
    raw = llm.ask(prompt, model=model, temperature=0.6, max_tokens=512)
    return raw.strip() if raw else None


def run(project: str, block_id: int | None = None):
    cfg         = config.load()
    proj        = config.project_dir(project)
    design_path = proj / "design.json"
    images_dir  = proj / "images"
    images_dir.mkdir(exist_ok=True)

    if not design_path.exists():
        raise FileNotFoundError(f"design.json not found in {proj} — run design first.")

    design = json.loads(design_path.read_text(encoding="utf-8"))
    mode   = cfg["image_gen"].get("mode", "manual")
    model  = cfg["llm"].get("model_design", cfg["llm"]["model_plan"])

    blocks = design["blocks"]
    if block_id is not None:
        blocks = [b for b in blocks if b["id"] == block_id]

    needs_image = [b for b in blocks if b.get("needs_image", False)]
    print(f"  🖼  {len(needs_image)} block(s) need images (mode: {mode})")

    pending = []  # blocks needing manual generation

    for block in needs_image:
        bid = block["id"]
        out = images_dir / f"block_{bid}.png"

        if out.exists():
            print(f"    ↳ Block {bid}: image exists, skipping")
            continue

        concept = (block.get("image_concept") or "").strip()
        role    = block.get("role", "")
        topic   = block.get("topic", "")

        if concept:
            print(f"    ↳ Block {bid}: expanding concept...", end=" ", flush=True)
            full_prompt_body = _expand_concept(concept, role, topic, model)
            if full_prompt_body:
                print("✓")
            else:
                print("⚠ expansion failed — using concept as-is")
                full_prompt_body = concept
        else:
            full_prompt_body = "Interior of a mosque at dusk, warm amber light, dark atmospheric. No text."
            print(f"    ↳ Block {bid}: no image_concept in design.json — using fallback")

        aspect_ratio = _aspect_ratio_str(block.get("rect", {}))
        full_prompt  = image_gen.build_full_prompt(full_prompt_body, aspect_ratio)

        if mode == "manual":
            pending.append({"filename": out.name, "aspect_ratio": aspect_ratio,
                            "prompt": full_prompt})
            continue

        print(f"    ↳ Block {bid}: generating image ({aspect_ratio or 'default'})...",
              end=" ", flush=True)
        ok = image_gen.generate(full_prompt_body, out, aspect_ratio=aspect_ratio)
        if ok:
            print("✓")
        else:
            pending.append({"filename": out.name, "aspect_ratio": aspect_ratio,
                            "prompt": full_prompt})
            print("⚠ API failed — added to manual list")

    prompts_path = images_dir / "prompts.txt"
    if pending:
        _print_prompts(pending)
        _write_prompts_file(images_dir, prompts_path, pending)
        print(f"\n  ⚠ {len(pending)} image(s) need manual generation — "
              f"prompts saved to images/prompts.txt")
    elif prompts_path.exists():
        prompts_path.unlink()

    print(f"  ✓ images done")


def _print_prompts(pending: list[dict]):
    print()
    for p in pending:
        print("=" * 70)
        print(f"FILE:          images/{p['filename']}")
        print(f"ASPECT RATIO:  {p['aspect_ratio'] or 'no specific requirement'}")
        print("PROMPT:")
        print(p["prompt"])
    print("=" * 70)


def _write_prompts_file(images_dir: Path, prompts_path: Path, pending: list[dict]):
    lines = [
        "IMAGE PROMPTS — generate each manually and save at the exact path shown,",
        "matching the aspect ratio. Then re-run `python run.py images --project <name>`",
        "— existing files are skipped, and this file is deleted once nothing's pending.",
        "",
    ]
    for p in pending:
        lines += [
            "=" * 70,
            f"FILE:          images/{p['filename']}",
            f"ASPECT RATIO:  {p['aspect_ratio'] or 'no specific requirement'}",
            "PROMPT:",
            p["prompt"],
            "",
        ]
    prompts_path.write_text("\n".join(lines), encoding="utf-8")


def _aspect_ratio_str(rect: dict) -> str | None:
    w, h = rect.get("w"), rect.get("h")
    if not w or not h:
        return None
    g = gcd(int(w), int(h))
    return f"{int(w)//g}:{int(h)//g}"
