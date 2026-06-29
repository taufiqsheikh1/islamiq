"""pipeline/coder.py — block_N_plan.json + design.json → blocks/block_N.html

v3: The coder receives a complete spec and only codes.
  - Content comes from block_plans/block_N_plan.json (written by segment_planner)
  - Layout + design spec (rect, overlay, animation, image path) all come from
    design.json — layout now lives there too (it moved from plan.json)
  - The LLM does not choose content, images, or layout — only renders what it's given.
"""
import json
import re
from pathlib import Path
from core import llm, config


def run(project: str, block_id: int | None = None):
    cfg  = config.load()
    proj = config.project_dir(project)

    design_path     = proj / "design.json"
    block_plans_dir = proj / "block_plans"

    if not design_path.exists():
        raise FileNotFoundError(f"design.json not found in {proj} — run design first.")
    if not block_plans_dir.exists():
        raise FileNotFoundError(
            f"block_plans/ not found in {proj} — run segment_plan first."
        )

    design = json.loads(design_path.read_text(encoding="utf-8"))

    theme     = design.get("theme", {})
    palette   = theme.get("palette", "navy-gold")
    animation = theme.get("animation", "subtle-fade")

    prompt_tpl = (Path(__file__).parent.parent / "prompts" / "coder.txt").read_text(encoding="utf-8")
    model      = cfg["llm"]["model_code"]

    blocks = design["blocks"]
    if block_id is not None:
        blocks = [b for b in blocks if b["id"] == block_id]

    (proj / "blocks").mkdir(exist_ok=True)

    for block in blocks:
        bid    = block["id"]
        role   = block.get("role", "")
        brief  = block.get("topic", "")
        rect   = block["rect"]
        bw, bh = rect["w"], rect["h"]

        out_path      = proj / "blocks" / f"block_{bid}.html"
        plan_path_blk = block_plans_dir / f"block_{bid}_plan.json"

        # Load per-block content plan
        if plan_path_blk.exists():
            content_block = json.loads(plan_path_blk.read_text(encoding="utf-8"))
        else:
            print(f"  ⚠  block_plans/block_{bid}_plan.json not found — using empty block")
            content_block = {"block_id": bid, "role": role, "elements": []}

        content_json = json.dumps(content_block, ensure_ascii=False, indent=2)

        overlay_type = block.get("overlay", "deep-navy")
        anim_hint    = block.get("animation", animation)

        # Image path (relative to godslide.html which lives in proj/)
        img_path = proj / "images" / f"block_{bid}.png"
        if img_path.exists():
            image_line = f"Background image: images/block_{bid}.png"
        else:
            image_line = "No background image — use a dark gradient or solid color."

        prompt = (prompt_tpl
                  .replace("{block_id}",     str(bid))
                  .replace("{role}",         role)
                  .replace("{brief}",        brief)
                  .replace("{block_w}",      str(bw))
                  .replace("{block_h}",      str(bh))
                  .replace("{content_json}", content_json)
                  .replace("{image_line}",   image_line)
                  .replace("{overlay_type}", overlay_type)
                  .replace("{anim_hint}",    anim_hint))

        print(f"  🎨 Block {bid} [{role}]...", end=" ", flush=True)
        raw = llm.ask(prompt, model=model, temperature=0.7, max_tokens=4096)

        if raw is None:
            print("⚠ failed")
            continue

        div_html = _extract_div(raw)
        out_path.write_text(div_html, encoding="utf-8")
        print(f"✓ → blocks/block_{bid}.html")

    print(f"  ✓ coding done")


def _extract_div(raw: str) -> str:
    """Pull the <div ...>...</div> from LLM output, strip any markdown."""
    cleaned = re.sub(r"^```(?:html)?\s*|\s*```$", "", raw.strip(), flags=re.MULTILINE)

    m = re.search(r'(<div[^>]*class="block[^"]*".*</div>)', cleaned, re.DOTALL)
    if m:
        return m.group(1).strip()

    if cleaned.lstrip().startswith("<div"):
        return cleaned.strip()

    return f"<!-- coder: could not extract div -->\n{cleaned}"
