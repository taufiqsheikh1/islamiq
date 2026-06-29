"""pipeline/assembler.py — blocks/ + design.json → godslide.html + godslide_meta.json

v3: reads design.json (not plan.json) for canvas size, rect, camera timing —
layout and timing both now live there (layout moved to design.py; timing was
resolved by planner.py and carried through onto each design.json block).
"""
import json
from pathlib import Path
from core import config


SHARED_CSS = """
:root {
  --gold:       #C9A84C;
  --gold-light: #E8C97A;
  --gold-dim:   #7A5E28;
  --navy:       #0B0F1A;
  --navy-mid:   #111827;
  --navy-light: #1A2335;
  --white:      #F5F0E8;
  --white-dim:  #A89F8F;
}
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
html, body {
  overflow: hidden;
  background: var(--navy);
}
/* Islamic geometric pattern across the full slide */
body::before {
  content: '';
  position: fixed; inset: 0;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120'%3E%3Cpath d='M60 0 L80 20 L120 20 L100 40 L120 60 L100 80 L120 100 L80 100 L60 120 L40 100 L0 100 L20 80 L0 60 L20 40 L0 20 L40 20 Z' fill='none' stroke='%23C9A84C' stroke-width='0.4' opacity='0.07'/%3E%3Ccircle cx='60' cy='60' r='18' fill='none' stroke='%23C9A84C' stroke-width='0.4' opacity='0.05'/%3E%3C/pattern%3E%3C/svg%3E");
  pointer-events: none; z-index: 0;
}
.slide-grid {
  position: relative; z-index: 1;
}
.block {
  position: relative;
  overflow: hidden;
  border: 1px solid rgba(201,168,76,0.12);
}
/* corner ornaments on every block */
.block::before, .block::after {
  content: ''; position: absolute;
  width: 48px; height: 48px;
  border-color: rgba(201,168,76,0.3); border-style: solid;
  z-index: 10; pointer-events: none;
}
.block::before { top: 20px; left: 20px; border-width: 2px 0 0 2px; }
.block::after  { bottom: 20px; right: 20px; border-width: 0 2px 2px 0; }
"""

FONT_LINK = (
    "https://fonts.googleapis.com/css2?"
    "family=Amiri:ital,wght@0,400;0,700;1,400&"
    "family=Hind+Siliguri:wght@300;400;600;700&"
    "family=Cinzel:wght@400;600&"
    "display=swap"
)


def run(project: str):
    cfg  = config.load()
    proj = config.project_dir(project)

    design = json.loads((proj / "design.json").read_text(encoding="utf-8"))
    canvas = design["canvas"]
    total_w, total_h = canvas["width"], canvas["height"]

    # collect block divs
    block_divs = []
    for block in sorted(design["blocks"], key=lambda b: b["id"]):
        bid  = block["id"]
        rect = block["rect"]
        html_path = proj / "blocks" / f"block_{bid}.html"

        if html_path.exists():
            div = html_path.read_text(encoding="utf-8")
        else:
            print(f"  ⚠ block_{bid}.html missing — inserting placeholder")
            div = _placeholder_div(bid, block.get("role", ""), rect["w"], rect["h"])

        # inject absolute position from the bento-unit pixel rect computed by the planner
        left, top = rect["x"], rect["y"]
        bw, bh = rect["w"], rect["h"]
        block_divs.append(
            f'<div style="position:absolute;left:{left}px;top:{top}px;width:{bw}px;height:{bh}px;">\n'
            f'{div}\n</div>'
        )

    # build godslide.html
    html = f"""<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width={total_w}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="{FONT_LINK}" rel="stylesheet">
<style>
html, body {{ width: {total_w}px; height: {total_h}px; }}
.slide-grid {{ width: {total_w}px; height: {total_h}px; position: relative; }}
{SHARED_CSS}
</style>
</head>
<body>
<div class="slide-grid">
{''.join(block_divs)}
</div>
</body>
</html>
"""

    out_html = proj / "godslide.html"
    out_html.write_text(html, encoding="utf-8")
    print(f"  ✓ godslide.html ({total_w}×{total_h}px, {len(design['blocks'])} blocks)")

    # build camera path for renderer — uses pixel-space block centers directly
    center_x = total_w / 2
    center_y = total_h / 2
    camera = [{"start": 0.0, "center": [center_x, center_y], "zoom": 0.34, "ease": "cubic"}]
    for block in sorted(design["blocks"], key=lambda b: b["camera_start"]):
        rect = block["rect"]
        cx = rect["x"] + rect["w"] / 2
        cy = rect["y"] + rect["h"] / 2
        camera.append({
            "start":  block["camera_start"],
            "end":    block.get("camera_end", block["camera_start"]),
            "center": [cx, cy],
            "block_w": rect["w"],
            "zoom":   block.get("zoom", 1.0),
            "ease":   "cubic",
        })

    meta = {
        "project": project,
        "audio":   "audio.mp3",
        "godslide": "godslide.png",
        "duration": design["total_duration"],
        "canvas": canvas,
        "camera": camera,
    }
    meta_path = proj / "godslide_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  ✓ godslide_meta.json ({len(camera)} camera keyframes)")
    return meta


def _placeholder_div(block_id: int, role: str, w: int, h: int) -> str:
    return (
        f'<div class="block block-{block_id}" '
        f'style="width:{w}px;height:{h}px;display:flex;align-items:center;'
        f'justify-content:center;background:#0B0F1A;color:#C9A84C;'
        f'font-family:Cinzel,serif;font-size:32px;">'
        f'Block {block_id} — {role}</div>'
    )
