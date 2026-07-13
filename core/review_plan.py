"""
core/review_plan.py — viewer-experience timeline analyzer.

Reads production_plan.json + sentence_map.json and outputs a second-by-second
timeline showing what the viewer sees and hears, so the AI director can
walk through the video and catch issues that aren't visible from a flat review.
"""
import json, sys, io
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
    for i in range(len(overlays) - 1):
        a, b = overlays[i], overlays[i + 1]
        if a["layout"] == b["layout"]:
            print(f"  SAME: #{a['id']}→#{b['id']} both {a['layout']} ({a['start_sec']:.1f}s-{a['end_sec']:.1f}s → {b['start_sec']:.1f}s-{b['end_sec']:.1f}s)")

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
        if not ov["animations"]:
            continue
        last_anim_f = max(a["start_frame_from_scene_start"] + a["duration_frames"] for a in ov["animations"])
        if last_anim_f > ov["duration_frames"]:
            print(f"  OVERFLOW: #{ov['id']} — last animation ends at frame {last_anim_f} but block is {ov['duration_frames']}f ({last_anim_f - ov['duration_frames']}f overrun)")
        elif last_anim_f < ov["duration_frames"] * 0.2:
            # All animations complete in first 20% of block
            idle = (ov["duration_frames"] - last_anim_f) / fps
            if idle > 15:
                print(f"  IDLE: #{ov['id']} — all {len(ov['animations'])} animations done in {last_anim_f/fps:.1f}s, then {idle:.1f}s of static text")

    print(f"\n{'='*80}")
    print("REVIEW COMPLETE")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m core.review_plan <project>")
        sys.exit(1)
    timeline(sys.argv[1])
