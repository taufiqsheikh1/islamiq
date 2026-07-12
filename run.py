#!/usr/bin/env python3
"""
islamiq — Brain / Store / Muscle Pipeline

Pipeline:
  tts     script.txt -> audio.mp3 + script.srt
  rejoin  Rebuild audio + srt from cached chunks (no API)
  divide  Phase 1 — Fractal recursive scene tree
  plan    Phase 2 — Per-scene design + Quranic Arabic
  images  Phase 3 — Parallel image generation
  render  Phase 4 — Remotion compositing -> output.mp4
"""
import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

STEPS = ["tts", "rejoin", "divide", "plan", "images", "render"]


def pause(msg: str):
    print(f"\n{'-' * 60}")
    print(f"  Paused: {msg}")
    print(f"{'-' * 60}")
    input("  Press Enter to continue (Ctrl+C to stop)...\n")


def run_step(step: str, project: str, **kwargs):
    print(f"\n{'=' * 60}")
    print(f"  >  {step.upper()}  —  project: {project}")
    print(f"{'=' * 60}")

    if step == "tts":
        from pipeline.tts import run
        run(project, keep_chunks=kwargs.get("keep_chunks", False),
            gap_ms_override=kwargs.get("gap_ms"))
    elif step == "rejoin":
        from pipeline.tts import rejoin
        rejoin(project, gap_ms_override=kwargs.get("gap_ms"))
    elif step == "divide":
        from pipeline.phase1_divide import run
        run(project, skip_llm=kwargs.get("skip_llm", False))
    elif step == "plan":
        from pipeline.phase2_plan import run
        run(project, skip_llm=kwargs.get("skip_llm", False))
    elif step == "images":
        from pipeline.phase3_create import run
        run(project, max_workers=kwargs.get("workers", 3))
    elif step == "render":
        from pipeline.phase4_render import run
        run(project, concurrency=kwargs.get("concurrency"))
    else:
        print(f"  Unknown step: {step}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="islamiq — Brain / Store / Muscle Video Generator"
    )
    parser.add_argument("step", choices=STEPS + ["all"],
                        help="Pipeline step to run")
    parser.add_argument("--project", "-p", required=True,
                        help="Project folder name inside projects/")
    parser.add_argument("--keep-chunks", action="store_true", default=False,
                        help="(tts) Keep per-chunk audio files after joining")
    parser.add_argument("--gap-ms", type=int, default=None, dest="gap_ms",
                        help="(tts/rejoin) Override gap_ms from config.json")
    parser.add_argument("--skip-llm", action="store_true", default=False,
                        help="(divide/plan) Skip LLM calls, use fallbacks")
    parser.add_argument("--workers", type=int, default=3,
                        help="(images) Concurrent image generation workers")
    parser.add_argument("--concurrency", type=int, default=None,
                        help="(render) Remotion rendering concurrency")
    args = parser.parse_args()

    if args.step == "all":
        # If audio/srt already exist, skip TTS.
        from core.config import project_dir
        proj = project_dir(args.project)
        need_tts = not (proj / "audio.mp3").exists() or not (proj / "script.srt").exists()

        if need_tts:
            run_step("tts", args.project, keep_chunks=args.keep_chunks,
                     gap_ms=args.gap_ms)
            pause("Review audio.mp3 and script.srt before proceeding.")
        else:
            print("  Audio/SRT already exist — skipping TTS phase.")

        run_step("divide", args.project, skip_llm=args.skip_llm)
        pause("Review design_tree.json — check scene boundaries.")

        run_step("plan", args.project, skip_llm=args.skip_llm)
        pause("Review production_plan.json — check modalities and verse refs.")

        run_step("images", args.project, workers=args.workers)
        run_step("render", args.project, concurrency=args.concurrency)

        print(f"\n  Pipeline complete -> projects/{args.project}/output.mp4")
    else:
        run_step(
            args.step, args.project,
            keep_chunks=args.keep_chunks,
            gap_ms=args.gap_ms,
            skip_llm=args.skip_llm,
            workers=args.workers,
            concurrency=args.concurrency,
        )


if __name__ == "__main__":
    main()
