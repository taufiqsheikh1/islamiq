#!/usr/bin/env python3
"""trim.py — trim a project audio file (and its SRT) to a given cut point.

Usage
-----
  python trim.py --project <name> --at <seconds>

  --project   Project folder name (same as used with run.py)
  --at        Cut point in seconds (float). Everything from this point onward
              is dropped. The cut snaps to the nearest MP3 frame boundary.
  --input     Which audio file to trim (default: audio.mp3). Use
              'prepend_audio.mp3' when trimming the manually-saved gadha audio
              before placing it as the prepend file.
  --out-audio Output audio filename (default: trimmed_audio.mp3)
  --out-srt   Output SRT filename   (default: trimmed_audio.srt).
              Pass 'none' to skip SRT trimming (e.g. if no SRT exists yet).

What it does
------------
1. Trims the audio at exactly --at seconds using ffmpeg (stream copy, no
   re-encode, snaps to nearest keyframe / MP3 frame boundary).
2. Reads the matching .srt (same stem as --input), drops every segment that
   starts at or after --at, and clamps the end time of any segment that
   straddles the cut point.
3. Writes the trimmed audio and SRT to the project directory.

Typical workflow for the gadha prepend
---------------------------------------
  # You have the original TTS output as audio.mp3 and script.srt.
  # Listen, find the last clean sentence end — say at 127.4 s.
  python trim.py --project gadha --at 127.4
  # Inspect trimmed_audio.mp3 to confirm the cut.
  # Rename for use as the prepend:
  mv projects/gadha/trimmed_audio.mp3 projects/gadha/prepend_audio.mp3
  mv projects/gadha/trimmed_audio.srt projects/gadha/prepend_audio.srt
  # Update script.txt to start from where you cut off, then:
  python run.py tts --project gadha
"""
import argparse
import subprocess
import sys
import os
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))

from core import config, srt as srt_module


def trim_audio(src: Path, dst: Path, at_sec: float) -> None:
    """Trim audio to [0, at_sec) using ffmpeg stream copy."""
    cmd = [
        "ffmpeg", "-y",
        "-i", str(src),
        "-t", f"{at_sec:.4f}",
        "-c", "copy",
        str(dst),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg trim failed:\n{r.stderr[-2000:]}")


def trim_srt(src: Path, dst: Path, at_sec: float) -> None:
    """
    Trim an SRT file to [0, at_sec):
    - Drop segments that start at or after at_sec.
    - Clamp the end of any segment that straddles the cut.
    - Re-number from 1.
    """
    segments = srt_module.parse(src)

    kept = []
    for seg in segments:
        if seg["start"] >= at_sec:
            break          # segments are in order, nothing after this is useful
        if seg["end"] > at_sec:
            seg = dict(seg, end=round(at_sec, 3))   # clamp straddle
        kept.append(seg)

    lines = []
    for i, seg in enumerate(kept, start=1):
        lines.append(str(i))
        lines.append(f"{_fmt_ts(seg['start'])} --> {_fmt_ts(seg['end'])}")
        lines.append(seg["text"])
        lines.append("")

    dst.write_text("\n".join(lines), encoding="utf-8")
    print(f"  ✓ {dst.name} -> {len(kept)} segments kept (cut at {at_sec}s)")


def _fmt_ts(seconds: float) -> str:
    ms = round(seconds * 1000)
    h,  ms = divmod(ms, 3600000)
    m,  ms = divmod(ms, 60000)
    s,  ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main():
    parser = argparse.ArgumentParser(description="Trim project audio + SRT to a cut point")
    parser.add_argument("--project", "-p", required=True, help="Project folder name")
    parser.add_argument("--at",      "-a", required=True, type=float,
                        help="Cut point in seconds (everything from here is dropped)")
    parser.add_argument("--input",   "-i", default="audio.mp3",
                        help="Source audio filename inside the project dir (default: audio.mp3)")
    parser.add_argument("--out-audio", default="trimmed_audio.mp3",
                        help="Output audio filename (default: trimmed_audio.mp3)")
    parser.add_argument("--out-srt",   default="trimmed_audio.srt",
                        help="Output SRT filename (default: trimmed_audio.srt). "
                             "Pass 'none' to skip SRT trimming.")
    args = parser.parse_args()

    cfg  = config.load()
    proj = config.project_dir(args.project)

    src_audio = proj / args.input
    if not src_audio.exists():
        print(f"  ✗ {src_audio} not found", file=sys.stderr)
        sys.exit(1)

    dst_audio = proj / args.out_audio
    trim_audio(src_audio, dst_audio, args.at)
    print(f"  ✓ {dst_audio.name} written (trimmed to {args.at}s)")

    if args.out_srt.lower() != "none":
        # Derive SRT path from the input audio stem
        src_srt = src_audio.with_suffix(".srt")
        if not src_srt.exists():
            print(f"  ⚠ {src_srt.name} not found — skipping SRT trim "
                  f"(pass --out-srt none to silence this warning)")
        else:
            dst_srt = proj / args.out_srt
            trim_srt(src_srt, dst_srt, args.at)


if __name__ == "__main__":
    main()
