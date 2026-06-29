"""pipeline/segment_planner.py — per-block focused content extraction → block_plans/block_N_plan.json

One LLM call per block. Each call receives:
  - The block's role, topic, dimensions (from design.json)
  - Its SRT slice (word-level timestamped lines), sliced directly with the
    start_idx/end_idx that planner.py already resolved — no text-quote
    matching happens here anymore
  - Its script.txt slice (same content, clean readable text — easier to read)

The LLM extracts every text element that belongs on screen for this block:
Arabic ayahs (character-perfect), Bengali translations, labels, references, etc.

v3: reads design.json (not plan.json) for block metadata, since grid layout,
role, and timing now live there. start_idx/end_idx (resolved by planner.py's
boundary call) are used directly to slice the SRT — this step no longer
re-derives boundaries from text quotes.

Outputs: projects/<name>/block_plans/block_N_plan.json  (one per block)
"""
import json
from pathlib import Path
from core import srt, llm, config


def _script_slice(script_text: str, topic: str, start_text: str, end_text: str) -> str:
    """Best-effort plain-text slice covering this block's content, using the
    first/last words of its SRT slice as anchors into script.txt. Falls back
    to the whole script for small scripts if anchors aren't found verbatim
    (e.g. minor TTS normalization differences)."""
    start_text = (start_text or "").strip()
    end_text   = (end_text or "").strip()

    if start_text and end_text and start_text in script_text and end_text in script_text:
        s_pos = script_text.index(start_text)
        e_pos = script_text.index(end_text)
        if e_pos >= s_pos:
            end_of_end = e_pos + len(end_text)
            for ch in ("।", "\n", "."):
                next_ch = script_text.find(ch, end_of_end)
                if 0 <= next_ch < end_of_end + 200:
                    end_of_end = next_ch + 1
                    break
            return script_text[s_pos:end_of_end].strip()

    return script_text


def run(project: str, block_id: int | None = None):
    cfg  = config.load()
    proj = config.project_dir(project)

    design_path = proj / "design.json"
    script_path = proj / "script.txt"
    srt_path    = proj / "script.srt"
    out_dir     = proj / "block_plans"
    out_dir.mkdir(exist_ok=True)

    if not design_path.exists():
        raise FileNotFoundError(f"design.json not found in {proj} — run design first.")
    if not script_path.exists():
        raise FileNotFoundError(f"script.txt not found in {proj}")
    if not srt_path.exists():
        raise FileNotFoundError(f"script.srt not found in {proj} — run tts first.")

    design      = json.loads(design_path.read_text(encoding="utf-8"))
    script_text = script_path.read_text(encoding="utf-8")
    segments    = srt.parse(srt_path)
    n           = len(segments)

    prompt_tpl = (Path(__file__).parent.parent / "prompts" / "segment_planner.txt").read_text(encoding="utf-8")
    model      = cfg["llm"]["model_segment"]

    blocks = design["blocks"]
    if block_id is not None:
        blocks = [b for b in blocks if b["id"] == block_id]

    success, failed = 0, 0

    for block in blocks:
        bid   = block["id"]
        role  = block.get("role", "verse_reveal")
        topic = block.get("topic", "")
        rect  = block.get("rect", {})
        bw    = rect.get("w", 0)
        bh    = rect.get("h", 0)

        s0 = block.get("start_idx") or 1
        s1 = block.get("end_idx") or n
        s0, s1 = max(1, min(n, s0)), max(1, min(n, s1))
        if s1 < s0:
            s0, s1 = s1, s0

        relevant  = segments[s0 - 1:s1]
        srt_slice = srt.as_timestamped(relevant, offset=block.get("camera_start", 0.0)) \
                    if relevant else "(no segments assigned)"

        start_text = relevant[0]["text"] if relevant else ""
        end_text   = relevant[-1]["text"] if relevant else ""
        script_slice = _script_slice(script_text, topic, start_text, end_text)

        out_path = out_dir / f"block_{bid}_plan.json"
        print(f"  📋 Block {bid} [{role}] ({len(relevant)} segments)...", end=" ", flush=True)

        prompt = (prompt_tpl
                  .replace("{block_id}",     str(bid))
                  .replace("{role}",         role)
                  .replace("{topic}",        topic)
                  .replace("{block_w}",      str(bw))
                  .replace("{block_h}",      str(bh))
                  .replace("{srt_slice}",    srt_slice)
                  .replace("{script_slice}", script_slice))

        result = llm.ask_json(prompt, model=model, temperature=0.1)
        if result is None:
            print("⚠ failed — writing empty block")
            result = {
                "block_id": bid,
                "role":     role,
                "elements": [],
                "sourced_from": "error",
            }
            failed += 1
        else:
            print("✓")
            success += 1

        out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    total = success + failed
    status = f"{success}/{total} succeeded" + (f", {failed} failed" if failed else "")
    print(f"  ✓ segment_plan done — {status}")
    print(f"    → block_plans/block_N_plan.json")
