"""pipeline/designer.py — plan.json → design.json  (1 LLM call, whole canvas)

v3: The designer now owns grid layout AND image concepts, in addition to the
palette/overlay/animation decisions it always made. It sees every portion at
once, which is what lets it pack a coherent bento grid and a consistent visual
mood in a single pass — the same reason boundary resolution in planner.py also
looks at all portions together.

Image concepts here are short (one sentence) — the FULL cinematic image prompt
is written later, per-image, by pipeline/imager.py. That keeps "one job per
LLM call" intact: design decides WHAT a scene should feel like, imager turns
that feeling into a precise generation prompt right before calling the image
API (when prompts are freshest and can react to anything imager-specific).

After the LLM responds, pure Python:
  - validates/repacks the proposed unit_rect grid (skyline packer, same logic
    that used to live in planner.py — moved here because layout decisions
    moved here)
  - converts unit_rect → pixel rect
  - computes total canvas size

Rule: one job per LLM call. Design decisions (theme, layout, image concept,
overlay, animation) live here, not in plan, segment_plan, or code.
"""
import json
from pathlib import Path
from core import llm, config


def run(project: str):
    cfg   = config.load()
    bento = cfg["bento"]
    proj  = config.project_dir(project)

    plan_path = proj / "plan.json"
    out_path  = proj / "design.json"

    if not plan_path.exists():
        raise FileNotFoundError(f"plan.json not found in {proj} — run plan first.")

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    portions = plan["portions"]

    # Compact portion summary for the LLM — timing is included for context
    # only (e.g. to judge relative weight of a portion), not for layout math.
    portions_for_prompt = []
    for p in portions:
        portions_for_prompt.append({
            "id":       p["id"],
            "role":     p.get("role", "verse_reveal"),
            "topic":    p.get("topic", ""),
            "duration_s": round(p.get("camera_end", 0) - p.get("camera_start", 0), 1),
        })

    print(f"  🎨 Calling LLM for design pass ({cfg['llm']['model_design']})...")

    prompt_tpl = (Path(__file__).parent.parent / "prompts" / "designer.txt").read_text(encoding="utf-8")
    prompt = (prompt_tpl
              .replace("{title}",          plan.get("title", "Islamic Video"))
              .replace("{unit_cols}",      str(bento["unit_cols"]))
              .replace("{max_unit_rows}",  str(bento["max_unit_rows"]))
              .replace("{portions_json}",  json.dumps(portions_for_prompt, ensure_ascii=False, indent=2)))

    design = llm.ask_json(prompt, model=cfg["llm"]["model_design"], temperature=0.5)
    if design is None or "blocks" not in design:
        raise RuntimeError("Designer LLM returned no valid JSON.")

    design_map = {d["id"]: d for d in design["blocks"]}

    # Every portion must have a design entry — patch in a safe default if missing.
    for p in portions:
        if p["id"] not in design_map:
            print(f"  ⚠  Portion {p['id']} missing from designer output — using fallback layout")
            design_map[p["id"]] = {
                "id": p["id"],
                "unit_rect": {"col": 0, "row": 0, "col_span": bento["unit_cols"], "row_span": 2},
                "zoom": 1.0,
                "needs_image": False,
                "image_concept": "",
                "overlay": "deep-navy",
                "animation": "subtle-fade",
            }

    blocks = [design_map[p["id"]] for p in portions]  # script order

    _validate_and_place(blocks, bento["unit_cols"], bento["max_unit_rows"])
    canvas = _units_to_pixels(blocks, bento)

    # Carry portion identity + resolved timing onto each block so downstream
    # steps (segment_plan, coder, assembler) can read design.json alone.
    portion_map = {p["id"]: p for p in portions}
    for b in blocks:
        p = portion_map[b["id"]]
        b["role"]          = p.get("role", "verse_reveal")
        b["topic"]         = p.get("topic", "")
        b["start_idx"]     = p.get("start_idx")
        b["end_idx"]       = p.get("end_idx")
        b["camera_start"]  = p.get("camera_start")
        b["camera_end"]    = p.get("camera_end")

    design["blocks"] = blocks
    design["canvas"] = canvas
    design["total_duration"] = plan.get("total_duration")

    out_path.write_text(json.dumps(design, indent=2, ensure_ascii=False), encoding="utf-8")

    image_count = sum(1 for d in design["blocks"] if d.get("needs_image"))
    print(f"  ✓ design.json — theme: {design.get('theme', {}).get('palette', '?')}, "
          f"{canvas['width']}×{canvas['height']}px canvas, {image_count} image concept(s)")

    return design


# ---------------------------------------------------------------------------
# Layout helpers (moved here from planner.py — layout is now a design decision)
# ---------------------------------------------------------------------------

def _validate_and_place(blocks: list[dict], unit_cols: int, max_unit_rows: int):
    for b in blocks:
        ur = b.get("unit_rect", {})
        ur["col_span"] = min(max(1, int(ur.get("col_span", 1))), unit_cols)
        ur["row_span"] = max(1, int(ur.get("row_span", 1)))
        ur["col"]      = int(ur.get("col", 0))
        ur["row"]      = int(ur.get("row", 0))
        b["unit_rect"] = ur

    if not _layout_is_valid(blocks, unit_cols, max_unit_rows):
        print("  ⚠  LLM layout had overlaps/out-of-bounds — repacking with skyline packer")
        _skyline_pack(blocks, unit_cols)


def _layout_is_valid(blocks: list[dict], unit_cols: int, max_unit_rows: int) -> bool:
    occupied: set[tuple[int, int]] = set()
    for b in blocks:
        ur = b["unit_rect"]
        c0, r0 = ur["col"], ur["row"]
        c1, r1 = c0 + ur["col_span"], r0 + ur["row_span"]
        if c0 < 0 or r0 < 0 or c1 > unit_cols or r1 > max_unit_rows:
            return False
        for r in range(r0, r1):
            for c in range(c0, c1):
                if (r, c) in occupied:
                    return False
                occupied.add((r, c))
    return True


def _skyline_pack(blocks: list[dict], unit_cols: int):
    heights = [0] * unit_cols
    for b in sorted(blocks, key=lambda b: b.get("id", 0)):
        ur = b["unit_rect"]
        span_c, span_r = ur["col_span"], ur["row_span"]
        best_col, best_top = 0, None
        for c in range(0, unit_cols - span_c + 1):
            top = max(heights[c:c + span_c])
            if best_top is None or top < best_top:
                best_top, best_col = top, c
        ur["col"], ur["row"] = best_col, best_top
        for c in range(best_col, best_col + span_c):
            heights[c] = best_top + span_r


def _units_to_pixels(blocks: list[dict], bento: dict) -> dict:
    uw, uh    = bento["unit_w"], bento["unit_h"]
    unit_cols = bento["unit_cols"]
    unit_rows = 0
    for b in blocks:
        ur = b["unit_rect"]
        b["rect"] = {
            "x": ur["col"] * uw,
            "y": ur["row"] * uh,
            "w": ur["col_span"] * uw,
            "h": ur["row_span"] * uh,
        }
        unit_rows = max(unit_rows, ur["row"] + ur["row_span"])
    return {
        "width":     unit_cols * uw,
        "height":    unit_rows * uh,
        "unit_cols": unit_cols,
        "unit_rows": unit_rows,
        "unit_w":    uw,
        "unit_h":    uh,
    }
