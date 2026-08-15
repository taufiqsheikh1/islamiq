"""pipeline/phase4_render.py — Phase 4: Render (Remotion subprocess).

Input:  projects/<name>/production_plan.json + assets/
Output: projects/<name>/output.mp4
"""
from __future__ import annotations
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from core import config

ROOT = Path(__file__).parent.parent
BRAND_DIR = ROOT / "brand"


def _transcode_brand(src: Path, cache_dir: Path, fps: int, width: int, height: int) -> Path:
    """Transcode brand video to match main video specs, cache for reuse."""
    dst = cache_dir / f"{src.stem}_{width}x{height}_{fps}fps.mp4"
    if dst.exists():
        return dst
    print(f"  [brand] Transcoding {src.name} to {width}x{height} @ {fps}fps...")
    subprocess.run(
        ["ffmpeg",
         "-i", str(src),
         "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}",
         "-c:v", "libx264", "-preset", "fast", "-crf", "20",
         "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k",
         "-y", str(dst)],
        check=True, capture_output=True,
    )
    print(f"  [brand] Cached: {dst.name}")
    return dst


def _post_process(output_path: Path, project_dir: Path, plan: dict) -> None:
    """Post-process Remotion output: mix BGM + stitch brand intro/outro in one FFmpeg pass."""
    bgm_path = project_dir / "bgm.mp3"
    has_bgm = bgm_path.exists()

    intro = BRAND_DIR / "intro.mp4"
    outro = BRAND_DIR / "outro.mp4"
    has_intro = intro.exists()
    has_outro = outro.exists()

    if not has_bgm and not has_intro and not has_outro:
        return

    bgm_volume = config.load().get("render", {}).get("bgm_volume", 0.2)
    fps = plan.get("meta", {}).get("fps", 30)
    res = plan.get("meta", {}).get("resolution", {})
    width = res.get("width", 1920)
    height = res.get("height", 1080)
    cache_dir = BRAND_DIR / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    final = output_path.with_suffix(".final.mp4")

    if has_intro or has_outro:
        intro_fixed = _transcode_brand(intro, cache_dir, fps, width, height) if has_intro else None
        outro_fixed = _transcode_brand(outro, cache_dir, fps, width, height) if has_outro else None

    cmd = ["ffmpeg"]

    if has_intro:
        cmd.extend(["-i", str(intro_fixed)])
    cmd.extend(["-i", str(output_path)])
    if has_outro:
        cmd.extend(["-i", str(outro_fixed)])
    if has_bgm and not has_intro and not has_outro:
        cmd.extend(["-i", str(bgm_path)])

    # Build filter_complex based on which features are active
    if has_bgm and (has_intro or has_outro):
        n = sum([has_intro, True, has_outro])
        si = 0
        if has_intro:
            si += 1
        main_a_idx = si
        si += 1
        if has_outro:
            si += 1
        bgm_in = si

        cmd.extend(["-i", str(bgm_path)])
        concat_parts = []
        for i in range(n):
            if i == main_a_idx:
                concat_parts.append(f"[{i}:v][a_mixed]")
            else:
                concat_parts.append(f"[{i}:v][{i}:a]")
        cmd.extend([
            "-filter_complex",
            f"[{main_a_idx}:a][{bgm_in}:a]amix=inputs=2:duration=first:weights=1 {bgm_volume}[a_mixed];"
            + "".join(concat_parts)
            + f"concat=n={n}:v=1:a=1[outv][outa]",
        ])

    elif has_bgm:
        # BGM only: mix audio, copy video
        cmd.extend([
            "-filter_complex",
            "[0:a][1:a]amix=inputs=2:duration=first:weights=1 %s[a_out]" % bgm_volume,
        ])

    elif has_intro or has_outro:
        # Brand only: concat
        n = sum([has_intro, True, has_outro])
        cmd.extend([
            "-filter_complex",
            "".join([f"[{i}:v][{i}:a]" for i in range(n)])
            + f"concat=n={n}:v=1:a=1[outv][outa]",
        ])

    # Map and codec options
    if has_bgm and not has_intro and not has_outro:
        cmd.extend(["-map", "0:v", "-map", "[a_out]", "-c:v", "copy"])
    else:
        cmd.extend([
            "-map", "[outv]", "-map", "[outa]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p",
        ])

    cmd.extend(["-y", str(final)])

    action = []
    if has_bgm:
        action.append("BGM")
    if has_intro or has_outro:
        action.append("brand")
    print(f"  [post] {' + '.join(action)} via FFmpeg (single pass)...")

    subprocess.run(cmd, check=True, capture_output=True)

    output_path.unlink(missing_ok=True)
    final.rename(output_path)
    print(f"  [OK] {' + '.join(action)} complete")


def run(project: str, *, concurrency: int | None = None) -> Path:
    """Spawn Remotion CLI to render the final video."""
    proj = config.project_dir(project)
    plan_path = proj / "production_plan.json"
    if not plan_path.exists():
        raise FileNotFoundError(f"production_plan.json not found in {proj}")

    render_engine = ROOT / "render-engine"
    remotion_cli = render_engine / "node_modules" / ".bin" / "remotion.cmd"
    if not remotion_cli.exists():
        remotion_cli = "npx"
    else:
        remotion_cli = str(remotion_cli)

    public_dir = render_engine / "public"
    public_dir.mkdir(parents=True, exist_ok=True)

    # Copy audio to public/
    audio_src = proj / "audio.mp3"
    audio_dst = public_dir / "audio.mp3"
    if audio_src.exists():
        shutil.copy2(audio_src, audio_dst)

    # Load plan and copy image assets, rewriting paths to staticFile-friendly names.
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    for img in plan.get("image_layers", []):
        if img.get("path"):
            src = proj / "assets" / img["path"]
            if src.exists():
                dst_name = f"scene_{img['id']}_base.png"
                shutil.copy2(src, public_dir / dst_name)
                img["path"] = dst_name
            else:
                img["path"] = None

    # Use staticFile-compatible path for audio.
    plan["meta"]["audio_path"] = "audio.mp3"

    output_path = proj / "output.mp4"

    props = {"plan": plan}

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as tmp:
        json.dump(props, tmp, ensure_ascii=False)
        props_path = tmp.name

    cmd = [
        str(remotion_cli) if isinstance(remotion_cli, Path) else remotion_cli,
        "render",
        "src/Root.tsx",
        "MainComposition",
        str(output_path.resolve()),
        f"--props={props_path}",
    ]
    if concurrency:
        cmd.append(f"--concurrency={concurrency}")

    print(f"  [render] Spawning Remotion render for '{project}'...")
    print(f"     {' '.join(cmd)}")

    try:
        subprocess.run(
            cmd,
            cwd=str(render_engine),
            check=True,
        )
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Remotion render failed with exit code {e.returncode}")
    finally:
        Path(props_path).unlink(missing_ok=True)

    _post_process(output_path, proj, plan)

    print(f"  [OK] output.mp4 written -> {output_path}")
    return output_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.phase4_render <project_name>")
        sys.exit(1)
    run(sys.argv[1])
