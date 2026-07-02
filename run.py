#!/usr/bin/env python3
"""
islamiq — Slideshow Video Generator

Pipeline:
  tts     script.txt → audio.mp3 + script.srt
  plan    script.txt + audio + srt → slides.json
  images  slides.json → images/slide_N.png
  render  images/ + audio → output.mp4

Rejoin workflow (experiment with gap_ms without re-calling ElevenLabs):
  python run.py tts    --project myep
  python run.py rejoin --project myep --gap-ms 0
  python run.py plan   --project myep
"""
import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

STEPS = ["tts", "rejoin", "plan", "images", "render"]


def pause(msg: str):
    print(f"\n{'─' * 60}")
    print(f"  ⏸  {msg}")
    print(f"{'─' * 60}")
    input("  Press Enter to continue (Ctrl+C to stop)...\n")


def run_step(step: str, project: str, slide_id: int | None = None,
             keep_chunks: bool = False, gap_ms: int | None = None):
    print(f"\n{'=' * 60}")
    print(f"  ▶  {step.upper()}  —  project: {project}")
    print(f"{'=' * 60}")

    if step == "tts":
        from pipeline.tts import run
        run(project, keep_chunks=keep_chunks, gap_ms_override=gap_ms)

    elif step == "rejoin":
        from pipeline.tts import rejoin
        rejoin(project, gap_ms_override=gap_ms)

    elif step == "plan":
        from pipeline.planner import run
        run(project)

    elif step == "images":
        from pipeline.imager import run
        run(project, slide_id)

    elif step == "render":
        from pipeline.renderer import run
        run(project)

    else:
        print(f"  ✗ Unknown step: {step}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="islamiq — Slideshow Video Generator")
    parser.add_argument("step", choices=STEPS + ["all"],
                        help="Pipeline step to run")
    parser.add_argument("--project", "-p", required=True,
                        help="Project folder name")
    parser.add_argument("--slide", "-s", type=int, default=None,
                        help="Re-run a single slide by id (images step only)")
    parser.add_argument("--keep-chunks", action="store_true", default=False,
                        help="(tts) Keep per-chunk audio files after joining")
    parser.add_argument("--gap-ms", type=int, default=None, dest="gap_ms",
                        help="(tts/rejoin) Override gap_ms from config.json")
    args = parser.parse_args()

    if args.step == "all":
        run_step("tts", args.project, keep_chunks=args.keep_chunks,
                 gap_ms=args.gap_ms)
        pause("Review audio.mp3 and script.srt — check pronunciation and timing.")

        run_step("plan", args.project)
        pause("Review slides.json — check slide boundaries and image concepts.")

        run_step("images", args.project)
        run_step("render", args.project)

        print(f"\n✅  Pipeline complete → projects/{args.project}/output.mp4")
    else:
        run_step(args.step, args.project, args.slide,
                 args.keep_chunks, args.gap_ms)


if __name__ == "__main__":
    main()
