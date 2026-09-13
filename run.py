#!/usr/bin/env python3
"""
islamiq — AI-Directed Video Production Pipeline

Pipeline:
  tts      script.txt -> audio.mp3 + script.srt + sentence_map.json (canonical timeline)
  rejoin   Rebuild audio + srt + map from cached chunks (no API, same timeline path)
  ai-plan  AI reads sentence_map, writes production_plan.json
  preview  Placeholder images + Remotion Studio timeline review
  images   Real AI image generation from concepts
  render   Remotion compositing -> output.mp4
"""
import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

STEPS = ["tts", "rejoin", "ai-plan", "preview", "images", "render"]


def pause(msg: str):
    print(f"\n{'-' * 60}")
    print(f"  Paused: {msg}")
    print(f"{'-' * 60}")
    input("  Press Enter to continue (Ctrl+C to stop)...\n")


def run_step(step: str, project: str, **kwargs):
    print(f"\n{'=' * 60}")
    print(f"  >  {step.upper()}  --  project: {project}")
    print(f"{'=' * 60}")

    if step == "tts":
        from pipeline.tts import run
        run(project, keep_chunks=kwargs.get("keep_chunks", False),
            gap_ms_override=kwargs.get("gap_ms"))
    elif step == "rejoin":
        from pipeline.tts import rejoin
        rejoin(project, gap_ms_override=kwargs.get("gap_ms"))
    elif step == "ai-plan":
        _ai_plan_prompt(project)
    elif step == "preview":
        from pipeline.preview import run
        run(project, studio=not kwargs.get("no_studio", False))
    elif step == "images":
        from pipeline.phase3_create import run
        run(project, max_workers=kwargs.get("workers", 3),
            force=kwargs.get("force", False), only=kwargs.get("only"))
    elif step == "render":
        from pipeline.phase4_render import run
        run(project, concurrency=kwargs.get("concurrency"))
    else:
        print(f"  Unknown step: {step}")
        sys.exit(1)


def _ai_plan_prompt(project: str):
    """Show project context for the AI to plan."""
    from core.config import project_dir
    import json

    proj = project_dir(project)
    sm_path = proj / "sentence_map.json"
    script_path = proj / "script.txt"
    plan_path = proj / "production_plan.json"

    if not sm_path.exists():
        raise FileNotFoundError(
            f"sentence_map.json not found in {proj}. "
            "Run `tts` first to generate audio + sentence_map."
        )

    sm = json.loads(sm_path.read_text(encoding="utf-8"))
    sentences = sm.get("sentences", [])
    duration = sm.get("duration_sec", 0)

    script_text = ""
    if script_path.exists():
        script_text = script_path.read_text(encoding="utf-8").strip()

    print(f"\n  ┌─────────────────────────────────────────────────")
    print(f"  │  AI DIRECTOR — Project: {project}")
    print(f"  ├─────────────────────────────────────────────────")
    print(f"  │  Duration:    {duration:.1f}s ({duration/60:.1f} min)")
    print(f"  │  Sentences:   {len(sentences)}")
    print(f"  │  Script:      {script_path}")
    print(f"  │  Sentence map: {sm_path}")
    print(f"  ├─────────────────────────────────────────────────")

    if plan_path.exists():
        from datetime import datetime
        mtime = datetime.fromtimestamp(plan_path.stat().st_mtime)
        print(f"  │  production_plan.json exists (modified: {mtime.strftime('%H:%M:%S')})")
        print(f"  │  ── To replace it, tell the AI to plan again.")
    else:
        print(f"  │  production_plan.json not found — need AI to plan.")
    print(f"  └─────────────────────────────────────────────────")
    print()
    print(f"  Next: Tell the AI to plan this project.")
    print(f"  The AI will read sentence_map.json, design the full")
    print(f"  video, and write production_plan.json directly.")
    print()


def main():
    parser = argparse.ArgumentParser(
        description="islamiq — AI-Directed Video Generator"
    )
    parser.add_argument("step", choices=STEPS + ["all"],
                        help="Pipeline step to run")
    parser.add_argument("--project", "-p", required=True,
                        help="Project folder name inside projects/")
    parser.add_argument("--keep-chunks", action="store_true", default=False,
                        help="(tts) Keep per-chunk audio files after joining")
    parser.add_argument("--gap-ms", type=int, default=None, dest="gap_ms",
                        help="(deprecated) gap is fixed by config in the timeline model; ignored with a warning")
    parser.add_argument("--no-studio", action="store_true", default=False,
                        help="(preview) Prepare files only, skip Remotion Studio launch")
    parser.add_argument("--workers", type=int, default=3,
                        help="(images) Concurrent image generation workers")
    parser.add_argument("--force", action="store_true",
                        help="(images) Regenerate even if the image file exists")
    parser.add_argument("--only", type=str, default=None,
                        help="(images) Comma-separated scene ids to (re)generate, e.g. 3,32")
    parser.add_argument("--concurrency", type=int, default=None,
                        help="(render) Remotion rendering concurrency")
    args = parser.parse_args()

    if args.step == "all":
        from core.config import project_dir
        proj = project_dir(args.project)
        need_tts = not (proj / "audio.mp3").exists() or not (proj / "script.srt").exists()

        if need_tts:
            run_step("tts", args.project, keep_chunks=args.keep_chunks,
                     gap_ms=args.gap_ms)
            pause("Review audio.mp3 and script.srt before proceeding.")
        else:
            print("  Audio/SRT already exist — skipping TTS phase.")

        run_step("ai-plan", args.project)
        pause("Have the AI create production_plan.json, then continue.")

        run_step("preview", args.project, no_studio=args.no_studio)
        pause("Review the video in Remotion Studio. "
              "When satisfied, continue to generate real images.")

        run_step("images", args.project, workers=args.workers)
        run_step("render", args.project, concurrency=args.concurrency)

        print(f"\n  Pipeline complete -> projects/{args.project}/output.mp4")
    else:
        only_ids = None
        if args.only:
            only_ids = [int(x) for x in args.only.split(",") if x.strip()]
        run_step(
            args.step, args.project,
            keep_chunks=args.keep_chunks,
            gap_ms=args.gap_ms,
            no_studio=args.no_studio,
            workers=args.workers,
            concurrency=args.concurrency,
            force=args.force,
            only=only_ids,
        )


if __name__ == "__main__":
    main()
