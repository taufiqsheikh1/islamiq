"""pipeline/phase3_create.py — Phase 3: Create (parallel image acquisition).

Input:  projects/<name>/production_plan.json
Output: projects/<name>/assets/scene_<id>_base.png
"""
from __future__ import annotations
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from core import config, image_gen
from schemas.production import ProductionPlan


def _generate_one(scene_id: int, concept: str, out_path: Path,
                  aspect_ratio: str | None, retries: int) -> tuple[int, bool]:
    """Generate a single scene image with retries."""
    cfg = config.load()["image_gen"]
    provider = cfg.get("provider", "placeholder")

    for attempt in range(retries):
        if image_gen.generate(concept, out_path, aspect_ratio=aspect_ratio):
            return scene_id, True
        print(f"  ⚠ Scene {scene_id} image failed (attempt {attempt + 1}/{retries})")

    # Final fallback: placeholder so rendering can still proceed.
    if provider != "placeholder":
        print(f"  🖼️  Falling back to placeholder for scene {scene_id}")
        if image_gen.generate_placeholder(concept, out_path):
            return scene_id, True
    return scene_id, False


def run(project: str, *, max_workers: int = 3) -> list[Path]:
    """Generate all base images required by the production plan."""
    proj = config.project_dir(project)
    plan_path = proj / "production_plan.json"
    if not plan_path.exists():
        raise FileNotFoundError(f"production_plan.json not found in {proj}")

    plan = ProductionPlan.model_validate_json(plan_path.read_text(encoding="utf-8"))
    assets_dir = proj / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    cfg = config.load()
    aspect_ratio = f"{cfg['resolution']['width']}:{cfg['resolution']['height']}"
    retries = cfg.get("image_gen", {}).get("retries", 2)

    tasks = []
    for scene in plan.scenes:
        if scene.modality in ("STATIC_IMAGE", "HYBRID_HTML") and scene.image_concept:
            out_path = assets_dir / f"scene_{scene.id}_base.png"
            if scene.base_image and not Path(scene.base_image).is_absolute():
                out_path = proj / scene.base_image
            tasks.append((scene.id, scene.image_concept, out_path))

    if not tasks:
        print("  🖼️  No base images required.")
        return []

    print(f"  🖼️  Generating {len(tasks)} base image(s) (max_workers={max_workers})...")
    generated: list[Path] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(_generate_one, sid, concept, out, aspect_ratio, retries): (sid, out)
            for sid, concept, out in tasks
        }
        for future in as_completed(futures):
            sid, out = futures[future]
            try:
                _, ok = future.result()
                if ok:
                    generated.append(out)
                    print(f"  ✓ Scene {sid} image → {out.name}")
                else:
                    print(f"  ✗ Scene {sid} image failed after retries")
            except Exception as e:
                print(f"  ✗ Scene {sid} image error: {type(e).__name__}")

    print(f"  ✓ {len(generated)}/{len(tasks)} base image(s) ready")
    return generated


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.phase3_create <project_name>")
        sys.exit(1)
    run(sys.argv[1])
