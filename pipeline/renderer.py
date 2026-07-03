"""pipeline/renderer.py — slides/ + slides.json + audio.mp3 → output.mp4

Each slide image shows for its dwell window, then a swoop transition (crossfade
with a brief zoom-out pulse at the midpoint) carries the viewer to the next slide.
Frames are rendered via Pillow and piped into FFmpeg for encoding.

SRT subtitles are overlaid using pre-rendered text layers with semi-transparent
background bars for readability.
"""
import bisect
import json
import math
import subprocess
import time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from core import config, srt as srt_mod


def _cubic_ease(t: float) -> float:
    return 3 * t ** 2 - 2 * t ** 3


def _probe_audio_duration(audio_path: Path) -> float | None:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
            capture_output=True, text=True, timeout=15,
        )
        return float(out.stdout.strip())
    except Exception:
        return None


# ── subtitle overlay ───────────────────────────────────────────────────────

def _build_subtitle_overlays(segments: list[dict], font_path: str,
                              font_size: int, out_w: int, cfg: dict
                              ) -> list[tuple]:
    """Pre-render each unique subtitle text as an RGBA overlay.
    Returns list of (start_time, end_time, overlay) sorted by start_time."""
    bar_opacity = int(cfg.get("bar_opacity", 0.55) * 255)
    pad_h = cfg.get("bar_pad_h", 32)
    pad_v = cfg.get("bar_pad_v", 16)

    cache = {}
    overlays = []

    for seg in segments:
        text = seg["text"].strip()
        if text not in cache:
            cache[text] = _make_sub_overlay(text, font_path, font_size,
                                            out_w, pad_h, pad_v, bar_opacity)
        overlays.append((seg["start"], seg["end"], cache[text]))

    return overlays


def _make_sub_overlay(text: str, font_path: str, font_size: int,
                      out_w: int, pad_h: int, pad_v: int,
                      bar_alpha: int) -> Image.Image:
    """Render one subtitle line with semi-transparent bar into an RGBA strip."""
    anchor_w = out_w - 2 * pad_h

    # Shrink font if text is too wide
    size = font_size
    while size > 20:
        f = ImageFont.truetype(font_path, size)
        bbox = f.getbbox(text)
        if bbox is None:
            size -= 2
            continue
        if bbox[2] - bbox[0] <= anchor_w:
            break
        size -= 2

    draw_font = ImageFont.truetype(font_path, size)
    bbox = draw_font.getbbox(text)
    if bbox is None:
        txt_w, txt_h = anchor_w, size
    else:
        txt_w, txt_h = bbox[2] - bbox[0], bbox[3] - bbox[1]

    bar_w = min(txt_w + 2 * pad_h, out_w)
    bar_h = txt_h + 2 * pad_v

    overlay = Image.new("RGBA", (out_w, bar_h), (0, 0, 0, 0))

    bar_x = (out_w - bar_w) // 2
    bar_img = Image.new("RGBA", (bar_w, bar_h), (0, 0, 0, bar_alpha))
    overlay.paste(bar_img, (bar_x, 0), bar_img)

    draw = ImageDraw.Draw(overlay)
    text_x = (out_w - txt_w) // 2
    text_y = pad_v
    draw.text((text_x, text_y), text, font=draw_font, fill=(255, 255, 255, 255))

    return overlay


def _find_active_subtitle(time_s: float, timeline: list[tuple],
                           last_idx: int) -> tuple[int, Image.Image | None]:
    """Return (new_last_idx, overlay_or_None) for the active subtitle."""
    # Scan forward (most frames stay on same subtitle)
    for i in range(last_idx, len(timeline)):
        start, end, overlay = timeline[i]
        if start <= time_s < end:
            return i, overlay
        if start > time_s:
            break
    # Scan backward
    for i in range(min(last_idx, len(timeline) - 1), -1, -1):
        start, end, overlay = timeline[i]
        if start <= time_s < end:
            return i, overlay
    return max(0, last_idx), None


# ── frame building / rendering ─────────────────────────────────────────────

def _build_frames(slides: list[dict], duration: float, fps: int,
                  out_w: int, out_h: int, z_factor: float) -> list[tuple]:
    frames = []
    cur_t = 0.0

    for i, slide in enumerate(slides):
        start_t = slide["start_time"]
        end_t = slide["end_time"]
        next_start = slides[i + 1]["start_time"] if i + 1 < len(slides) else duration

        trans_secs = 0.0
        gap = max(0.0, next_start - cur_t)
        if gap > 0:
            trans_secs = max(0.15, min(0.9, gap * 0.5))

        dwell_end = max(start_t, min(end_t, next_start - trans_secs))

        dwell_frames = max(0, round((dwell_end - cur_t) * fps))
        for _ in range(dwell_frames):
            frames.append(("dwell", i, 1.0, 0.0))

        cur_t = dwell_end

        if i + 1 < len(slides):
            gap = max(0.0, next_start - cur_t)
            trans_secs = max(0.15, min(0.9, gap)) if gap > 0 else 0.15
            trans_frames = max(1, round(trans_secs * fps))

            for k in range(trans_frames):
                t = k / max(trans_frames - 1, 1)
                te = _cubic_ease(t)
                swoop = math.sin(t * math.pi)
                zoom = 1.0 + z_factor * swoop
                frames.append(("trans", i, zoom, te))

            cur_t += trans_secs

    total = round(duration * fps)
    if len(frames) < total:
        last = frames[-1] if frames else ("dwell", 0, 1.0, 0.0)
        frames.extend([last] * (total - len(frames)))
    return frames[:total]


def _render_frame(info: tuple, images: list[Image.Image],
                  out_w: int, out_h: int) -> Image.Image:
    kind, idx, zoom, alpha = info

    if kind == "dwell":
        img = images[idx]
        if zoom != 1.0:
            nw, nh = int(out_w * zoom), int(out_h * zoom)
            img = img.resize((nw, nh), Image.LANCZOS)
            left = (nw - out_w) // 2
            top = (nh - out_h) // 2
            img = img.crop((left, top, left + out_w, top + out_h))
        return img

    # transition: alpha-blend outgoing (idx) and incoming (idx+1) with zoom
    out_img = images[idx]
    in_img = images[idx + 1]

    if zoom != 1.0:
        nw, nh = int(out_w * zoom), int(out_h * zoom)
        out_img = out_img.resize((nw, nh), Image.LANCZOS)
        in_img = in_img.resize((nw, nh), Image.LANCZOS)
        left = (nw - out_w) // 2
        top = (nh - out_h) // 2
        out_img = out_img.crop((left, top, left + out_w, top + out_h))
        in_img = in_img.crop((left, top, left + out_w, top + out_h))

    alpha = min(1.0, max(0.0, alpha))
    return Image.blend(out_img, in_img, alpha)


def run(project: str):
    cfg = config.load()
    proj = config.project_dir(project)

    slides_data = json.loads((proj / "slides.json").read_text(encoding="utf-8"))
    slides = slides_data["slides"]
    duration = slides_data["total_duration"]

    render_cfg = cfg.get("render", {})
    fps = cfg.get("framerate", 30)
    out_w = cfg["resolution"]["width"]
    out_h = cfg["resolution"]["height"]
    crf = render_cfg.get("crf", 20)
    preset = render_cfg.get("preset", "fast")
    z_factor = render_cfg.get("transition_zoom", 0.08)

    audio_path = proj / "audio.mp3"
    out_path = proj / "output.mp4"

    if audio_path.exists():
        real_dur = _probe_audio_duration(audio_path)
        if real_dur is not None and abs(real_dur - duration) > 0.1:
            print(f"  ⚠ slides duration ({duration:.2f}s) vs actual audio "
                  f"({real_dur:.2f}s) — using real audio length")
            duration = real_dur

    print(f"  🖼  Loading {len(slides)} slide images...")
    images_dir = proj / "images"
    images: list[Image.Image] = []
    for slide in slides:
        sid = slide["id"]
        img_path = images_dir / f"slide_{sid}.png"
        if img_path.exists():
            img = Image.open(img_path).convert("RGB")
        else:
            print(f"  ⚠ slide_{sid}.png missing — using placeholder")
            img = Image.new("RGB", (out_w, out_h), (11, 15, 26))
        images.append(img.resize((out_w, out_h), Image.LANCZOS))

    # ── subtitle layer ──────────────────────────────────────────────────
    text_cfg = cfg.get("text", {})
    subtitle_timeline = []
    if text_cfg.get("enable", False):
        srt_path = proj / "script.srt"
        if srt_path.exists():
            font_path = text_cfg.get("font_bangla",
                          "/system/fonts/NotoSansBengali-VF.ttf")
            font_size = text_cfg.get("font_size", 38)
            segments = srt_mod.parse(srt_path.read_text(encoding="utf-8"))
            print(f"  📝 Pre-rendering {len(segments)} SRT subtitle overlays...")
            subtitle_timeline = _build_subtitle_overlays(
                segments, font_path, font_size, out_w, text_cfg)
        else:
            print(f"  ⚠ No script.srt — skipping subtitles")

    margin_bottom = text_cfg.get("margin_bottom", 60)

    frames = _build_frames(slides, duration, fps, out_w, out_h, z_factor)
    total = len(frames)

    print(f"  🎬 Rendering {total} frames @ {fps}fps ({duration:.1f}s, "
          f"{z_factor:.0%} zoom swoop transitions)…")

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

    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    sub_idx = 0
    have_subs = len(subtitle_timeline) > 0

    for i, info in enumerate(frames):
        frame = _render_frame(info, images, out_w, out_h)

        if have_subs:
            t = i / fps
            sub_idx, sub_overlay = _find_active_subtitle(
                t, subtitle_timeline, sub_idx)
            if sub_overlay is not None:
                if frame.mode != "RGBA":
                    frame = frame.convert("RGBA")
                paste_y = out_h - sub_overlay.height - margin_bottom
                frame.paste(sub_overlay, (0, paste_y), sub_overlay)

        if frame.mode == "RGBA":
            frame = frame.convert("RGB")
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
                  f"{fps_actual:.1f} fps — ETA {remaining / 60:.1f} min")

    proc.stdin.close()
    proc.wait()

    stderr_out = proc.stderr.read().decode(errors="ignore")
    if proc.returncode != 0:
        print(f"  ✗ FFmpeg exited with code {proc.returncode}")
        for line in stderr_out.strip().splitlines()[-8:]:
            print(f"    {line}")
        return

    size_mb = out_path.stat().st_size / 1_048_576
    print(f"  ✓ output.mp4 ({size_mb:.1f} MB)")
