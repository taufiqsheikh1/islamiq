"""pipeline/renderer.py — godslide.png + godslide_meta.json + audio → output.mp4"""
import json
import math
import subprocess
import time
from pathlib import Path
from PIL import Image
from core import config


def _cubic_ease(t: float) -> float:
    return 3 * t**2 - 2 * t**3


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _auto_fit(total_w: float, total_h: float, out_aspect: float) -> tuple[float, float]:
    """Largest crop box matching out_aspect that fits entirely within the canvas."""
    cw, ch = total_w, total_w / out_aspect
    if ch > total_h:
        ch = total_h
        cw = ch * out_aspect
    return cw, ch


def _zoom_crop(ref_w: float, zoom: float, total_w: float, total_h: float,
               out_aspect: float) -> tuple[float, float]:
    """
    Crop box for a given zoom relative to ref_w (zoom=1.0 → ref_w fills the
    output frame width). Always maintains out_aspect, clamped to canvas bounds.
    """
    cw = ref_w / max(zoom, 0.01)
    ch = cw / out_aspect
    scale = min(total_w / cw, total_h / ch, 1.0)
    return cw * scale, ch * scale


def _build_frames(camera: list[dict], duration: float, fps: int,
                   total_w: float, total_h: float, out_w: int, out_h: int,
                   transition_seconds: float, swoop_zoom_factor: float) -> list[tuple]:
    """
    Returns list of (cx, cy, cw, ch) per output frame — center + crop size in
    source-canvas pixels. Camera holds steady on each block for its dwell
    window, then does a short swoop transition (pan + brief zoom-out/in) to
    the next block — independent of how long that block is shown for.
    """
    out_aspect = out_w / out_h

    poses = []
    for i, kf in enumerate(camera):
        cx, cy = kf["center"]
        if i == 0:
            cw, ch = _auto_fit(total_w, total_h, out_aspect)
        else:
            cw, ch = _zoom_crop(kf["block_w"], kf["zoom"], total_w, total_h, out_aspect)
        poses.append({"start": kf["start"], "end": kf.get("end"),
                      "cx": cx, "cy": cy, "cw": cw, "ch": ch})

    # Resolve dwell-end per pose: hold until shortly before the next transition starts
    for i, p in enumerate(poses):
        if i + 1 < len(poses):
            next_start = poses[i + 1]["start"]
            natural_end = p["end"] if (p["end"] is not None and p["end"] > p["start"]) else next_start
            p["dwell_end"] = max(p["start"], min(natural_end, next_start - transition_seconds))
        else:
            p["dwell_end"] = duration

    frames = []
    cur_t = 0.0
    widen = max(1.0 / max(swoop_zoom_factor, 0.05), 1.0)

    for i, p in enumerate(poses):
        dwell_frames = max(0, round((p["dwell_end"] - cur_t) * fps))
        frames.extend([(p["cx"], p["cy"], p["cw"], p["ch"])] * dwell_frames)
        cur_t = p["dwell_end"]

        if i + 1 < len(poses):
            nxt = poses[i + 1]
            gap = max(0.0, nxt["start"] - cur_t)
            trans_secs = max(0.15, min(transition_seconds, gap)) if gap > 0 else transition_seconds
            trans_frames = max(1, round(trans_secs * fps))

            for k in range(trans_frames):
                t = k / max(trans_frames - 1, 1)
                te = _cubic_ease(t)
                cx = _lerp(p["cx"], nxt["cx"], te)
                cy = _lerp(p["cy"], nxt["cy"], te)
                base_cw = _lerp(p["cw"], nxt["cw"], te)
                base_ch = _lerp(p["ch"], nxt["ch"], te)

                swoop = math.sin(t * math.pi)  # 0 at both ends, 1 at the midpoint
                scale_up = 1.0 + (widen - 1.0) * swoop
                cw, ch = base_cw * scale_up, base_ch * scale_up

                clamp = min(total_w / cw, total_h / ch, 1.0)
                frames.append((cx, cy, cw * clamp, ch * clamp))

            cur_t += trans_secs

    total = round(duration * fps)
    if len(frames) < total:
        frames.extend([frames[-1]] * (total - len(frames)))
    return frames[:total]


def _probe_audio_duration(audio_path: Path) -> float | None:
    """Returns the real duration of an audio file via ffprobe, or None on failure."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
            capture_output=True, text=True, timeout=15,
        )
        return float(out.stdout.strip())
    except Exception:
        return None


def run(project: str):
    cfg  = config.load()
    proj = config.project_dir(project)
    meta = json.loads((proj / "godslide_meta.json").read_text(encoding="utf-8"))

    render_cfg = cfg.get("render", {})
    fps        = cfg.get("framerate", 30)
    out_w      = cfg["resolution"]["width"]
    out_h      = cfg["resolution"]["height"]
    crf        = render_cfg.get("crf", 20)
    preset     = render_cfg.get("preset", "fast")
    resample   = getattr(Image, render_cfg.get("resampler", "LANCZOS"))
    transition_seconds = render_cfg.get("transition_seconds", 0.9)
    swoop_zoom_factor  = render_cfg.get("swoop_zoom_factor", 0.72)

    canvas  = meta["canvas"]
    total_w = canvas["width"]
    total_h = canvas["height"]

    png_path   = proj / meta["godslide"]
    audio_path = proj / meta["audio"]
    out_path   = proj / "output.mp4"
    duration   = meta["duration"]

    if audio_path.exists():
        real_duration = _probe_audio_duration(audio_path)
        if real_duration is not None and abs(real_duration - duration) > 0.1:
            print(f"  ⚠ plan duration ({duration:.2f}s) doesn't match actual audio "
                  f"({real_duration:.2f}s) — using the real audio length so nothing gets clipped")
            duration = real_duration

    print(f"  🖼  Loading {png_path.name}...")
    src    = Image.open(png_path)
    frames = _build_frames(
        meta["camera"], duration, fps,
        total_w, total_h, out_w, out_h,
        transition_seconds, swoop_zoom_factor,
    )
    total = len(frames)
    print(f"  🎬 Rendering {total} frames @ {fps}fps ({duration:.1f}s, "
          f"{transition_seconds}s swoop transitions)...")

    # build FFmpeg command — pipe raw RGB in, encode with audio
    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{out_w}x{out_h}", "-pix_fmt", "rgb24",
        "-r", str(fps), "-i", "pipe:0",
    ]
    if audio_path.exists():
        ffmpeg_cmd += ["-i", str(audio_path), "-c:a", "aac", "-b:a", "192k", "-shortest"]
    ffmpeg_cmd += [
        "-c:v", "libx264", "-preset", preset,
        "-crf", str(crf), "-pix_fmt", "yuv420p",
        str(out_path),
    ]

    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    for i, (cx, cy, cw, ch) in enumerate(frames):
        x0 = max(0.0, min(cx - cw / 2, total_w - cw))
        y0 = max(0.0, min(cy - ch / 2, total_h - ch))
        box   = (int(x0), int(y0), int(x0 + cw), int(y0 + ch))
        frame = src.crop(box).resize((out_w, out_h), resample)
        proc.stdin.write(frame.tobytes())

        if i == 0:
            t_start = time.time()
        elif i % 30 == 0:
            elapsed = time.time() - t_start
            done = i + 1
            fps_actual = done / elapsed if elapsed > 0 else 0
            pct = 100 * done / total
            remaining = (total - done) / fps_actual if fps_actual > 0 else 0
            print(f"    frame {done}/{total} ({pct:.0f}%) — "
                  f"{fps_actual:.1f} fps — ETA {remaining/60:.1f} min")

    proc.stdin.close()
    proc.wait()

    size_mb = out_path.stat().st_size / 1_048_576
    print(f"  ✓ output.mp4 ({size_mb:.1f} MB)")
