"""
Build 2.2-head SD Chibi Anime assets for any sister mascot (`models/<sister>-sd/`):
  - normal.png (720x720 RGBA, solid waist flush on y = 719, headroom for floating halo)
  - panic.png  (720x720 RGBA, solid waist flush on y = 719; auto-synthesized with comic
                gloom + sweat drops if --panic is omitted!)
  - meta.json  (normalized face/eye/mouth/hair coordinates for PixiJS SimpleMesh rig)

Usage:
  .venv\\Scripts\\python.exe tools/build_sd_assets.py --out-dir models/antigravity-sd --normal <path> [--panic <path>]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

try:
    from scipy import ndimage
    HAS_SCIPY = True
except Exception:
    HAS_SCIPY = False

ROOT = Path(__file__).resolve().parent.parent
SIZE = 720


def _erode(mask: np.ndarray, iters: int = 1) -> np.ndarray:
    if HAS_SCIPY:
        return ndimage.binary_erosion(mask, iterations=iters)
    im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    for _ in range(iters):
        im = im.filter(ImageFilter.MinFilter(3))
    return np.array(im) > 127


def _largest_keep(mask: np.ndarray) -> np.ndarray:
    if not HAS_SCIPY:
        return mask
    lbl, num = ndimage.label(mask)
    if num <= 1:
        return mask
    counts = np.bincount(lbl.ravel())
    counts[0] = 0
    keep = counts.argmax()
    min_area = max(90, int(mask.size * 0.0008))
    good = counts >= min_area
    good[0] = False
    good[keep] = True
    return good[lbl]


def extract_and_despill(img: Image.Image) -> np.ndarray:
    """Chroma-key #00FF00 cleanly and despill ONLY a 2px outer rim so cyan/mint eyes & hair stay vivid."""
    rgb = np.array(img.convert("RGB"))
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)

    is_green = (g > np.maximum(r, b) + 28.0) & (g > 85.0)
    fg = _largest_keep(~is_green)
    fg_clean = _erode(fg, iters=1)

    # Outer 2px rim despill ONLY (keeps interior cyan/emerald hair & eyes 100% untouched!)
    inner = _erode(fg_clean, iters=2)
    rim = fg_clean & (~inner)
    out_rgb = rgb.copy()
    if rim.any():
        max_rb = np.maximum(r, b)
        out_rgb[..., 1][rim] = np.clip(np.minimum(g, max_rb + 6.0), 0, 255).astype(np.uint8)[rim]

    rgba = np.zeros((rgb.shape[0], rgb.shape[1], 4), dtype=np.uint8)
    rgba[..., :3] = out_rgb
    rgba[..., 3] = np.where(fg_clean, 255, 0).astype(np.uint8)
    return rgba


def frame_flush_bottom(rgba: np.ndarray, top_margin_frac: float = 0.17) -> Image.Image:
    ys, xs = np.where(rgba[..., 3] > 128)
    if len(ys) == 0:
        return Image.fromarray(rgba, mode="RGBA").resize((SIZE, SIZE), Image.Resampling.LANCZOS)

    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    crop = Image.fromarray(rgba[y0 : y1 + 1, x0 : x1 + 1], mode="RGBA")
    cw, ch = crop.size
    avail_h = int(SIZE * (1.0 - top_margin_frac))
    avail_w = int(SIZE * 0.94)
    scale = min(avail_h / max(1, ch), avail_w / max(1, cw))
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))

    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    px = (SIZE - nw) // 2
    py = SIZE - nh  # DEAD-FLUSH on bottom row y = 719!
    canvas.alpha_composite(resized, (px, py))
    return canvas


def synthesize_panic(normal_im: Image.Image) -> Image.Image:
    """Add comic pale-blue forehead gloom lines + crisp anime sweat drops onto normal SD sprite."""
    im = normal_im.copy().convert("RGBA")
    arr = np.array(im)
    alpha = arr[..., 3]

    # Subtle comic gloom tint over upper face/bangs (y = 0.24..0.52)
    yy = np.linspace(0.0, 1.0, SIZE, dtype=np.float32)[:, None]
    gloom = np.clip((0.52 - np.abs(yy - 0.38) * 3.0), 0.0, 0.28)
    m = (alpha > 100) & (yy > 0.22) & (yy < 0.54)
    for ch, factor in ((0, -28.0), (1, -18.0), (2, 16.0)):
        v = arr[..., ch].astype(np.float32) + gloom * factor * 2.2
        arr[..., ch] = np.where(m, np.clip(v, 0, 255), arr[..., ch]).astype(np.uint8)

    out = Image.fromarray(arr, mode="RGBA")
    draw = ImageDraw.Draw(out, "RGBA")

    def sweat_drop(cx: float, cy: float, rx: float, ry: float) -> None:
        pts = [
            (cx, cy - ry * 1.4),
            (cx + rx * 0.9, cy),
            (cx + rx * 0.7, cy + ry * 0.8),
            (cx, cy + ry),
            (cx - rx * 0.7, cy + ry * 0.8),
            (cx - rx * 0.9, cy),
        ]
        draw.polygon(pts, fill=(175, 240, 255, 245), outline=(45, 58, 92, 255), width=4)
        draw.ellipse((cx - rx * 0.35, cy + ry * 0.1, cx + rx * 0.05, cy + ry * 0.5), fill=(255, 255, 255, 250))

    sweat_drop(SIZE * 0.20, SIZE * 0.33, 14, 18)
    sweat_drop(SIZE * 0.16, SIZE * 0.41, 10, 13)
    sweat_drop(SIZE * 0.81, SIZE * 0.35, 13, 17)
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out-dir", default="models/antigravity-sd")
    p.add_argument("--normal", required=True)
    p.add_argument("--panic", default=None)
    args = p.parse_args()

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    normal_im = frame_flush_bottom(extract_and_despill(Image.open(args.normal)), top_margin_frac=0.17)
    normal_im.save(out_dir / "normal.png")
    print(f"Wrote {out_dir / 'normal.png'} ({normal_im.size})")

    if args.panic:
        panic_im = frame_flush_bottom(extract_and_despill(Image.open(args.panic)), top_margin_frac=0.17)
    else:
        panic_im = synthesize_panic(normal_im)
    panic_im.save(out_dir / "panic.png")
    print(f"Wrote {out_dir / 'panic.png'} ({panic_im.size}, auto={args.panic is None})")

    meta = {
        "size": SIZE,
        "normal": {
            "faceCenter": [0.50, 0.50],
            "eyeL": [0.40, 0.49],
            "eyeR": [0.60, 0.49],
            "mouth": [0.50, 0.60],
            "hairL": [0.22, 0.48],
            "hairR": [0.78, 0.48],
            "haloOffsetY": -136,
        },
        "panic": {
            "faceCenter": [0.50, 0.50],
            "eyeL": [0.40, 0.49],
            "eyeR": [0.60, 0.49],
            "mouth": [0.50, 0.60],
            "hairL": [0.20, 0.48],
            "hairR": [0.80, 0.48],
            "haloOffsetY": -134,
        },
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Wrote {out_dir / 'meta.json'}")


if __name__ == "__main__":
    main()
