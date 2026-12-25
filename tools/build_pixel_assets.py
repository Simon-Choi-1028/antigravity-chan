"""
Build true integer-grid pixel-art sprite previews for `models/antigravity-pixel/`
from Nano Banana pixel-art concept sheets (clean #00FF00 matte + outer 2px rim
despill + exact nearest-neighbor quantization onto a 90x90 dot grid, 1 dot = 4x4 px
on 360x360 canvas, waist flush on y = 89).

Usage:
  .venv\\Scripts\\python.exe tools/build_pixel_assets.py --a <path> [--b <path>]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

try:
    from scipy import ndimage
    HAS_SCIPY = True
except Exception:
    HAS_SCIPY = False

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "models" / "antigravity-pixel"
GRID = 90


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
    min_area = max(80, int(mask.size * 0.0008))
    good = counts >= min_area
    good[0] = False
    good[keep] = True
    return good[lbl]


def to_pixel_grid(src_path: Path, grid: int = GRID, palette_colors: int = 28) -> Image.Image:
    src = Image.open(src_path).convert("RGB")
    rgb = np.array(src)
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)

    # Strict pure #00FF00 chroma-key so bright cyan/aqua hairpins & halo never get eaten!
    is_green = (g > 140.0) & (r < 115.0) & (b < 115.0) & (g > np.maximum(r, b) + 55.0)
    fg = _largest_keep(~is_green)
    fg_clean = _erode(fg, iters=1)

    # Despill ONLY strong pure-green spill on the outer 1px rim (preserve cyan aqua hue!)
    inner = _erode(fg_clean, iters=1)
    rim = fg_clean & (~inner)
    out_rgb = rgb.copy()
    if rim.any():
        is_green_rim = rim & (g > r + 40.0) & (g > b + 40.0)
        if is_green_rim.any():
            max_rb = np.maximum(r, b)
            out_rgb[..., 1][is_green_rim] = np.clip(max_rb + 4.0, 0, 255).astype(np.uint8)[is_green_rim]

    ys, xs = np.where(fg_clean)
    if len(ys) == 0:
        raise RuntimeError(f"Empty foreground in {src_path}")
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())

    rgba = np.zeros((rgb.shape[0], rgb.shape[1], 4), dtype=np.uint8)
    rgba[..., :3] = out_rgb
    rgba[..., 3] = np.where(fg_clean, 255, 0).astype(np.uint8)
    crop = Image.fromarray(rgba[y0 : y1 + 1, x0 : x1 + 1], mode="RGBA")

    cw, ch = crop.size
    avail_h = grid - 2
    avail_w = grid - 4
    scale = min(avail_h / max(1, ch), avail_w / max(1, cw))
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))

    # Box/nearest downscale onto exact integer dot grid, hard binary alpha!
    small = crop.resize((nw, nh), Image.Resampling.NEAREST)
    s_arr = np.array(small)
    vis = s_arr[..., 3] > 128

    # Quantize RGB palette cleanly (no dithering) so colors stay flat pixel-art clusters
    tmp_rgb = Image.fromarray(s_arr[..., :3], mode="RGB")
    q_rgb = tmp_rgb.quantize(colors=palette_colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    q_arr = np.array(q_rgb)

    out_small = np.zeros((nh, nw, 4), dtype=np.uint8)
    out_small[vis, :3] = q_arr[vis]
    out_small[vis, 3] = 255

    canvas = Image.new("RGBA", (grid, grid), (0, 0, 0, 0))
    px = (grid - nw) // 2
    py = grid - nh  # DEAD-FLUSH on y = GRID - 1!
    canvas.alpha_composite(Image.fromarray(out_small, mode="RGBA"), (px, py))
    return canvas


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--a", required=True)
    p.add_argument("--b", default=None)
    args = p.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    im_a = to_pixel_grid(Path(args.a), grid=90, palette_colors=32)
    out_a = OUT_DIR / "concept_a.png"
    im_a.save(out_a)
    print(f"Wrote {out_a} ({im_a.size})")

    if args.b:
        im_b = to_pixel_grid(Path(args.b), grid=64, palette_colors=24)
        out_b = OUT_DIR / "concept_b.png"
        im_b.save(out_b)
        print(f"Wrote {out_b} ({im_b.size})")


if __name__ == "__main__":
    main()
