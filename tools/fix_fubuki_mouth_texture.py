"""Clean baked mouth patch artifacts in Fubuki Live2D texture_00.png (pure PIL + stdlib).

Fixes two texture defects in the fan-rig `.moc3` atlas inherited by both Shirakami and Kurokami:
1. `ArtMeshFace`: Smoothly blends away the imperfectly erased oval mouth patch and its dark rim
   pixels so they never peek out behind/above the animated open mouth during head turns.
2. `ArtMeshMouthClose`: Clears the opaque pale-white oval band-aid patch (and corner smudge dot)
   to 100% transparent `(0, 0, 0, 0)`, then paints a crisp 4x-supersampled warm-brown anime closed
   smile arc matching `ArtMeshMouthOpen_lip_0` / `ArtMeshMouthOpen_lip_1`.

Idempotent: safe to run repeatedly.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TARGETS = [
    ROOT / "models" / "fubuki-live2d" / "Live 2D.4096" / "texture_00.png",
    ROOT / "models" / "fubuki-kurokami-live2d" / "Live 2D.4096" / "texture_00.png",
]


def _check_perimeter_transparent(px, x0: int, y0: int, x1: int, y1: int) -> None:
    """Ensure `[x0..x1, y0..y1]` perimeter is completely transparent so neighbor islands are untouched."""
    bad: list[tuple[int, int, int]] = []
    for x in range(x0, x1 + 1):
        for y in (y0, y1):
            a = px[x, y][3]
            if a != 0:
                bad.append((x, y, a))
    for y in range(y0 + 1, y1):
        for x in (x0, x1):
            a = px[x, y][3]
            if a != 0:
                bad.append((x, y, a))
    if bad:
        raise RuntimeError(f"ArtMeshMouthClose isolation perimeter not empty: {bad[:5]} (count={len(bad)})")


def _draw_closed_smile_patch(box_w: int, box_h: int, origin_x: int, origin_y: int) -> Image.Image:
    """Render a 4x-supersampled transparent-backed closed-mouth smile arc in atlas coordinates."""
    ss = 4
    canvas = Image.new("RGBA", (box_w * ss, box_h * ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Quadratic Bezier in atlas coordinates centered horizontally inside [3289..3385] (center 3337)
    p0 = (3308.0, 490.2)
    p1 = (3337.0, 495.0)
    p2 = (3366.0, 490.2)
    steps = 64

    def _pt(t: float) -> tuple[float, float]:
        u = 1.0 - t
        ax = u * u * p0[0] + 2.0 * u * t * p1[0] + t * t * p2[0]
        ay = u * u * p0[1] + 2.0 * u * t * p1[1] + t * t * p2[1]
        return (ax - origin_x) * ss, (ay - origin_y) * ss

    # Main warm dark-brown anime lip line matching ArtMeshMouthOpen_lip_0/1 (#5c3a3c)
    for i in range(steps + 1):
        t = i / steps
        cx, cy = _pt(t)
        # Smooth taper: thickest at center (t=0.5), fine at corners (t=0 or t=1)
        arc_s = math.sin(math.pi * t)
        rad = (0.72 + (1.30 - 0.72) * arc_s) * ss
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(92, 58, 60, 236))

    # Subtle upturned smile corner ticks
    for t_end, dx_px, dy_px in ((0.0, -0.9, -0.45), (1.0, 0.9, -0.45)):
        ex, ey = _pt(t_end)
        tx = ex + dx_px * ss
        ty = ey + dy_px * ss
        draw.line([(ex, ey), (tx, ty)], fill=(115, 72, 74, 155), width=max(1, int(round(0.95 * ss))))

    return canvas.resize((box_w, box_h), Image.Resampling.LANCZOS)


def clean_fubuki_mouth_texture(tex_path: Path) -> dict[str, int]:
    """Clean ArtMeshFace mouth-erasure patch and ArtMeshMouthClose white oval in-place."""
    if not tex_path.is_file():
        raise FileNotFoundError(f"Texture not found: {tex_path}")

    im = Image.open(tex_path).convert("RGBA")
    if im.size != (4096, 4096):
        raise ValueError(f"Expected 4096x4096 atlas, got {im.size} for {tex_path}")
    px = im.load()

    # 1) ArtMeshFace baked mouth-patch & dark ghost rim removal (ellipse avoids jawline completely)
    face_modified = 0
    r0 = math.sqrt(0.50)
    for y in range(470, 547):
        tr = 254.0
        tg = 240.0 - max(0.0, y - 476.0) * 0.042
        tb = 231.0 - max(0.0, y - 476.0) * 0.032
        for x in range(1372, 1537):
            d2 = ((x - 1454.0) / 78.0) ** 2 + ((y - 510.0) / 30.0) ** 2
            if d2 >= 1.0:
                continue
            r, g, b, a = px[x, y]
            if a < 200 or (r + g + b) < 680:
                continue
            if d2 <= 0.50:
                w = 1.0
            else:
                t = (math.sqrt(d2) - r0) / (1.0 - r0)
                w = 1.0 - t * t * (3.0 - 2.0 * t)
            nr = max(0, min(255, int(round(r + (tr - r) * w))))
            ng = max(0, min(255, int(round(g + (tg - g) * w))))
            nb = max(0, min(255, int(round(b + (tb - b) * w))))
            if (nr, ng, nb) != (r, g, b):
                px[x, y] = (nr, ng, nb, a)
                face_modified += 1

    # 2) ArtMeshMouthClose opaque white oval patch removal + transparent-backed crisp smile line
    _check_perimeter_transparent(px, 3287, 476, 3387, 506)
    cleared = 0
    for y in range(477, 506):
        for x in range(3288, 3387):
            if px[x, y][3] != 0:
                cleared += 1
            px[x, y] = (0, 0, 0, 0)

    box_x0, box_y0 = 3288, 477
    box_w, box_h = 99, 29  # Covers 3288..3386, 477..505 strictly inside empty perimeter
    patch = _draw_closed_smile_patch(box_w, box_h, box_x0, box_y0)
    im.paste(patch, (box_x0, box_y0))

    im.save(tex_path, optimize=True)
    return {"face_modified": face_modified, "mouth_close_cleared": cleared}


def main() -> int:
    for target in TARGETS:
        stats = clean_fubuki_mouth_texture(target)
        print(
            f"[OK] Cleaned {target.relative_to(ROOT)}: "
            f"face_px={stats['face_modified']}, mouth_close_cleared={stats['mouth_close_cleared']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
