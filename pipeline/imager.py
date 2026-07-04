"""pipeline/imager.py — slides.json → images/N.png

Two-step LLM pipeline:
  1. Text Decider — determines what text (Arabic refs, Bengali translations,
     key statements) should appear on each slide
  2. Scene Generator — generates a cinematic image prompt that renders the
     chosen text elements visually

Quranic verses are fetched from api.alquran.cloud for accurate Arabic text.
"""
import json
import re
import requests
from math import gcd
from pathlib import Path
from core import llm, config, image_gen, srt as srt_mod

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


# ── Step 1: Text Decider ───────────────────────────────────────────────────

def _build_verses_info(verses: list[dict]) -> str:
    if not verses:
        return "এই স্লাইডে কোনো কুরআনের আয়াতের রেফারেন্স নেই।"
    parts = [f"সূরা {v['surah']}, আয়াত {v['ayah']}" for v in verses]
    return "; ".join(parts)


def _decide_text(script_portion: str, topic: str, role: str,
                 verses: list[dict], cfg_llm: dict) -> list[dict] | None:
    prompt_tpl = (Path(__file__).parent.parent / "prompts"
                  / "imager_text.txt").read_text(encoding="utf-8")

    verses_info = _build_verses_info(verses)

    prompt = (prompt_tpl
              .replace("{topic}", topic)
              .replace("{role}", role)
              .replace("{script_portion}", script_portion)
              .replace("{verses_info}", verses_info))

    model = cfg_llm.get("model_design", cfg_llm["model_plan"])
    result = llm.ask_json(prompt, model=model, temperature=0.3, max_tokens=512)
    if result and isinstance(result, dict):
        return result.get("text_elements", [])
    return None


def _validate_text_elements(text_elements: list[dict] | None,
                             has_verses: bool) -> bool:
    if not text_elements or not isinstance(text_elements, list):
        return False

    types = set()
    for el in text_elements:
        t = str(el.get("type", ""))
        text = str(el.get("text", "")).strip()
        if not text or not t:
            return False
        types.add(t)

    has_bengali = bool({"bengali_translation", "bengali_key_statement"} & types)
    if not has_bengali:
        return False

    if has_verses:
        return types == {"reference", "bengali_translation"}
    else:
        return types == {"bengali_key_statement"}


def _format_text_elements_for_scene(text_elements: list[dict],
                                     arabic_verses_text: str) -> str:
    lines = []
    refs = []
    translations = []
    key_statements = []

    for el in text_elements:
        t = el.get("type", "")
        text = el.get("text", "")
        if t == "reference":
            refs.append(text)
        elif t == "bengali_translation":
            translations.append(text)
        elif t == "bengali_key_statement":
            key_statements.append(text)

    if refs:
        lines.append(f"Verse reference (render this Bangla label): {', '.join(refs)}")
    for t in translations:
        lines.append(f"Bengali meaning (render this Bangla text):\n{t}")
    for ks in key_statements:
        lines.append(f"Key message (render this Bangla text):\n{ks}")

    if arabic_verses_text:
        lines.append(f"\nArabic — reproduce these exact calligraphy characters:\n{arabic_verses_text}")

    return "\n\n".join(lines)


# ── Step 2: Scene Generator ─────────────────────────────────────────────────

def _expand_concept(slide: dict, text_elements_text: str,
                    aspect_ratio: str, cfg_llm: dict) -> str:
    prompt_tpl = (Path(__file__).parent.parent / "prompts"
                  / "imager_expand.txt").read_text(encoding="utf-8")

    prompt = (prompt_tpl
              .replace("{text_elements}", text_elements_text)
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

        print(f"  🎨 Slide {sid}: 2-step prompt "
              f"(SRT lines {start_idx}→{end_idx}, "
              f"{len(script_portion)} chars)...")

        # Step 1 — Text Decider
        verses = slide.get("verses", [])
        has_verses = bool(verses)

        text_elements = None
        for retry in range(3):
            text_elements = _decide_text(
                script_portion, str(slide.get("topic", "")),
                str(slide.get("role", "")), verses, cfg["llm"])
            if _validate_text_elements(text_elements, has_verses):
                break
            print(f"     ⚠ Text validation failed (attempt {retry+1})")

        if not _validate_text_elements(text_elements, has_verses):
            topic = str(slide.get("topic", ""))
            print(f"     ⚠ Text decider failed — using topic as key statement")
            text_elements = [{"type": "bengali_key_statement", "text": topic}]

        n_text = len(text_elements) if text_elements else 0
        print(f"     ✓ Text elements: {n_text}")

        # Fetch Arabic verses
        verse_refs = _normalize_planner_verses(verses)
        if not verse_refs:
            verse_refs = _detect_verses(script_portion)
        arabic_verses_text = ""
        if verse_refs:
            total_ayahs = sum(len(r["ayah_range"]) for r in verse_refs)
            print(f"     📖 {len(verse_refs)} verse reference(s) → {total_ayahs} ayah(s)")
            arabic_verses_text = _fetch_arabic_verses(verse_refs)
            if arabic_verses_text:
                print(f"     ✓ Fetched Arabic text ({len(arabic_verses_text)} chars)")
            else:
                print(f"     ⚠ Quran API failed — continuing without Arabic text")

        # Format text elements for step 2
        formatted_text = _format_text_elements_for_scene(
            text_elements, arabic_verses_text)

        # Step 2 — Scene Generator
        full_prompt = _expand_concept(slide, formatted_text,
                                       aspect_ratio, cfg["llm"])

        # Append raw Arabic text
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
