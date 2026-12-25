"""
Chroma-key + edge-floodfill background removal and sprite processor
for Antigravity-chan 2D, Pixel Art, and Gekkiga sprites.
"""
from __future__ import annotations

import json
import sys
from collections import deque
from pathlib import Path
import numpy as np
from PIL import Image


def remove_chroma_bg(
    img: Image.Image,
    key_color: str = "auto",
    tolerance: float = 78.0,
    softness: float = 34.0,
    despill: bool = True,
    is_pixel_art: bool = False,
) -> Image.Image:
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.float32)
    h, w, _ = arr.shape
    rgb = arr[:, :, :3]

    # Sample border pixels to automatically detect exact background chroma color
    border = np.concatenate([
        rgb[0, :, :],
        rgb[-1, :, :],
        rgb[:, 0, :],
        rgb[:, -1, :],
    ], axis=0)
    bg_rgb = np.median(border, axis=0)

    if key_color == "magenta":
        # Ensure we bias towards magenta if border is noisy
        if bg_rgb[0] > 150 and bg_rgb[2] > 150 and bg_rgb[1] < 120:
            pass
        else:
            bg_rgb = np.array([255.0, 0.0, 255.0], dtype=np.float32)
    elif key_color == "green":
        if bg_rgb[1] > 150 and bg_rgb[0] < 140 and bg_rgb[2] < 140:
            pass
        else:
            bg_rgb = np.array([0.0, 255.0, 0.0], dtype=np.float32)

    # Color distance to background
    diff = rgb - bg_rgb
    dist = np.sqrt(np.sum(diff * diff, axis=2))

    # Flood-fill from image border so interior matching colors are preserved!
    hard_mask = dist < (tolerance + softness)
    visited = np.zeros((h, w), dtype=bool)
    bg_connected = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    for x in range(w):
        for y in (0, h - 1):
            if hard_mask[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if hard_mask[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        bg_connected[cy, cx] = True
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and hard_mask[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    # Also remove enclosed pure-chroma holes (e.g. between arm and body)
    pure_chroma = dist < (tolerance * 0.72)
    remove_region = bg_connected | pure_chroma

    alpha = arr[:, :, 3].copy()
    if is_pixel_art:
        alpha[remove_region] = 0.0
    else:
        # Smooth alpha ramp on the edge of the background region
        t = np.clip((dist - tolerance) / max(softness, 1.0), 0.0, 1.0)
        edge_alpha = np.where(remove_region, t * 255.0, alpha)
        alpha = np.minimum(alpha, edge_alpha)

        # Despill: suppress magenta or green fringe on semi-transparent & boundary pixels
        if despill:
            # Dilate transparent mask by 2px to detect fringe pixels
            trans = alpha < 245
            fringe = trans.copy()
            for _ in range(2):
                padded = np.pad(fringe, 1, mode="constant", constant_values=False)
                fringe = (
                    padded[:-2, 1:-1]
                    | padded[2:, 1:-1]
                    | padded[1:-1, :-2]
                    | padded[1:-1, 2:]
                    | fringe
                )
            fringe = fringe & (alpha > 0)
            r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
            if bg_rgb[1] > bg_rgb[0] + 40 and bg_rgb[1] > bg_rgb[2] + 40:
                # Green despill
                max_rb = np.maximum(r, b)
                g_new = np.where(fringe & (g > max_rb), max_rb, g)
                rgb[:, :, 1] = g_new
            elif bg_rgb[0] > bg_rgb[1] + 40 and bg_rgb[2] > bg_rgb[1] + 40:
                # Magenta despill
                avg_g = g
                r_excess = np.maximum(0.0, r - avg_g)
                b_excess = np.maximum(0.0, b - avg_g)
                magenta_amt = np.minimum(r_excess, b_excess)
                mask_m = fringe & (magenta_amt > 25)
                rgb[:, :, 0] = np.where(mask_m, r - magenta_amt * 0.65, r)
                rgb[:, :, 2] = np.where(mask_m, b - magenta_amt * 0.65, b)

    out = np.zeros_like(arr, dtype=np.uint8)
    out[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(alpha, 0, 255).astype(np.uint8)
    result = Image.fromarray(out, mode="RGBA")

    # Trim transparent bounding box with a small padding
    bbox = result.getbbox()
    if bbox:
        pad = 8
        x0 = max(0, bbox[0] - pad)
        y0 = max(0, bbox[1] - pad)
        x1 = min(w, bbox[2] + pad)
        y1 = min(h, bbox[3] + pad)
        result = result.crop((x0, y0, x1, y1))

    # Resize to a crisp display-friendly height (preserving aspect ratio)
    max_dim = 512 if not is_pixel_art else 384
    rw, rh = result.size
    if max(rw, rh) > max_dim:
        scale = max_dim / max(rw, rh)
        new_size = (max(1, int(rw * scale)), max(1, int(rh * scale)))
        if is_pixel_art:
            # Downscale to crisp 96px pixel grid then upscale nearest for authentic pixels
            small_h = 96
            small_w = max(1, int(rw * (small_h / rh)))
            small = result.resize((small_w, small_h), Image.Resampling.NEAREST)
            result = small.resize((small_w * 4, small_h * 4), Image.Resampling.NEAREST)
        else:
            result = result.resize(new_size, Image.Resampling.LANCZOS)

    return result


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    raw_dir = root / "assets" / "raw"
    models_dir = root / "models"

    jobs = [
        ("anime_happy.png", "anime-2d", "happy.png", "magenta", False),
        ("anime_explain.png", "anime-2d", "explain.png", "magenta", False),
        ("anime_panic.png", "anime-2d", "panic.png", "magenta", False),
        ("anime_climb.png", "anime-2d", "climb.png", "magenta", False),
        ("pixel_happy.png", "pixel-retro", "happy.png", "green", True),
        ("pixel_talk.png", "pixel-retro", "explain.png", "green", True),
        ("gekkiga_heroic.png", "gekkiga-manga", "happy.png", "green", False),
        ("gekkiga_shock.png", "gekkiga-manga", "panic.png", "green", False),
    ]

    results = []
    for raw_name, model_id, out_name, key_col, is_px in jobs:
        src = raw_dir / raw_name
        if not src.exists():
            print(f"[SKIP] Missing {src}")
            continue
        dst_dir = models_dir / model_id
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / out_name
        img = Image.open(src)
        cleaned = remove_chroma_bg(
            img,
            key_color=key_col,
            tolerance=84.0 if not is_px else 95.0,
            softness=36.0 if not is_px else 10.0,
            despill=not is_px,
            is_pixel_art=is_px,
        )
        cleaned.save(dst, "PNG")
        results.append({"src": str(src), "dst": str(dst), "size": list(cleaned.size)})
        print(f"[OK] {raw_name} -> {model_id}/{out_name} {cleaned.size}")

    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
