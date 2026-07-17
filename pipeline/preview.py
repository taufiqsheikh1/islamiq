"""pipeline/preview.py — preview production plan with placeholder images.

Reads production_plan.json, generates mood-colored placeholder images (zero API
cost), copies everything into the Remotion render-engine, and launches
Remotion Studio for interactive timeline review.

No image generation credits are spent. Solid-color placeholders let you verify
timing, layouts, animations, transitions, and audio sync before committing to
real image generation.
"""
from __future__ import annotations
import json
import shutil
import subprocess
import sys
from pathlib import Path

from core import config


MOOD_COLORS: dict[str, tuple[int, int, int]] = {
    "warm":    (45, 30, 10),
    "amber":   (50, 35, 15),
    "gold":    (50, 40, 15),
    "golden":  (50, 40, 15),
    "blue":    (10, 15, 40),
    "cool":    (10, 18, 35),
    "dark":    (8, 8, 12),
    "shadow":  (8, 8, 12),
    "green":   (10, 30, 15),
    "forest":  (12, 28, 14),
    "nature":  (15, 30, 15),
    "serene":  (18, 25, 35),
    "peaceful":(20, 25, 30),
    "reverent":(25, 20, 30),
    "twilight":(15, 12, 35),
    "dawn":    (35, 25, 20),
    "sunset":  (40, 20, 10),
    "moonlight":(12, 15, 28),
    "cream":   (40, 35, 25),
    "ivory":   (42, 40, 30),
    "white":   (35, 35, 35),
    "silver":  (25, 28, 32),
    "purple":  (25, 10, 30),
    "violet":  (28, 12, 32),
    "rose":    (35, 15, 20),
    "earth":   (30, 20, 12),
    "desert":  (40, 30, 15),
    "ocean":   (8, 20, 35),
    "sky":     (15, 25, 45),
    "teal":    (8, 30, 28),
    "crimson": (35, 8, 12),
    "mahogany":(35, 15, 8),
}


def _extract_mood(concept: str) -> tuple[int, int, int]:
    """Extract a mood color from the image concept text."""
    if not concept:
        return (10, 12, 20)
    lower = concept.lower()
    for keyword, color in MOOD_COLORS.items():
        if keyword in lower:
            return color
    return (10, 12, 20)


def _generate_placeholder(concept: str, out_path: Path, color: tuple[int, int, int],
                          index: int) -> bool:
    """Generate a solid-color placeholder PNG with scene info."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGB", (1920, 1080), color=color)
        draw = ImageDraw.Draw(img)

        label = f"SCENE {index}"
        try:
            font_lg = ImageFont.truetype("/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 48)
        except Exception:
            font_lg = ImageFont.load_default()

        bbox = draw.textbbox((0, 0), label, font=font_lg)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(((1920 - tw) // 2, (1080 - th) // 2 - 30), label, fill=(255, 255, 255, 120), font=font_lg)

        snippet = concept[:100] + ("..." if len(concept) > 100 else "")
        try:
            font_sm = ImageFont.truetype("/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans.ttf", 20)
        except Exception:
            font_sm = ImageFont.load_default()

        lines = []
        words = snippet.split()
        line = ""
        for w in words:
            if len(line + " " + w) > 80:
                lines.append(line)
                line = w
            else:
                line = (line + " " + w).strip()
        if line:
            lines.append(line)

        y = 1080 // 2 + 40
        for line in lines[:3]:
            bbox = draw.textbbox((0, 0), line, font=font_sm)
            lw = bbox[2] - bbox[0]
            draw.text(((1920 - lw) // 2, y), line, fill=(180, 170, 150), font=font_sm)
            y += 28

        img.save(out_path, "PNG")
        return True
    except Exception as e:
        print(f"  [warn] Placeholder generation failed: {type(e).__name__}")
        return False


def run(project: str, *, studio: bool = True):
    """Generate placeholders and optionally launch Remotion Studio.

    Args:
        project: Project folder name inside projects/.
        studio: If True (default), launch Remotion Studio after preparation.
                Set False to just prepare files for manual review.
    """
    proj = config.project_dir(project)
    plan_path = proj / "production_plan.json"

    if not plan_path.exists():
        raise FileNotFoundError(
            f"production_plan.json not found in {proj}.\n"
            "The AI director must create this file first."
        )

    render_engine = Path(__file__).parent.parent / "render-engine"
    public_dir = render_engine / "public"
    public_dir.mkdir(parents=True, exist_ok=True)

    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    cfg = config.load()
    fps = cfg.get("framerate", 30)

    print(f"  [img]  Generating {len(plan.get('image_layers', []))} placeholder(s)...")

    for idx, img in enumerate(plan.get("image_layers", [])):
        concept = img.get("concept", "")
        mood_color = _extract_mood(concept)
        dst_name = f"scene_{img['id']}_base.png"
        dst_path = public_dir / dst_name

        ok = _generate_placeholder(concept, dst_path, mood_color, img["id"])
        if ok:
            img["path"] = dst_name
            r, g, b = mood_color
            print(f"    [OK] scene_{img['id']} -> {dst_name}  (rgb {r},{g},{b})")
        else:
            img["path"] = None
            print(f"    [FAIL] scene_{img['id']} — failed")

    audio_src = proj / "audio.mp3"
    audio_dst = public_dir / "audio.mp3"
    if audio_src.exists():
        shutil.copy2(audio_src, audio_dst)
        plan["meta"]["audio_path"] = "audio.mp3"
        print(f"  [audio] audio.mp3 -> public/")
    else:
        print(f"  [warn] audio.mp3 not found — video will have no audio in preview")

    plan_path_pub = public_dir / "production_plan.json"
    plan_path_pub.write_text(
        json.dumps(plan, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"  [plan] production_plan.json -> public/")

    props = {"plan": plan}
    props_path = public_dir / "props.json"
    props_path.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")

    print(f"\n  [OK] Preview files prepared in render-engine/public/")

    if not studio:
        print(f"  To preview manually, run Remotion Studio in render-engine/.")
        return

    remotion_cmd = render_engine / "node_modules" / ".bin" / "remotion.cmd"
    use_npx = not remotion_cmd.exists()

    print(f"\n  [studio] Launching Remotion Studio...")
    print(f"     Open the browser URL shown below to scrub the timeline.")
    print(f"     Text layouts, animations, timing, and audio sync are all live.")
    print(f"     (Images are mood-colored placeholders — real images come later.)")
    print()

    if use_npx:
        cmd = ["npx", "remotion", "studio", "src/Root.tsx",
               f"--props={props_path.resolve()}"]
    else:
        cmd = [str(remotion_cmd), "studio", "src/Root.tsx",
               f"--props={props_path.resolve()}"]

    try:
        subprocess.run(cmd, cwd=str(render_engine))
    except KeyboardInterrupt:
        print("\n  Remotion Studio stopped.")
    except FileNotFoundError:
        print("  [FAIL] Node.js / npx not found. Is Node.js 18+ installed?")
        print("  You can prepare files with: python run.py preview --project <name> --no-studio")
    except Exception as e:
        print(f"  [FAIL] Failed to launch Remotion Studio: {type(e).__name__}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--no-studio", action="store_true",
                        help="Prepare files only, do not launch Remotion Studio")
    args = parser.parse_args()
    run(args.project, studio=not args.no_studio)
