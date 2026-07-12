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


def run(project: str, *, concurrency: int | None = None) -> Path:
    """Spawn Remotion CLI to render the final video."""
    proj = config.project_dir(project)
    plan_path = proj / "production_plan.json"
    if not plan_path.exists():
        raise FileNotFoundError(f"production_plan.json not found in {proj}")

    render_engine = Path(__file__).parent.parent / "render-engine"
    remotion_cli = render_engine / "node_modules" / ".bin" / "remotion.cmd"
    if not remotion_cli.exists():
        remotion_cli = "npx"

    public_dir = render_engine / "public"
    public_dir.mkdir(parents=True, exist_ok=True)

    # Copy audio to public/
    audio_src = proj / "audio.mp3"
    audio_dst = public_dir / "audio.mp3"
    if audio_src.exists():
        shutil.copy2(audio_src, audio_dst)

    # Load plan and copy assets, rewriting paths to staticFile-friendly names.
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    for scene in plan["scenes"]:
        if scene.get("base_image"):
            src = proj / scene["base_image"]
            if src.exists():
                dst_name = f"scene_{scene['id']}_base.png"
                shutil.copy2(src, public_dir / dst_name)
                scene["base_image"] = dst_name
            else:
                scene["base_image"] = None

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

    print(f"  🎥 Spawning Remotion render for '{project}'...")
    print(f"     {' '.join(cmd)}")

    try:
        result = subprocess.run(
            cmd,
            cwd=str(render_engine),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        print(result.stdout)
    except subprocess.CalledProcessError as e:
        print(e.stdout)
        raise RuntimeError(f"Remotion render failed with exit code {e.returncode}")
    finally:
        Path(props_path).unlink(missing_ok=True)

    print(f"  ✓ output.mp4 written -> {output_path}")
    return output_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.phase4_render <project_name>")
        sys.exit(1)
    run(sys.argv[1])
