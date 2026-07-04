"""pipeline/imager.py — slides.json → images/N.png

For each slide, extracts the actual script portion via SRT word-search, provides
LLM with full video context (Bengali summary for long scripts), and asks the LLM
to generate a scene-specific image prompt. That prompt is then sent to the
configured image generator (Pollinations, Nano Banana, etc.).

Quranic verse references in the script portion are detected via regex and fetched
from api.alquran.cloud for accurate Arabic text before prompt generation.
"""
import json
import re
import requests
from math import gcd
from pathlib import Path
from core import llm, config, image_gen, srt as srt_mod

SUMMARY_THRESHOLD = 3000

# ── Bengali numeral conversion ─────────────────────────────────────────────

_BENGALI_NUMERALS = str.maketrans('০১২৩৪৫৬৭৮৯', '0123456789')

def _bengali_to_arabic_numeral(bn_str: str) -> str:
    return bn_str.translate(_BENGALI_NUMERALS)


def _aspect_ratio_str(w: int, h: int) -> str:
    d = gcd(w, h)
    return f"{w // d}:{h // d}"


# ── Quranic verse handling ─────────────────────────────────────────────────

def _detect_verses(text: str) -> list[dict]:
    """Fallback regex for digit-based verse references (e.g. 2:255, ২:২৫৫).
    Primary source is the 'verses' field in slides.json from the planner."""
    refs = []

    # Pattern 1: Arabic numerals e.g. "2:255", "2:255-260"
    for m in re.finditer(r'(?<!\d)(\d{1,3})\s*[:ঃ]\s*(\d{1,3})', text):
        surah = int(m.group(1))
        ayah_start = int(m.group(2))
        if surah < 1 or surah > 114:
            continue
        end_pos = m.end()
        range_m = re.match(r'\s*[-–—]\s*(\d{1,3})', text[end_pos:])
        if range_m:
            ayah_end = int(range_m.group(1))
            if ayah_end > ayah_start:
                refs.append({'surah': surah, 'ayah_range': list(range(ayah_start, ayah_end + 1))})
                continue
        refs.append({'surah': surah, 'ayah_range': [ayah_start]})

    # Pattern 2: Bengali numerals e.g. "২:২৫৫", "২:২৫৫-২৬০"
    for m in re.finditer(r'(?<![\u09E6-\u09EF])([\u09E6-\u09EF]{1,3})\s*[:ঃ]\s*([\u09E6-\u09EF]{1,3})', text):
        surah = int(_bengali_to_arabic_numeral(m.group(1)))
        ayah_start = int(_bengali_to_arabic_numeral(m.group(2)))
        if surah < 1 or surah > 114:
            continue
        end_pos = m.end()
        range_m = re.match(r'\s*[-–—]\s*([\u09E6-\u09EF]{1,3})', text[end_pos:])
        if range_m:
            ayah_end = int(_bengali_to_arabic_numeral(range_m.group(1)))
            if ayah_end > ayah_start:
                refs.append({'surah': surah, 'ayah_range': list(range(ayah_start, ayah_end + 1))})
                continue
        refs.append({'surah': surah, 'ayah_range': [ayah_start]})

    # Deduplicate
    seen = set()
    unique = []
    for ref in refs:
        key = (ref['surah'], tuple(ref['ayah_range']))
        if key not in seen:
            seen.add(key)
            unique.append(ref)
    return unique


def _normalize_planner_verses(verses: list[dict]) -> list[dict]:
    """Convert planner's verses format to ayah_range format for _fetch_arabic_verses.
    Input:  [{'surah': 2, 'ayah': 10}, {'surah': 2, 'ayah': 11}]
    Output: [{'surah': 2, 'ayah_range': [10, 11]}]"""
    groups: dict = {}
    for v in verses:
        surah = v.get('surah')
        ayah = v.get('ayah')
        if surah is None or ayah is None:
            continue
        groups.setdefault(surah, []).append(ayah)
    return [{'surah': s, 'ayah_range': sorted(set(a))}
            for s, a in groups.items()]


def _fetch_arabic_verses(verse_refs: list[dict]) -> str:
    """Fetch accurate Arabic text for detected verse references from api.alquran.cloud.
    Returns formatted text block for inclusion in the LLM prompt."""
    results = []
    for ref in verse_refs:
        surah = ref['surah']
        ayahs = ref['ayah_range']

        verse_texts = []
        for ayah in ayahs:
            try:
                url = f"https://api.alquran.cloud/v1/ayah/{surah}:{ayah}"
                r = requests.get(url, timeout=10)
                if r.status_code == 200:
                    data = r.json()
                    if data.get('code') == 200:
                        text = data['data']['text'].strip()
                        verse_texts.append(text)
            except Exception:
                continue

        if verse_texts:
            results.append(" ".join(verse_texts))

    return "\n\n".join(results)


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
    """Return cached Bangla summary for long scripts, generating one if needed.
    Returns None for short scripts (full text is used instead)."""
    if len(script_text) < SUMMARY_THRESHOLD:
        return None

    cache_path = proj / "_script_summary.txt"
    if cache_path.exists():
        return cache_path.read_text(encoding="utf-8").strip()

    prompt = (
        "\u098F\u0987 \u09AC\u09BE\u0982\u09B2\u09BE \u0987\u09B8\u09B2\u09BE\u09AE\u09BF\u0995 "
        "\u09B6\u09BF\u0995\u09CD\u09B7\u09BE\u09AE\u09C2\u09B2\u0995 \u09AD\u09BF\u09A1\u09BF\u0993 "
        "\u09B8\u094D\u0995\u09CD\u09B0\u09BF\u09AA\u09CD\u099F\u09C7\u09B0 \u098F\u0995\u099F\u09BF "
        "\u09B8\u09BE\u09B0\u09B8\u0982\u0995\u09CD\u09B7\u09C7\u09AA \u09A4\u09C8\u09B0\u09BF "
        "\u0995\u09B0\u09C1\u09A8\u0964\n"
        "\u09AA\u09CD\u09B0\u09A7\u09BE\u09A8 \u09AC\u09BF\u09B7\u09AF\u09BC, \u09AE\u09C2\u09B2 "
        "\u09AC\u09BE\u09B0\u09CD\u09A4\u09BE \u098F\u09AC\u0982 \u09AC\u09BF\u09AC\u09B0\u09A3\u09C7\u09B0 "
        "\u09A7\u09BE\u09B0\u09BE \u0985\u09A8\u09CD\u09A4\u09B0\u09CD\u09AD\u09C1\u0995\u09CD\u09A4 "
        "\u0995\u09B0\u09C1\u09A8\u0964\n"
        "\u09AC\u09BE\u0982\u09B2\u09BE\u09AF\u09BC \u09EC-\u09E7\u09E6\u099F\u09BF "
        "\u09AA\u09AF\u09BC\u09C7\u09A8\u09CD\u099F\u09C7 \u0989\u09A4\u09CD\u09A4\u09B0 "
        "\u09A6\u09BF\u09A8, \u09AA\u09CD\u09B0\u09A4\u09BF \u09AA\u09AF\u09BC\u09C7\u09A8\u09CD\u099F "
        "\u09E7-\u09E8 \u09AC\u09BE\u0995\u09CD\u09AF\u0964\n\n"
        f"\u09B8\u09CD\u0995\u09CD\u09B0\u09BF\u09AA\u09CD\u099F:\n{script_text}\n\n"
        "\u09B6\u09C1\u09A7\u09C1\u09AE\u09BE\u09A4\u09CD\u09B0 \u09AA\u09AF\u09BC\u09C7\u09A8\u09CD\u099F "
        "\u0986\u0995\u09BE\u09B0\u09C7 \u0989\u09A4\u09CD\u09A4\u09B0 \u09A6\u09BF\u09A8, "
        "\u0995\u09CB\u09A8\u09CB \u09AD\u09C2\u09AE\u09BF\u0995\u09BE \u099B\u09BE\u09A1\u09BC\u09BE\u0964"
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
                    arabic_verses_text: str, aspect_ratio: str, cfg_llm: dict) -> str:
    prompt_tpl = (Path(__file__).parent.parent / "prompts"
                  / "imager_expand.txt").read_text(encoding="utf-8")

    if not arabic_verses_text:
        arabic_verses_text = ("(\u098F\u0987 \u09B8\u09CD\u09B2\u09BE\u0987\u09A1\u09C7 "
                              "\u09B8\u09B0\u09BE\u09B8\u09B0\u09BF \u0995\u09CB\u09A8\u09CB \u0995\u09C1\u09B0\u0986\u09A8\u09C7\u09B0 "
                              "\u0986\u09AF\u09BC\u09BE\u09A4 \u0989\u09B2\u09CD\u09B2\u09C7\u0996 \u09A8\u09C7\u0987 \u0964 "
                              "\u09AC\u09BE\u09A7\u09CD\u09AF\u09A4\u09BE\u09AE\u09C2\u09B2\u0995: \u0986\u09AA\u09A8\u09BE\u0995\u09C7 "
                              "\u0985\u09AC\u09B6\u09CD\u09AF\u0987 TOPIC \u09A5\u09C7\u0995\u09C7 "
                              "\u098F\u0995\u099F\u09BF \u09B8\u0982\u0995\u09CD\u09B7\u09BF\u09AA\u09CD\u09A4, "
                              "\u09AA\u09CD\u09B0\u09AD\u09BE\u09AC\u09B6\u09BE\u09B2\u09C0 \u09AC\u09BE\u0982\u09B2\u09BE "
                              "\u09AE\u09C2\u09B2 \u09AC\u0995\u09CD\u09A4\u09AC\u09CD\u09AF \u09AC\u09BE \u09AA\u09CD\u09B0\u09B6\u09CD\u09A8 "
                              "\u09A4\u09C8\u09B0\u09BF \u0995\u09B0\u09C7 \u09A4\u09BE \u0987\u09AE\u09C7\u099C\u09C7\u09B0 \u09AD\u09BF\u09A4\u09B0\u09C7 "
                              "\u099F\u09C7\u0995\u09CD\u09B8\u099F \u09B9\u09BF\u09B8\u09C7\u09AC\u09C7 \u09A6\u09C7\u0996\u09BE\u09A4\u09C7 "
                              "\u09B9\u09AC\u09C7 (\u09AF\u09C7\u09AE\u09A8 \u09AA\u09BE\u09A5\u09B0\u09C7 \u0996\u09CB\u09A6\u09BE\u0987, "
                              "\u0986\u09B2\u09CB\u09B0 \u09AE\u09A7\u09CD\u09AF\u09C7 \u09AD\u09BE\u09B8\u09AE\u09BE\u09A8, "
                              "\u09AA\u09BE\u09B0\u09CD\u099A\u09AE\u09C7\u09A8\u09CD\u099F\u09C7 \u09B2\u09C7\u0996\u09BE\u0964) "
                              "\u09AC\u09BE\u0982\u09B2\u09BE \u099F\u09C7\u0995\u09CD\u09B8\u099F \u099B\u09BE\u09A1\u09BC\u09BE "
                              "\u0995\u09CB\u09A8\u09CB \u099B\u09AC\u09BF \u09A4\u09C8\u09B0\u09BF \u0995\u09B0\u09BE \u09AF\u09BE\u09AC\u09C7 \u09A8\u09BE\u0964 "
                              "\u098F\u099F\u09BF \u09AC\u09BE\u09A7\u09CD\u09AF\u09A4\u09BE\u09AE\u09C2\u09B2\u0995\u0964)")

    prompt = (prompt_tpl
              .replace("{full_context}", full_context)
              .replace("{script_portion}", script_portion)
              .replace("{arabic_verses}", arabic_verses_text)
              .replace("{aspect_ratio}", aspect_ratio)
              .replace("{role}", str(slide.get("role", "")))
              .replace("{topic}", str(slide.get("topic", "")))
              .replace("{image_concept}", str(slide.get("image_concept", ""))))

    model = cfg_llm.get("model_design", cfg_llm["model_plan"])
    expanded = llm.ask(prompt, model=model, temperature=0.6, max_tokens=1024)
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

    # Context for the LLM — Bangla summary for long scripts, full text for short ones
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
        out_path = images_dir / f"{sid}.png"
        if out_path.exists():
            print(f"  ✓ {sid}.png already exists — skipping")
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

        # Get Quranic verses — primary source: planner's 'verses' field
        verse_refs = _normalize_planner_verses(slide.get('verses', []))
        if not verse_refs:
            verse_refs = _detect_verses(script_portion)
        arabic_verses_text = ""
        if verse_refs:
            total_ayahs = sum(len(r['ayah_range']) for r in verse_refs)
            print(f"     📖 {len(verse_refs)} verse reference(s) → {total_ayahs} ayah(s)")
            arabic_verses_text = _fetch_arabic_verses(verse_refs)
            if arabic_verses_text:
                print(f"     ✓ Fetched Arabic text ({len(arabic_verses_text)} chars)")
            else:
                print(f"     ⚠ Quran API failed — continuing with script portion only")

        full_prompt = _expand_concept(slide, script_portion, full_context,
                                      arabic_verses_text, aspect_ratio, cfg["llm"])

        if arabic_verses_text:
            full_prompt += "\n\n\u0986\u09B0\u09AC\u09BF \u0986\u09AF\u09BC\u09BE\u09A4:\n" + arabic_verses_text

        if mode == "auto":
            print(f"  🖼  Generating {sid}.png via "
                  f"{img_cfg.get('provider', '?')}...")
            ok = image_gen.generate(full_prompt, out_path, aspect_ratio)
            if ok:
                print(f"  ✓ {sid}.png")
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
            lines.append(f"→ save as: images/{sid}.png\n")
        prompts_path.write_text("\n".join(lines), encoding="utf-8")
        print(f"  📝 {len(pending)} image prompt(s) written to images/prompts.txt")
