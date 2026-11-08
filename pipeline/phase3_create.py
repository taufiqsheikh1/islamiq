"""pipeline/phase3_create.py — Phase 3: Create (parallel image acquisition).

Input:  projects/<name>/production_plan.json
Output: projects/<name>/assets/scene_<id>_base.png
"""
from __future__ import annotations
import random
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from core import config, image_gen
from schemas.production import ProductionPlan


def _id_counter() -> Iterator[int]:
    i = 0
    while True:
        yield i
        i += 1


def _generate_one(scene_id: int, concept: str, out_path: Path,
                  aspect_ratio: str | None, retries: int,
                  force: bool = False) -> tuple[int, bool]:
    cfg = config.load()["image_gen"]
    provider = cfg.get("provider", "placeholder")

    # Skip if file already exists (shared image from another branch)
    if out_path.exists() and not force:
        print(f"  [skip] Image {scene_id} exists - shared, reusing")
        return scene_id, True

    for attempt in range(1, retries + 1):
        # Vary seed per attempt so re-runs of an identical prompt differ.
        # A per-call nonce prevents a cached upstream failure for a fixed
        # (prompt, seed) URL from making an image permanently unrecoverable.
        seed = scene_id * 10 + attempt + random.randint(0, 1_000_000)
        if image_gen.generate(concept, out_path, aspect_ratio=aspect_ratio,
                              seed=seed):
            return scene_id, True
        print(f"  [warn] Image {scene_id} failed (attempt {attempt}/{retries})")

    if provider != "placeholder":
        print(f"  [img]  Falling back to placeholder for image {scene_id}")
        if image_gen.generate_placeholder(concept, out_path):
            return scene_id, True
    return scene_id, False


def run(project: str, *, max_workers: int = 1, force: bool = False,
        only: list[int] | None = None) -> list[Path]:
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
    for img in plan.image_layers:
        if not img.concept:
            continue
        if only is not None and img.id not in only:
            continue
        out_path = assets_dir / f"scene_{img.id}_base.png"
        tasks.append((img.id, img.concept, out_path))

    if not tasks:
        print("  [img] No images required.")
        return []

    print(f"  [img]  Generating {len(tasks)} image(s) (max_workers={max_workers})...")
    generated: list[Path] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(_generate_one, sid, concept, out, aspect_ratio,
                            retries, force): (sid, out)
            for sid, concept, out in tasks
        }
        for future in as_completed(futures):
            sid, out = futures[future]
            try:
                _, ok = future.result()
                if ok:
                    generated.append(out)
                    print(f"  [OK] Image {sid} -> {out.name}")
                else:
                    print(f"  [FAIL] Image {sid} failed after retries")
            except Exception as e:
                print(f"  [FAIL] Image {sid} error: {type(e).__name__}")

    # Update plan with generated paths
    img_paths = {img.id: f"assets/scene_{img.id}_base.png" for img in plan.image_layers}
    plan_data = plan.model_dump()
    for img_data in plan_data["image_layers"]:
        img_data["path"] = img_paths.get(img_data["id"])
    plan_path.write_text(
        __import__("json").dumps(plan_data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"  [OK] {len(generated)}/{len(tasks)} image(s) ready")

    # Write consolidated prompts backup
    prompts_lines = []
    for img in plan.image_layers:
        if img.concept:
            prompts_lines.append(f"scene_{img.id}: {img.concept}")
    if prompts_lines:
        prompts_path = assets_dir / "_prompts.txt"
        prompts_path.write_text("\n\n".join(prompts_lines), encoding="utf-8")
        print(f"  [prompts] {len(prompts_lines)} prompts -> _prompts.txt")

    return generated


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.phase3_create <project_name>")
        sys.exit(1)
    run(sys.argv[1])
