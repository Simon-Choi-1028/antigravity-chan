"""
Build authentic pure black-and-white Japanese Gekkiga / Seinen manga ink assets
for `models/antigravity-gekkiga/`:
  - normal.png (720x720 RGBA, solid waist flush on y = 719)
  - panic.png  (720x720 RGBA, solid waist flush on y = 719)
  - halo.png   (320x96  RGBA, calligraphic sumi-brush ink halo)
  - meta.json  (normalized face/eye/mouth/hair coordinates for 2.5D SimpleMesh rig)

Converts source green-screen Gekkiga portraits to stark pure B&W sumi-ink (#090a0f)
on manga paper white (#fcfcfa) with solid beta blacks, dense 45/135 deg kakeami
crosshatching, 60 deg parallel G-pen hatching, fine contour hatching, and zero
green spill or muddy grey wash.

Usage:
  .venv\\Scripts\\python.exe tools/build_gekkiga_assets.py --normal <path> --panic <path> [--stamp-stars]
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
OUT_DIR = ROOT / "models" / "antigravity-gekkiga"

INK = np.array([9, 10, 15], dtype=np.uint8)
PAPER = np.array([252, 252, 250], dtype=np.uint8)
SIZE = 720


def _erode_binary(mask: np.ndarray, iters: int = 1) -> np.ndarray:
    if HAS_SCIPY:
        return ndimage.binary_erosion(mask, iterations=iters)
    im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    for _ in range(iters):
        im = im.filter(ImageFilter.MinFilter(3))
    return np.array(im) > 127


def _dilate_binary(mask: np.ndarray, size: int = 3) -> np.ndarray:
    if HAS_SCIPY:
        yy, xx = np.ogrid[-size:size + 1, -size:size + 1]
        struct = (xx * xx + yy * yy) <= size * size
        return ndimage.binary_dilation(mask, structure=struct)
    im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    im = im.filter(ImageFilter.MaxFilter(size * 2 + 1))
    return np.array(im) > 127


def _largest_component(mask: np.ndarray) -> np.ndarray:
    if not HAS_SCIPY:
        return mask
    lbl, num = ndimage.label(mask)
    if num <= 1:
        return mask
    counts = np.bincount(lbl.ravel())
    counts[0] = 0
    keep = counts.argmax()
    # Keep primary body + nearby sweat drops within large components (> 0.15% area)
    min_area = max(120, int(mask.size * 0.001))
    good = (counts >= min_area)
    good[0] = False
    good[keep] = True
    return good[lbl]


def chroma_key_extract(img: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """Return (RGB uint8, alpha bool) cleanly matted from #00FF00 green background."""
    rgb = np.array(img.convert("RGB"))
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)

    # Strong green screen detection
    is_green = (g > np.maximum(r, b) + 26.0) & (g > 90.0)
    fg = ~is_green
    fg = _largest_component(fg)
    # Remove 1px green halo rim inside foreground boundary (keep enclosed arm gaps transparent!)
    fg_clean = _erode_binary(fg, iters=1)
    return rgb, fg_clean


def to_pure_gekkiga_ink(rgb: np.ndarray, alpha_mask: np.ndarray) -> np.ndarray:
    """Convert matted portrait to pure B&W sumi-ink + multi-angle G-pen crosshatching."""
    h, w, _ = rgb.shape
    # Neutralize any green spill before luminance extraction
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)
    g_despill = np.minimum(g, 0.55 * r + 0.45 * b + 12.0)

    lum = 0.299 * r + 0.587 * g_despill + 0.114 * b
    lum_img = Image.fromarray(np.clip(lum, 0, 255).astype(np.uint8), mode="L")

    # Multi-scale high-pass edge / G-pen ink stroke detection
    blur_sm = np.array(lum_img.filter(ImageFilter.GaussianBlur(radius=1.4)), dtype=np.float32)
    blur_md = np.array(lum_img.filter(ImageFilter.GaussianBlur(radius=3.5)), dtype=np.float32)
    local_dark_sm = blur_sm - lum
    local_dark_md = blur_md - lum

    # Organic hand-inked wave distortion so crosshatching feels like real G-pen nibs
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    wob1 = 0.95 * np.sin(xx * 0.031 + yy * 0.023) + 0.45 * np.sin(yy * 0.071)
    wob2 = 0.95 * np.cos(xx * 0.027 - yy * 0.035) + 0.45 * np.cos(xx * 0.067)

    # Hatch patterns (True = black ink line)
    # 1. Primary 45 deg diagonal G-pen stroke
    p_45 = np.abs(((xx + yy + wob1) % 5.6) - 2.8)
    # 2. Secondary 135 deg cross-stroke (kakeami)
    p_135 = np.abs(((xx - yy + wob2) % 5.6) - 2.8)
    # 3. 60 deg parallel manga shading
    p_60 = np.abs(((xx * 0.866 + yy * 0.5 + wob1) % 5.4) - 2.7)
    # 4. Fine sparse contour hatching
    p_fine = np.abs(((xx * 0.5 - yy * 0.866 + wob2) % 7.2) - 3.6)

    # Start pure stark manga paper white
    is_ink = np.zeros((h, w), dtype=bool)

    # Preserve every crisp existing G-pen line, lash, hair strand, knuckle
    is_ink |= (local_dark_sm > 13.0) & (lum < 210.0)
    is_ink |= (local_dark_md > 26.0) & (lum < 195.0)

    # Solid sumi-ink beta fills
    is_ink |= (lum < 68.0)

    # Dense dual crosshatching (kakeami)
    m_dense = (lum >= 68.0) & (lum < 126.0)
    is_ink |= m_dense & ((p_45 < 0.72) | (p_135 < 0.65))

    # Medium parallel hatching
    m_med = (lum >= 126.0) & (lum < 170.0)
    is_ink |= m_med & (p_60 < 0.55)

    # Fine sparse cheek/contour hatching
    m_light = (lum >= 170.0) & (lum < 198.0)
    is_ink |= m_light & (p_fine < 0.36)

    # Crisp 2.5px outer sumi-ink silhouette border (excluding bottom flush row y >= h - 3)
    dilated = _dilate_binary(alpha_mask, size=2)
    outer_border = dilated & (~alpha_mask)
    outer_border[h - 3 :, :] = False
    final_alpha = alpha_mask | outer_border

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    # Fill character interior pure paper white first, then lay pure sumi ink
    rgba[final_alpha, :3] = PAPER
    rgba[alpha_mask & is_ink, :3] = INK
    rgba[outer_border, :3] = INK
    rgba[final_alpha, 3] = 255
    return rgba


def _draw_ink_star4(draw: ImageDraw.ImageDraw, cx: float, cy: float, r_out: float, r_in: float) -> None:
    pts = []
    for k in range(8):
        ang = k * (np.pi / 4.0) - np.pi / 2.0
        r = r_out if k % 2 == 0 else r_in
        pts.append((cx + np.cos(ang) * r, cy + np.sin(ang) * r))
    # Bold black ink outline + sharp white inner highlight with black inner hatching slash
    draw.polygon(pts, fill=(252, 252, 250, 255), outline=(9, 10, 15, 255), width=3)
    draw.line([(cx - r_out * 0.45, cy), (cx + r_out * 0.45, cy)], fill=(9, 10, 15, 255), width=2)
    draw.line([(cx, cy - r_out * 0.45), (cx, cy + r_out * 0.45)], fill=(9, 10, 15, 255), width=2)


def preserve_hand_ink(rgb: np.ndarray, alpha_mask: np.ndarray) -> np.ndarray:
    """Preserve real hand-drawn G-pen ink lines & crosshatching cleanly in pure B&W."""
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)
    g_despill = np.minimum(g, 0.55 * r + 0.45 * b + 10.0)
    lum = 0.299 * r + 0.587 * g_despill + 0.114 * b

    # Clean S-curve levels so paper highlights snap to pure #fcfcfa white,
    # sumi blacks snap to #090a0f, and fine G-pen crosshatch strokes stay razor crisp!
    norm = np.clip((lum - 38.0) / (228.0 - 38.0), 0.0, 1.0)
    crisp = np.where(norm < 0.48, 0.5 * np.power(norm / 0.48, 1.35), 1.0 - 0.5 * np.power((1.0 - norm) / 0.52, 1.45))

    # Crisp 2px outer black ink edge only on clean side/top boundaries (not y >= h - 3)
    h, w, _ = rgb.shape
    dilated = _dilate_binary(alpha_mask, size=1)
    outer_border = dilated & (~alpha_mask)
    outer_border[h - 3 :, :] = False
    final_alpha = alpha_mask | outer_border

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    for ch in range(3):
        val = INK[ch] + (PAPER[ch] - INK[ch]) * crisp
        rgba[alpha_mask, ch] = np.clip(val[alpha_mask], 0, 255).astype(np.uint8)
    rgba[outer_border, :3] = INK
    rgba[final_alpha, 3] = 255
    return rgba


def frame_flush_bottom(rgba: np.ndarray, top_margin_frac: float = 0.14, stamp_stars: bool = False, snap_bw: bool = True) -> Image.Image:
    """Crop tightly around character and frame waist flush on y = SIZE - 1."""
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
    py = SIZE - nh  # DEAD-FLUSH on y = SIZE - 1!
    canvas.alpha_composite(resized, (px, py))

    arr = np.array(canvas)
    vis = arr[..., 3] > 96
    arr[..., 3] = np.where(vis, 255, 0).astype(np.uint8)
    if snap_bw:
        lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
        arr[vis & (lum < 138), :3] = INK
        arr[vis & (lum >= 138), :3] = PAPER

    out = Image.fromarray(arr, mode="RGBA")
    if stamp_stars:
        draw = ImageDraw.Draw(out, "RGBA")
        _draw_ink_star4(draw, SIZE * 0.395, SIZE * 0.265, 22, 6.5)
        _draw_ink_star4(draw, SIZE * 0.365, SIZE * 0.305, 14, 4.2)
    return out


def build_sumi_halo(out_path: Path) -> None:
    """Create calligraphic dry-brush sumi-ink halo sprite (320x96 RGBA)."""
    W, H = 320, 96
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, "RGBA")
    cx, cy = W / 2.0, H / 2.0

    # Sweeping multi-stroke dry-brush sumi-ink halo ellipses
    rng = np.random.default_rng(42)
    for stroke_idx in range(4):
        rx = 128 + stroke_idx * 1.8 - 2.0
        ry = 24 + stroke_idx * 0.8 - 1.0
        pts = []
        steps = 120
        for i in range(steps + 1):
            ang = (i / steps) * 2.0 * np.pi
            jit = rng.normal(0.0, 0.75)
            pts.append((cx + np.cos(ang) * (rx + jit), cy + np.sin(ang) * (ry + jit * 0.5)))
        width = 7 if stroke_idx == 0 else (4 if stroke_idx == 1 else 2)
        color = (9, 10, 15, 255) if stroke_idx < 2 else (252, 252, 250, 255)
        if stroke_idx == 2:
            # Crisp stark white inner core line carved inside the black brush halo
            pts_c = [(cx + np.cos(i / steps * 2 * np.pi) * 126, cy + np.sin(i / steps * 2 * np.pi) * 22) for i in range(steps + 1)]
            draw.line(pts_c, fill=(252, 252, 250, 255), width=4)
        else:
            draw.line(pts, fill=color, width=width)

    # Outer razor-thin G-pen echo ring + dramatic ink bristle ticks
    draw.ellipse((cx - 138, cy - 30, cx + 138, cy + 30), outline=(9, 10, 15, 255), width=2)
    for ang_deg in (-155, -28, 22, 160):
        ang = np.deg2rad(ang_deg)
        x0 = cx + np.cos(ang) * 140
        y0 = cy + np.sin(ang) * 29
        x1 = cx + np.cos(ang) * 155
        y1 = cy + np.sin(ang) * 35
        draw.line([(x0, y0), (x1, y1)], fill=(9, 10, 15, 255), width=2)
    for _ in range(14):
        ang = rng.uniform(0, 2 * np.pi)
        r_mul = rng.uniform(1.04, 1.13)
        sx = cx + np.cos(ang) * 130 * r_mul
        sy = cy + np.sin(ang) * 24 * r_mul
        sr = float(rng.uniform(1.2, 2.8))
        draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(9, 10, 15, 255))

    img.save(out_path)
    print(f"Wrote {out_path} ({W}x{H})")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--normal", required=True)
    p.add_argument("--panic", required=True)
    p.add_argument("--stamp-stars", action="store_true")
    p.add_argument("--preserve-ink", action="store_true")
    args = p.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, src_path in (("normal", Path(args.normal)), ("panic", Path(args.panic))):
        src = Image.open(src_path)
        rgb, fg = chroma_key_extract(src)
        if args.preserve_ink:
            inked = preserve_hand_ink(rgb, fg)
            framed = frame_flush_bottom(inked, top_margin_frac=0.14, stamp_stars=args.stamp_stars, snap_bw=False)
        else:
            inked = to_pure_gekkiga_ink(rgb, fg)
            framed = frame_flush_bottom(inked, top_margin_frac=0.14, stamp_stars=args.stamp_stars, snap_bw=True)
        out = OUT_DIR / f"{key}.png"
        framed.save(out)
        print(f"Wrote {out} from {src_path.name} ({framed.size})")

    build_sumi_halo(OUT_DIR / "halo.png")

    meta = {
        "size": SIZE,
        "normal": {
            "faceCenter": [0.49, 0.37],
            "eyeL": [0.44, 0.35],
            "eyeR": [0.54, 0.35],
            "mouth": [0.49, 0.44],
            "hairL": [0.30, 0.35],
            "hairR": [0.64, 0.35],
            "haloOffsetY": -132,
        },
        "panic": {
            "faceCenter": [0.49, 0.38],
            "eyeL": [0.43, 0.36],
            "eyeR": [0.55, 0.36],
            "mouth": [0.49, 0.49],
            "hairL": [0.27, 0.36],
            "hairR": [0.71, 0.36],
            "haloOffsetY": -130,
        },
    }
    (OUT_DIR / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'meta.json'}")


if __name__ == "__main__":
    main()
