"""pipeline/capture.py — godslide.html → godslide.png via Playwright.

Robust version:
  • Intercepts Google Fonts requests and fulfils them locally (no network
    needed), so networkidle is never blocked by external CDN traffic.
  • Falls back from networkidle → load → domcontentloaded gracefully.
  • Splits huge canvases into horizontal strips and stitches them with
    Pillow, working around Playwright / Chrome's ~16 384 px height cap.
  • Retries the whole screenshot up to MAX_RETRIES times on any error.
  • Honours capture.font_wait_ms from config.json (extra sleep for custom
    @font-face / animation settle time).
"""
from __future__ import annotations

import asyncio
import json
import math
import tempfile
from pathlib import Path
from typing import Optional

from core import config

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MAX_RETRIES   = 3
RETRY_DELAY_S = 2.0
# Chrome / Playwright hard cap on canvas / viewport height.
# Strip height must be strictly below this value.
CHROME_MAX_HEIGHT = 16_000
# Timeout (ms) for each Playwright wait call
WAIT_TIMEOUT_MS = 30_000


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

async def _wait_for_page(page, wait_ms: int) -> None:
    """Try progressively relaxed load-state waits, then sleep for fonts."""
    for state in ("networkidle", "load", "domcontentloaded"):
        try:
            await page.wait_for_load_state(state, timeout=WAIT_TIMEOUT_MS)
            break
        except Exception:
            # networkidle is the most likely to fail (Google Fonts CDN); keep going
            pass
    # Extra sleep so @font-face / CSS animations have time to settle
    if wait_ms > 0:
        await asyncio.sleep(wait_ms / 1000)


async def _intercept_fonts(route, request):
    """
    Route handler: return an empty 200 for Google Fonts CSS/woff2 requests
    so the browser never tries to hit the network from a file:// page.
    This prevents networkidle from hanging forever waiting for font CDN
    responses that may be blocked, slow, or rate-limited.
    """
    url = request.url
    if "fonts.googleapis.com" in url or "fonts.gstatic.com" in url:
        # Return a valid but empty CSS / binary body so the browser is happy.
        content_type = "text/css" if "googleapis.com" in url else "font/woff2"
        await route.fulfill(status=200, content_type=content_type, body=b"")
    else:
        await route.continue_()


async def _screenshot_strip(
    page,
    out_path: Path,
    width: int,
    y_offset: int,
    strip_height: int,
) -> None:
    """Screenshot one horizontal strip of the page."""
    await page.screenshot(
        path=str(out_path),
        full_page=False,
        clip={"x": 0, "y": y_offset, "width": width, "height": strip_height},
    )


async def _screenshot_full(
    html_path: Path,
    out_path: Path,
    width: int,
    height: int,
    wait_ms: int,
) -> None:
    """
    Core screenshot routine.

    For canvases taller than CHROME_MAX_HEIGHT the slide is rendered in
    horizontal strips, each at most CHROME_MAX_HEIGHT pixels tall, then
    stitched together with Pillow.
    """
    from playwright.async_api import async_playwright

    n_strips = math.ceil(height / CHROME_MAX_HEIGHT)
    strip_h  = math.ceil(height / n_strips)  # equal-sized strips

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            args=[
                "--disable-web-security",          # allow file:// → network
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                # Allow huge off-screen canvas/textures
                "--enable-gpu-rasterization",
                "--force-color-profile=srgb",
            ]
        )

        if n_strips == 1:
            # ── Simple case: fits in a single viewport ───────────────────
            context = await browser.new_context(
                viewport={"width": width, "height": height}
            )
            page = await context.new_page()
            await page.route("**/*", _intercept_fonts)
            await page.goto(f"file:///{html_path.resolve().as_posix()}")
            await _wait_for_page(page, wait_ms)
            await page.screenshot(
                path=str(out_path),
                full_page=False,
                clip={"x": 0, "y": 0, "width": width, "height": height},
            )
        else:
            # ── Strip mode: stitch strips with Pillow ────────────────────
            try:
                from PIL import Image  # type: ignore
            except ImportError:
                raise RuntimeError(
                    "Pillow is required for strip-mode capture of canvases "
                    f"taller than {CHROME_MAX_HEIGHT}px. "
                    "Run:  pip install Pillow"
                )

            print(
                f"  🔀  Canvas {width}×{height}px exceeds Chrome's height cap — "
                f"capturing {n_strips} strips of {strip_h}px and stitching."
            )

            context = await browser.new_context(
                viewport={"width": width, "height": strip_h}
            )
            page = await context.new_page()
            await page.route("**/*", _intercept_fonts)
            await page.goto(f"file:///{html_path.resolve().as_posix()}")
            await _wait_for_page(page, wait_ms)

            with tempfile.TemporaryDirectory() as tmp:
                strip_paths: list[Path] = []
                for i in range(n_strips):
                    y_start   = i * strip_h
                    actual_h  = min(strip_h, height - y_start)

                    # Scroll the page so the desired strip is in view
                    await page.evaluate(f"window.scrollTo(0, {y_start})")
                    await asyncio.sleep(0.1)  # let rendering catch up

                    strip_file = Path(tmp) / f"strip_{i:04d}.png"
                    await page.screenshot(
                        path=str(strip_file),
                        full_page=False,
                        clip={
                            "x": 0,
                            "y": y_start,
                            "width": width,
                            "height": actual_h,
                        },
                    )
                    strip_paths.append(strip_file)
                    print(f"      strip {i+1}/{n_strips} captured (y={y_start}…{y_start+actual_h})")

                # Stitch
                print("  🧵  Stitching strips…")
                canvas_img = Image.new("RGB", (width, height))
                y_cursor = 0
                for sp in strip_paths:
                    strip_img = Image.open(sp)
                    canvas_img.paste(strip_img, (0, y_cursor))
                    y_cursor += strip_img.height
                    strip_img.close()
                canvas_img.save(str(out_path), "PNG", compress_level=1)
                canvas_img.close()

        await browser.close()


async def _screenshot_with_retry(
    html_path: Path,
    out_path: Path,
    width: int,
    height: int,
    wait_ms: int,
) -> None:
    last_exc: Optional[Exception] = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            await _screenshot_full(html_path, out_path, width, height, wait_ms)
            return
        except Exception as exc:
            last_exc = exc
            if attempt < MAX_RETRIES:
                print(
                    f"  ⚠  Screenshot attempt {attempt}/{MAX_RETRIES} failed "
                    f"({type(exc).__name__}: {exc}). "
                    f"Retrying in {RETRY_DELAY_S}s…"
                )
                await asyncio.sleep(RETRY_DELAY_S)
            else:
                print(
                    f"  ✗  All {MAX_RETRIES} screenshot attempts failed. "
                    f"Last error: {exc}"
                )
    raise last_exc  # re-raise after exhausting retries


# ---------------------------------------------------------------------------
# Public entry point (called by run.py)
# ---------------------------------------------------------------------------

def run(project: str) -> None:
    cfg  = config.load()
    proj = config.project_dir(project)
    meta = json.loads((proj / "godslide_meta.json").read_text(encoding="utf-8"))

    canvas  = meta["canvas"]
    width   = canvas["width"]
    height  = canvas["height"]
    wait_ms = cfg["capture"].get("font_wait_ms", 3000)

    html_path = proj / "godslide.html"
    out_path  = proj / "godslide.png"

    print(f"  📸 Screenshotting {width}×{height}px (waiting {wait_ms}ms for fonts)…")
    asyncio.run(
        _screenshot_with_retry(html_path, out_path, width, height, wait_ms)
    )

    size_mb = out_path.stat().st_size / 1_048_576
    print(f"  ✓  godslide.png ({size_mb:.1f} MB)")