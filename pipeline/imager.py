"""pipeline/imager.py — slides.json → images/slide_N.png

For each slide, extracts the actual script portion via SRT word-search, provides
LLM with full video context (summary for long scripts), and asks the LLM to
generate a scene-specific image prompt. That prompt is then sent to the
configured image generator (Pollinations, Nano Banana, etc.).
"""
import json
from math import gcd
from pathlib import Path
from core import llm, config, image_gen, srt as srt_mod

SUMMARY_THRESHOLD = 3000


def _aspect_ratio_str(w: int, h: int) -> str:
    d = gcd(w, h)
    return f"{w // d}:{h // d}"


# ── script extraction via SRT word-search ──────────────────────────────────

def _extract_script_portion(script_text: str, segments: list[dict],
                             start_idx: int, end_idx: int) -> str:
    """Use first 3 words / last 3 words from SRT segments as anchors to
    locate and extract the clean script portion from script.txt."""
    first_text = segments[start_idx - 1]["text"].strip()
    last_text = segments[end_idx - 1]["text"].strip()

    first_words = " ".join(first_text.split()[:3])
    last_words = " ".join(last_text.split()[-3:])

    start_pos = script_text.find(first_words)
    if start_pos == -1:
        return " ".join(s["text"] for s in segments[start_idx - 1:end_idx])

    end_pos = script_text.find(last_words, start_pos)
    if end_pos == -1:
        return " ".join(s["text"] for s in segments[start_idx - 1:end_idx])

    end_pos += len(last_words)
    return script_text[start_pos:end_pos].strip()


# ── cached script summary ──────────────────────────────────────────────────

def _get_or_create_summary(script_text: str, proj: Path,
                           cfg_llm: dict) -> str | None:
    """Return cached summary for long scripts, generating one if needed.
    Returns None for short scripts (full text is used instead)."""
    if len(script_text) < SUMMARY_THRESHOLD:
        return None

    cache_path = proj / "_script_summary.txt"
    if cache_path.exists():
        return cache_path.read_text(encoding="utf-8").strip()

    prompt = (
        "Summarise this Bengali Islamic educational video script.\n"
        "Cover: main topics, key messages, and narrative arc.\n"
        "Write 6-10 bullet points, 1-2 sentences each.\n\n"
        f"SCRIPT:\n{script_text}\n\n"
        "Output bullet points only, no preamble."
    )

    model = cfg_llm.get("model_design", cfg_llm["model_plan"])
    result = llm.ask(prompt, model=model, temperature=0.3, max_tokens=1024)
    if result:
        summary_text = result.strip()
        cache_path.write_text(summary_text, encoding="utf-8")
        return summary_text
    return None


# ── LLM image-prompt expansion ─────────────────────────────────────────────

def _expand_concept(slide: dict, script_portion: str, full_context: str,
                    cfg_llm: dict) -> str:
    prompt_tpl = (Path(__file__).parent.parent / "prompts"
                  / "imager_expand.txt").read_text(encoding="utf-8")
    prompt = (prompt_tpl
              .replace("{full_context}", full_context)
              .replace("{script_portion}", script_portion)
              .replace("{role}", str(slide.get("role", "")))
              .replace("{topic}", str(slide.get("topic", "")))
              .replace("{image_concept}", str(slide.get("image_concept", ""))))

    model = cfg_llm.get("model_design", cfg_llm["model_plan"])
    expanded = llm.ask(prompt, model=model, temperature=0.6, max_tokens=512)
    if expanded:
        return expanded.strip()
    return slide.get("image_concept", "")


# ── main ───────────────────────────────────────────────────────────────────

def run(project: str, slide_id: int | None = None):
    cfg = config.load()
    proj = config.project_dir(project)

    slides_path = proj / "slides.json"
    script_path = proj / "script.txt"
    srt_path = proj / "script.srt"

    if not slides_path.exists():
        raise FileNotFoundError(f"slides.json not found in {proj} — run plan first.")
    if not script_path.exists():
        raise FileNotFoundError(f"script.txt not found in {proj}.")
    if not srt_path.exists():
        raise FileNotFoundError(f"script.srt not found in {proj}.")

    slides_data = json.loads(slides_path.read_text(encoding="utf-8"))
    slides = slides_data["slides"]
    script_text = script_path.read_text(encoding="utf-8").strip()
    segments = srt_mod.parse(srt_path.read_text(encoding="utf-8"))

    if not segments:
        raise RuntimeError("script.srt is empty.")

    img_cfg = cfg["image_gen"]
    out_w, out_h = cfg["resolution"]["width"], cfg["resolution"]["height"]
    aspect_ratio = _aspect_ratio_str(out_w, out_h)

    print(f"  📖 Script: {len(script_text)} chars, {len(segments)} SRT segments, "
          f"{len(slides)} slides")

    # Context for the LLM — summary for long scripts, full text for short ones
    summary = _get_or_create_summary(script_text, proj, cfg["llm"])
    full_context = summary or script_text
    ctx_label = "summary" if summary else "full script"
    print(f"  📋 Context: {ctx_label} ({len(full_context)} chars)")

    images_dir = proj / "images"
    images_dir.mkdir(exist_ok=True)

    target = []
    for s in slides:
        sid = s["id"]
        if slide_id is not None and sid != slide_id:
            continue
        out_path = images_dir / f"slide_{sid}.png"
        if out_path.exists():
            print(f"  ✓ slide_{sid}.png already exists — skipping")
            continue
        target.append((sid, s, out_path))

    if not target:
        print("  ✓ all slides already have images")
        return

    mode = img_cfg.get("mode", "manual")
    pending = []

    for sid, slide, out_path in target:
        start_idx = slide.get("start_idx", 1)
        end_idx = slide.get("end_idx", len(segments))

        script_portion = _extract_script_portion(
            script_text, segments, start_idx, end_idx)

        print(f"  🎨 Slide {sid}: extracting prompt from script "
              f"(SRT lines {start_idx}→{end_idx}, "
              f"{len(script_portion)} chars)...")

        full_prompt = _expand_concept(slide, script_portion, full_context,
                                      cfg["llm"])

        if mode == "auto":
            print(f"  🖼  Generating slide_{sid}.png via "
                  f"{img_cfg.get('provider', '?')}...")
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
