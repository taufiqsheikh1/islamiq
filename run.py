#!/usr/bin/env python3
"""
islamiq — God Slide Video Generator
Usage:
  python run.py <step> --project <name> [options]

Steps (in pipeline order):
  tts           script.txt → audio.mp3 + script.srt   (calls ElevenLabs)
  rejoin        Re-merge existing _tts_chunks/ → audio.mp3 + script.srt
                  Use this to change gap_ms without re-calling ElevenLabs.
                  Run `plan` again after rejoining with a different gap.
  plan          script.txt + audio.mp3 + script.srt → plan.json
                  Two LLM calls, both meaning-only, no layout:
                    1) split script into portions by topic (no timing)
                    2) resolve every portion's SRT start/end, all at once,
                       so adjacent boundaries never gap or overlap.
                  Code resolves exact timestamps from the chosen indices, and
                  extends the LAST portion to the true audio duration (not the
                  last SRT timestamp) so tail silence is never cut off.
  design        plan.json → design.json
                  Single LLM call for the whole canvas: bento grid layout,
                  palette, overlay types, animation hints, and a short image
                  CONCEPT per block (full image prompts are written later).
                  Visually and structurally coherent by design.
  segment_plan  design.json + script slices → block_plans/block_N_plan.json
                  One focused LLM call per block. Extracts all on-screen text:
                  Arabic, Bengali, labels, references. Content locked after this.
  images        design.json image concepts → images/
                  One LLM call per image block to expand its concept into a
                  full cinematic prompt, then calls Nano Banana (or falls back
                  to a manual prompts.txt if the API is unavailable).
  code          block_plans/ + design.json → blocks/
  assemble      blocks/ + design.json → godslide.html + godslide_meta.json
  capture       godslide.html → godslide.png
  render        godslide.png + audio.mp3 → output.mp4
  all           Full pipeline with review pauses

TTS options:
  --keep-chunks   Keep per-chunk audio files in _tts_chunks/ after joining.
  --gap-ms N      Override gap_ms from config.json for this run.
                  N=0 → raw concat, no silence between chunks.

Per-block re-run options:
  --block N       Re-run a single block by id (segment_plan, images, code steps only).

Rejoin workflow (experiment with different gap_ms without re-calling ElevenLabs):
  python run.py tts    --project myep              # generate chunks + audio
  python run.py rejoin --project myep --gap-ms 0   # try no gaps
  python run.py rejoin --project myep --gap-ms 400 # try 400ms gaps
  python run.py plan   --project myep              # re-plan with correct audio
"""
import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

STEPS = ["tts", "rejoin", "plan", "design", "segment_plan", "images", "code",
         "assemble", "capture", "render"]


def pause(msg: str):
    print(f"\n{'─'*60}")
    print(f"  ⏸  {msg}")
    print(f"{'─'*60}")
    input("  Press Enter to continue (Ctrl+C to stop)...\n")


def run_step(step: str, project: str, block_id: int | None = None,
             keep_chunks: bool = False, gap_ms_override: int | None = None):
    print(f"\n{'='*60}")
    print(f"  ▶  {step.upper()}  —  project: {project}")
    print(f"{'='*60}")

    if step == "tts":
        from pipeline.tts import run
        run(project, keep_chunks=keep_chunks, gap_ms_override=gap_ms_override)

    elif step == "rejoin":
        from pipeline.tts import rejoin
        rejoin(project, gap_ms_override=gap_ms_override)

    elif step == "plan":
        from pipeline.planner import run
        run(project)

    elif step == "design":
        from pipeline.designer import run
        run(project)

    elif step == "segment_plan":
        from pipeline.segment_planner import run
        run(project, block_id)

    elif step == "images":
        from pipeline.imager import run
        run(project, block_id)

    elif step == "code":
        from pipeline.coder import run
        run(project, block_id)

    elif step == "assemble":
        from pipeline.assembler import run
        run(project)

    elif step == "capture":
        from pipeline.capture import run
        run(project)

    elif step == "render":
        from pipeline.renderer import run
        run(project)

    else:
        print(f"  ✗ Unknown step: {step}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="islamiq — God Slide Video Generator")
    parser.add_argument("step", choices=STEPS + ["all"], help="Pipeline step to run")
    parser.add_argument("--project", "-p", required=True, help="Project folder name")
    parser.add_argument("--block", "-b", type=int, default=None,
                        help="For 'segment_plan', 'images', or 'code': re-run a single block by id")
    parser.add_argument("--keep-chunks", action="store_true", default=False,
                        help="(tts) Keep per-chunk audio files after joining")
    parser.add_argument("--gap-ms", type=int, default=None, dest="gap_ms",
                        help="(tts/rejoin) Override gap_ms from config.json")
    args = parser.parse_args()

    if args.step == "all":
        run_step("tts", args.project, keep_chunks=args.keep_chunks,
                 gap_ms_override=args.gap_ms)
        pause("Review audio.mp3 and script.srt — check pronunciation and timing.")

        run_step("plan", args.project)
        pause("Review plan.json — check portion topics and resolved SRT boundaries.")

        run_step("design", args.project)
        pause("Review design.json — check grid layout, image concepts, overlay/animation choices.")

        run_step("segment_plan", args.project)
        pause("Review block_plans/ — verify Arabic text, Bengali translations, references.")

        run_step("images", args.project)
        run_step("code", args.project)
        run_step("assemble", args.project)
        pause("Open godslide.html in a browser to visually inspect the slide.")

        run_step("capture", args.project)
        run_step("render", args.project)

        print("\n✅  Pipeline complete → projects/{}/output.mp4".format(args.project))
    else:
        run_step(args.step, args.project, args.block,
                 keep_chunks=args.keep_chunks, gap_ms_override=args.gap_ms)


if __name__ == "__main__":
    main()
