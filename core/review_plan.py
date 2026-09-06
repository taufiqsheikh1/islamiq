"""
core/review_plan.py — viewer-experience timeline analyzer.

Reads production_plan.json + sentence_map.json and outputs a second-by-second
timeline showing what the viewer sees and hears, so the AI director can
walk through the video and catch issues that aren't visible from a flat review.
"""
import json, re, sys, io
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

ROOT = Path(__file__).parent.parent


def timeline(project: str):
    proj = ROOT / "projects" / project
    plan = json.loads((proj / "production_plan.json").read_text(encoding="utf-8"))
    sm = json.loads((proj / "sentence_map.json").read_text(encoding="utf-8"))

    fps = plan["meta"]["fps"]
    images = plan["image_layers"]
    overlays = plan["overlay_blocks"]
    sentences = sm["sentences"]
    total_frames = int(sentences[-1]["end_sec"] * fps)

    # Precompute active overlays per frame
    active_ov = {}
    for ov in overlays:
        for f in range(ov["start_frame"], ov["start_frame"] + ov["duration_frames"]):
            if f not in active_ov:
                active_ov[f] = []
            active_ov[f].append(ov["id"])

    # Precompute active images per frame
    active_img = {}
    for img in images:
        for f in range(img["start_frame"], img["start_frame"] + img["duration_frames"]):
            active_img[f] = img["id"]

    # Precompute spoken sentence per frame
    spoken = {}
    for s in sentences:
        sf = round(s["start_sec"] * fps)
        ef = round(s["end_sec"] * fps)
        for f in range(sf, ef + 1):
            spoken[f] = {"idx": s["index"], "text": s["text"]}

    issues = []

    # Walk every second
    print(f"\n{'='*80}")
    print(f"VIEWER EXPERIENCE TIMELINE — {project}")
    print(f"Duration: {sentences[-1]['end_sec']:.1f}s, {len(sentences)} sentences, {len(images)} images, {len(overlays)} overlays")
    print(f"{'='*80}\n")

    last_img = None
    last_ov_ids = None
    last_sent_idx = None

    for sec in range(0, int(sentences[-1]["end_sec"]) + 1):
        f = sec * fps
        img_id = active_img.get(f)
        ov_ids = active_ov.get(f, [])
        s = spoken.get(f)

        if img_id is not None and s is not None:
            # Check for issues
            ov_info = []
            for oid in ov_ids:
                ov = overlays[oid]
                ov_info.append(f"#{oid} [{ov['layout']}]")
                # How long has this overlay been showing?
                elapsed = f - ov["start_frame"]
                if elapsed > 30 * fps and elapsed % fps == 0:
                    txt_preview = ov["texts"][0]["text"][:40] if ov["texts"] else "?"
                    issues.append(f"LONG HANG: overlay #{oid} [{ov['layout']}] '{txt_preview}' showing for {elapsed/fps:.0f}s (since {ov['start_sec']:.1f}s)")

            # Print transitions or every 5s
            changed = (img_id != last_img or ov_ids != last_ov_ids or (s and s["idx"] != last_sent_idx))
            if sec % 5 == 0 or changed:
                ov_str = ", ".join(ov_info) if ov_info else "(none)"
                img_str = f"img#{img_id}"
                sent_str = f"[{s['idx']:3d}] {s['text'][:70]}"
                marker = " ★" if changed else ""
                print(f"{sec:5.1f}s | {img_str:6s} | ov: {ov_str:50s} | {sent_str}{marker}")

            last_img = img_id
            last_ov_ids = ov_ids
            last_sent_idx = s["idx"] if s else last_sent_idx

    # Print issues summary
    if issues:
        print(f"\n{'='*80}")
        print(f"ISSUES DETECTED ({len(issues)}):")
        for i in issues:
            print(f"  ⚠ {i}")

    # Layout adjacency analysis
    print(f"\n{'='*80}")
    print("LAYOUT ADJACENCY CHECK:")
    adjacent_dynamic = 0
    for i in range(len(overlays) - 1):
        a, b = overlays[i], overlays[i + 1]
        if a["layout"] == b["layout"]:
            if a["layout"] == "dynamic":
                adjacent_dynamic += 1
            else:
                print(f"  SAME: #{a['id']}->#{b['id']} both {a['layout']} ({a['start_sec']:.1f}s-{a['end_sec']:.1f}s -> {b['start_sec']:.1f}s-{b['end_sec']:.1f}s)")
    if adjacent_dynamic > 0:
        print(f"  Dynamic layouts used in {adjacent_dynamic} consecutive pairs (OK — variety is per-visual-treatment, not per-name)")

    # Number check
    print(f"\n{'='*80}")
    print("NUMERAL CHECK (spelled-out numbers in overlay text):")
    spelled = ["এক", "দুই", "তিন", "চার", "পাঁচ", "ছয়", "সাত", "প্রথম", "দ্বিতীয়", "তৃতীয়", "চতুর্থ"]
    for ov in overlays:
        for t in ov["texts"]:
            for w in spelled:
                if f"{w}. " in t["text"] or f"{w} " in t["text"][:3]:
                    print(f"  #{ov['id']}: '{t['text'][:60]}...' contains '{w}' (use numeral)")

    # Duration check
    print(f"\n{'='*80}")
    print("DURATION CHECK:")
    for ov in overlays:
        dur = ov["duration_frames"] / fps
        if dur > 30:
            print(f"  LONG: #{ov['id']} [{ov['layout']}] at {ov['start_sec']:.1f}s-{ov['end_sec']:.1f}s ({dur:.1f}s)")

    # Stagger overflow check
    print(f"\n{'='*80}")
    print("STAGGER OVERFLOW CHECK:")
    for ov in overlays:
        item_timing = ov.get("item_timing")
        if item_timing and len(item_timing) > 1:
            # Progressive layout: compute from item_timing
            last_start = max(t["start_frame"] for t in item_timing)
            last_anim_f = last_start + 28
        elif ov["animations"]:
            last_anim_f = max(a["start_frame_from_scene_start"] + a["duration_frames"] for a in ov["animations"])
        else:
            continue

        if last_anim_f > ov["duration_frames"]:
            print(f"  OVERFLOW: #{ov['id']} — last animation ends at frame {last_anim_f} but block is {ov['duration_frames']}f ({last_anim_f - ov['duration_frames']}f overrun)")
        elif last_anim_f < ov["duration_frames"] * 0.3:
            idle = (ov["duration_frames"] - last_anim_f) / fps
            if idle > 10:
                print(f"  IDLE: #{ov['id']} — all visual activity ends at {last_anim_f/fps:.1f}s, then {idle:.1f}s of freeze — consider splitting")
        elif last_anim_f < ov["duration_frames"] * 0.5:
            idle = (ov["duration_frames"] - last_anim_f) / fps
            if idle > 15:
                print(f"  LOW: #{ov['id']} — last reveal at {last_anim_f/fps:.1f}s, {idle:.1f}s static thereafter")

    # ── SPEECH-SYNC ANALYSIS ──────────────────────────────────────────────
    print(f"\n{'='*80}")
    print("SPEECH-SYNC ANALYSIS:")
    sync_issues = 0

    # 1. Sentence coverage: any sentence with zero overlay coverage?
    covered_sentences = set()
    for ov in overlays:
        for s_idx in range(ov.get("sentence_start_idx", 0),
                           ov.get("sentence_end_idx", -1) + 1):
            covered_sentences.add(s_idx)
    gaps = []
    for s in sentences:
        if s["index"] not in covered_sentences:
            gaps.append(s["index"])
    if gaps:
        print(f"  ⚠ UNCOVERED SENTENCES ({len(gaps)}): {gaps}")
        print(f"     These sentences have NO overlay — dead air during speech.")
        sync_issues += len(gaps)

    # 2. Sync density: animated fraction of each block
    # With progressive reveals (item_timing), animation spans the entire duration
    low_density = []
    for ov in overlays:
        dur_s = ov["duration_frames"] / fps
        if dur_s == 0:
            continue
        layout = ov.get("layout", "")
        if layout in ("verse_card",):
            continue

        item_timing = ov.get("item_timing")
        if item_timing and len(item_timing) > 1:
            # Progressive reveal: last item activation + anim window covers end
            last_start = max(t["start_frame"] for t in item_timing)
            anim_end = last_start + 28  # ANIM_WINDOW
            density = (anim_end / ov["duration_frames"]) * 100 if ov["duration_frames"] > 0 else 100
            total_anim_f = anim_end
        else:
            total_anim_f = sum(a["duration_frames"] for a in ov.get("animations", []))
            density = (total_anim_f / ov["duration_frames"]) * 100 if ov["duration_frames"] > 0 else 100

        if density < 30 and dur_s > 10:
            low_density.append((ov["id"], density, dur_s, ov["layout"]))
    if low_density:
        print(f"  ⚠ LOW ACTIVITY DENSITY (<30% animated, >10s block):")
        for oid, d, dur, layout in low_density:
            print(f"     #{oid} [{layout}] — {d:.0f}% animated across {dur:.0f}s block — consider splitting or adding intermediate reveals")
        sync_issues += len(low_density)

    # 3. Overlapping overlays (collision)
    overlap_pairs = []
    for i in range(len(overlays)):
        for j in range(i + 1, len(overlays)):
            a, b = overlays[i], overlays[j]
            a_end = a["start_frame"] + a["duration_frames"]
            b_end = b["start_frame"] + b["duration_frames"]
            if a["start_frame"] < b_end and b["start_frame"] < a_end:
                overlap_sec = min(a_end, b_end) / fps - max(a["start_frame"], b["start_frame"]) / fps
                if overlap_sec > 0.5:
                    overlap_pairs.append((a["id"], b["id"], a["layout"], b["layout"], overlap_sec))
    if overlap_pairs:
        print(f"  ⚠ OVERLAPPING OVERLAYS ({len(overlap_pairs)} collisions):")
        for a_id, b_id, a_lay, b_lay, dur in overlap_pairs:
            print(f"     #{a_id} [{a_lay}] + #{b_id} [{b_lay}] overlap for {dur:.1f}s")
        sync_issues += len(overlap_pairs)

    # 4. Image-activity ratio: images with long stretches of no overlay changes
    stale_images = []
    for img in images:
        img_end = img["start_frame"] + img["duration_frames"]
        ov_changes_in_img = 0
        last_ov_set = None
        for f in range(img["start_frame"], img_end, fps):  # check per-second
            ovs = tuple(sorted(active_ov.get(f, [])))
            if ovs != last_ov_set and last_ov_set is not None:
                ov_changes_in_img += 1
            last_ov_set = ovs
        img_dur_s = img["duration_frames"] / fps
        if img_dur_s > 30 and ov_changes_in_img == 0:
            stale_images.append((img["id"], img_dur_s))
    if stale_images:
        print(f"  ⚠ STALE IMAGES (no overlay changes for full duration, >30s):")
        for iid, dur in stale_images:
            print(f"     img#{iid} — {dur:.0f}s with zero overlay transitions")
        sync_issues += len(stale_images)

    if sync_issues == 0:
        print("  ✓ All speech-visual sync checks passed.")

    # ── VERSE REFERENCE CHECK ──────────────────────────────────────────
    print(f"\n{'='*80}")
    print("VERSE REFERENCE CHECK:")
    NON_QURANIC_KEYWORDS = ["kalima", "shahada", "bismillah", "dua", "supplication"]
    missing_refs = 0
    for ov in overlays:
        if ov.get("layout") == "verse_card":
            has_arabic = any(t.get("style") == "arabic" for t in ov.get("texts", []))
            has_reference = any(t.get("style") == "reference" for t in ov.get("texts", []))
            summary_lower = ov.get("style_summary", "").lower()
            is_non_quranic = any(kw in summary_lower for kw in NON_QURANIC_KEYWORDS)
            if has_arabic and not has_reference and not is_non_quranic:
                missing_refs += 1
                summary = ov.get("style_summary", "")[:60]
                print(f"  ⚠ #{ov['id']} verse_card '{summary}' — missing reference text item")
    if missing_refs == 0:
        print("  ✓ All Quranic verse_card blocks include a reference.")
    else:
        print(f"  {missing_refs} verse_card block(s) missing references (Kalimas and supplications excluded).")

    # ── IMAGE RATE ──────────────────────────────────────────────────────
    print(f"\n{'='*80}")
    print("IMAGE RATE CHECK (target 3.0 ±0.5 pics/min):")
    if images:
        span = images[-1]["end_sec"] - images[0]["start_sec"]
        if span > 0:
            rate = len(images) * 60.0 / span
            in_range = 2.5 <= rate <= 3.5
            mark = "" if in_range else "  << OUT OF RANGE"
            print(f"  {len(images)} images over {span/60:.2f} min "
                  f"= {rate:.2f} pics/min{mark}")
            if not in_range:
                sync_issues += 1
            gaps = []
            for k in range(1, len(images)):
                gap = images[k]["start_sec"] - images[k - 1]["start_sec"]
                if gap > 45:
                    gaps.append(f"  GAP >45s before image #{images[k]['id']} "
                                f"({gap:.0f}s)")
            for g in gaps:
                print(g)
            sync_issues += len(gaps)
            shorts = [img["id"] for img in images
                      if (img["end_sec"] - img["start_sec"]) < 6]
            if shorts:
                print(f"  SHORT nodes <6s: {shorts} (consider merging)")
    else:
        print("  no image layers found")

    # ── PROMPT INTEGRITY ────────────────────────────────────────────────
    print(f"\n{'='*80}")
    print("IMAGE PROMPT INTEGRITY CHECK:")
    prompt_issues = check_prompt_integrity(plan)
    sync_issues += prompt_issues
    sync_issues += missing_refs

    print(f"\n{'='*80}")
    print(f"REVIEW COMPLETE — {sync_issues} sync issue(s) found")


# ── PROMPT INTEGRITY CHECK ──────────────────────────────────────────────

FORBIDDEN_WORDS = [
    "person", "people", "figure", "silhouette", "hand", "hands",
    "face", "crowd", "sajdah", "prostration",
    "calligraphy", "Arabic script", "Arabic words",
    "Arabic phrase", "calligraphic",
]


def _has_forbidden_word(text: str, pattern: str) -> int | None:
    """Return start index of forbidden word/phrase in text, or None."""
    lower = text.lower()
    if " " in pattern:
        # Multi-word phrase: simple substring match
        idx = lower.find(pattern)
        return idx if idx != -1 else None
    # Single word: word-boundary match to avoid false positives like "face" in "surface"
    m = re.search(r'\b' + re.escape(pattern) + r'\b', lower)
    return m.start() if m else None


def check_prompt_integrity(plan: dict) -> int:
    """Scan all image_prompt (concept) fields for forbidden words.

    Returns the number of violations found.
    """
    violations = 0
    for img in plan.get("image_layers", []):
        concept = img.get("concept", "")
        cid = img.get("id", "?")
        if not concept:
            continue
        for word in FORBIDDEN_WORDS:
            idx = _has_forbidden_word(concept, word)
            if idx is not None:
                start = max(0, idx - 20)
                end = min(len(concept), idx + len(word) + 20)
                snippet = concept[start:end]
                if start > 0:
                    snippet = "..." + snippet
                if end < len(concept):
                    snippet = snippet + "..."
                print(f"  ⚠ image#{cid}: contains '{word}' → \"{snippet}\"")
                violations += 1
                break  # one warning per image
    if violations == 0:
        print("  ✓ All prompts are clean (no forbidden words).")
    return violations


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m core.review_plan <project>")
        sys.exit(1)
    timeline(sys.argv[1])
