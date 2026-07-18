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


def _mix_bgm(output_path: Path, project_dir: Path) -> None:
    """Mix optional background music at low volume via FFmpeg."""
    bgm_path = project_dir / "bgm.mp3"
    if not bgm_path.exists():
        return

    mixed = output_path.with_suffix(".bgm.mp4")
    print(f"  [BGM] Mixing background music ({bgm_path.name}) at 20% volume...")
    subprocess.run(
        ["ffmpeg",
         "-i", str(output_path),
         "-i", str(bgm_path),
         "-filter_complex", "[1:a]volume=0.20[bgm];[0:a][bgm]amix=inputs=2:duration=first",
         "-c:v", "copy",
         "-y", str(mixed)],
        check=True, capture_output=True,
    )
    output_path.unlink()
    mixed.rename(output_path)
    print(f"  [OK] BGM mixed")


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


def _concat_brand(output_path: Path, plan: dict) -> None:
    """Prepend intro.mp4 and append outro.mp4 from brand/ via FFmpeg.

    Transcodes brand videos to match main video specs (resolution, fps, codec)
    before concatenating, so the output is a seamless single file.
    """
    intro = BRAND_DIR / "intro.mp4"
    outro = BRAND_DIR / "outro.mp4"
    has_intro = intro.exists()
    has_outro = outro.exists()

    if not has_intro and not has_outro:
        return

    fps = plan.get("meta", {}).get("fps", 30)
    res = plan.get("meta", {}).get("resolution", {})
    width = res.get("width", 1920)
    height = res.get("height", 1080)

    cache_dir = BRAND_DIR / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    inputs = []
    filter_parts = []
    stream_idx = 0
    if has_intro:
        intro_fixed = _transcode_brand(intro, cache_dir, fps, width, height)
        inputs.extend(["-i", str(intro_fixed)])
        filter_parts.append(f"[{stream_idx}:v][{stream_idx}:a]")
        stream_idx += 1
    inputs.extend(["-i", str(output_path)])
    filter_parts.append(f"[{stream_idx}:v][{stream_idx}:a]")
    stream_idx += 1
    if has_outro:
        outro_fixed = _transcode_brand(outro, cache_dir, fps, width, height)
        inputs.extend(["-i", str(outro_fixed)])
        filter_parts.append(f"[{stream_idx}:v][{stream_idx}:a]")
        stream_idx += 1

    n = stream_idx  # total input count
    filter_str = "".join(filter_parts) + f"concat=n={n}:v=1:a=1[outv][outa]"

    final = output_path.with_suffix(".branded.mp4")

    print(f"  Stitching brand intro/outro via FFmpeg (concat filter)...")
    subprocess.run(
        ["ffmpeg"] + inputs +
         ["-filter_complex", filter_str,
          "-map", "[outv]", "-map", "[outa]",
          "-c:v", "libx264", "-preset", "fast", "-crf", "18",
          "-c:a", "aac", "-b:a", "192k",
          "-pix_fmt", "yuv420p",
          "-y", str(final)],
        check=True, capture_output=True,
    )

    output_path.unlink(missing_ok=True)
    final.rename(output_path)
    print(f"  [OK] Brand stitched: {has_intro}+main+{has_outro}")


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

    _mix_bgm(output_path, proj)
    _concat_brand(output_path, plan)

    print(f"  [OK] output.mp4 written -> {output_path}")
    return output_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.phase4_render <project_name>")
        sys.exit(1)
    run(sys.argv[1])
