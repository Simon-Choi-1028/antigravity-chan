"""
Build Hisui Tenya full-body + bust-up articulated rig (`models/hisui-tenya/`).

Step 1 (`--extract-only`):
  Runs `rembg` (`isnet-anime` model) on the uploaded full-body VTuber illustration,
  cleans any stray lotus/scroll fragments while keeping pink hip-beads & sheer cyan
  hagoromo intact, normalizes onto a 720x1080 RGBA canvas with boots dead-flush at y=1079,
  and writes `models/hisui-tenya/normal.png`.

Step 2 (default):
  Splits the verified `normal.png` into 11 articulated parts inside `models/hisui-tenya/parts/`:
    - tail.png        (swaying jade-turquoise dragon tail)
    - hagoromo.png    (floating translucent turquoise celestial ribbon)
    - back_hair.png   (dark jade back hair behind neck/shoulders)
    - torso.png       (qipao, legs, asymmetrical stockings, black-gold boots flush at y=1079)
    - arm_l.png       (viewer-left sleeve & hand)
    - arm_r.png       (viewer-right sleeve & hand)
    - side_hair_l.png (thick right-side braid over viewer-left chest/shoulder)
    - side_hair_r.png (loose jade lock on viewer-right cheek)
    - head_face.png   (face mesh for blinking + lip-sync + 2.5D gaze parallax)
    - head_panic.png  (derived panic/sweat head texture)
    - crown_acc.png   (turquoise-jade dragon horns for elastic bounce)
  Writes `models/hisui-tenya/rig.json` with measured pixel pivots and face landmarks.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
SRC_IMG = Path(
    r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e\.user_uploaded\media_1798190060853_bd77fb69.jpg"
)
OUT_DIR = ROOT / "models" / "hisui-tenya"
CANVAS_W = 720
CANVAS_H = 1080


def _soft_poly(h: int, w: int, pts: list[tuple[int, int]], feather: float = 4.5) -> np.ndarray:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    if feather > 0:
        m = m.filter(ImageFilter.GaussianBlur(radius=feather))
    return np.array(m, dtype=np.float32) / 255.0


def _apply_mask(im: Image.Image, mask_f: np.ndarray) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    arr[..., 3] = np.clip(arr[..., 3].astype(np.float32) * mask_f, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _clean_alpha(rgba: np.ndarray) -> np.ndarray:
    out = rgba.copy()
    alpha = out[..., 3]
    r = out[..., 0].astype(np.float32)
    g = out[..., 1].astype(np.float32)
    b = out[..., 2].astype(np.float32)
    h, w = alpha.shape
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)

    # 1. Remove pink lotus flowers ONLY in the bottom-corner zones (preserve hip beads near y in 0.40..0.52!)
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    in_lotus_corner = (yy > 0.68) & ((xx < 0.25) | (xx > 0.78))
    is_pink = (r > 190) & (g < 165) & (b < 175) & ((r - g) > 38)
    out[..., 3] = np.where(in_lotus_corner & is_pink, 0, out[..., 3]).astype(np.uint8)

    # 2. Remove faint cream/gray paper haze above/between dragon horns (y < 0.16)
    is_paper_haze = (yy < 0.165) & (sat < 28) & (r > 175) & (g > 175) & (b > 175) & (out[..., 3] < 245)
    out[..., 3] = np.where(is_paper_haze, 0, out[..., 3]).astype(np.uint8)

    # 3. Also strip any very low-alpha translucent paper halo around the upper silhouette
    is_top_ghost = (yy < 0.20) & (sat < 35) & (out[..., 3] < 130)
    out[..., 3] = np.where(is_top_ghost, 0, out[..., 3]).astype(np.uint8)

    # 4. Keep only largest connected foreground component + meaningful parts >= 0.25% of image area
    fg = out[..., 3] > 28
    lbl, num = ndimage.label(fg)
    if num > 1:
        counts = np.bincount(lbl.ravel())
        counts[0] = 0
        main = int(counts.argmax())
        min_area = int(h * w * 0.0025)
        keep = counts >= min_area
        keep[0] = False
        keep[main] = True
        out[..., 3] = np.where(keep[lbl], out[..., 3], 0).astype(np.uint8)

    # Soften extreme low-alpha fringe dust
    out[..., 3] = np.where(out[..., 3] < 20, 0, out[..., 3]).astype(np.uint8)
    return out


def _extract_dragon_tail_layer(src_rgb: np.ndarray, crop_box: tuple[int, int, int, int], scale: float, px: int, py: int) -> Image.Image:
    """Recover Hisui Tenya's real fluffy jade-turquoise dragon tail clipped by isnet-anime."""
    H, W = src_rgb.shape[:2]
    r = src_rgb[..., 0].astype(np.float32)
    g = src_rgb[..., 1].astype(np.float32)
    b = src_rgb[..., 2].astype(np.float32)

    # Broad polygon over the tail curving down from behind her hip/thighs to bottom-right fluffy tip
    m = Image.new("L", (W, H), 0)
    pts = [
        (int(W * 0.50), int(H * 0.56)),
        (int(W * 0.59), int(H * 0.62)),
        (int(W * 0.72), int(H * 0.74)),
        (int(W * 0.89), int(H * 0.77)),
        (int(W * 0.90), int(H * 0.88)),
        (int(W * 0.73), int(H * 0.89)),
        (int(W * 0.61), int(H * 0.82)),
        (int(W * 0.50), int(H * 0.70)),
    ]
    ImageDraw.Draw(m).polygon(pts, fill=255)
    poly_mask = np.array(m, dtype=np.uint8) > 127

    # Tail color signature: jade/slate-teal upper base OR bright seafoam-turquoise fluffy tip
    # Exclude bright blue celestial ribbon tip, cream paper, pink lotus, and dark green lotus pad
    is_cream = (r > 205) & (g > 200) & (b > 180) & (np.abs(r - g) < 28) & (r - b < 32)
    is_pink = (r > 180) & ((r - g) > 25) & ((r - b) > 15)
    is_lotus_leaf = (np.linspace(0, 1, H)[:, None] > 0.825) & (r < 115) & (g > r + 20) & (g > b + 5)
    is_sky_ribbon = (b > 200) & (r < 130) & (np.linspace(0, 1, H)[:, None] < 0.81)
    is_gray_corner = (np.linspace(0, 1, W)[None, :] > 0.81) & (np.linspace(0, 1, H)[:, None] > 0.83) & (np.abs(b - r) < 24)
    is_tail_col = ((b >= r - 10) & (g >= r + 3)) | ((g > 155) & (b > 155) & (r > 120) & (r < 210) & (b > r))
    raw_tail = poly_mask & is_tail_col & (~is_cream) & (~is_pink) & (~is_lotus_leaf) & (~is_sky_ribbon) & (~is_gray_corner)

    # Smooth & keep largest connected tail blob
    raw_tail = ndimage.binary_closing(raw_tail, iterations=2)
    lbl, num = ndimage.label(raw_tail)
    if num > 0:
        counts = np.bincount(lbl.ravel())
        counts[0] = 0
        main_t = int(counts.argmax())
        raw_tail = lbl == main_t

    alpha = Image.fromarray((raw_tail.astype(np.uint8) * 255), mode="L").filter(ImageFilter.GaussianBlur(radius=1.0))
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., :3] = src_rgb
    rgba[..., 3] = np.array(alpha)

    x0, y0, x1, y1 = crop_box
    # Include extra width right of x1 so the fluffy tail tip isn't clipped!
    ex1 = min(W, int(W * 0.90))
    sub = Image.fromarray(rgba[y0 : y1 + 1, x0:ex1], mode="RGBA")
    nw = int(round(sub.size[0] * scale))
    nh = int(round(sub.size[1] * scale))
    sub_r = sub.resize((nw, nh), Image.Resampling.LANCZOS)

    tail_canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    tail_canvas.alpha_composite(sub_r, (px, py))
    return tail_canvas


def extract_normal() -> Image.Image:
    from rembg import new_session, remove

    print(f"[INFO] Extracting Hisui Tenya with isnet-anime from {SRC_IMG} ...")
    src = Image.open(SRC_IMG).convert("RGB")
    src_rgb = np.array(src)
    session = new_session("isnet-anime")
    cut = remove(src, session=session)
    arr = _clean_alpha(np.array(cut.convert("RGBA")))

    # Crop tightly around nonzero alpha and place centered on 720x1080 with boots flush at y=1079
    ys, xs = np.where(arr[..., 3] > 28)
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    crop = Image.fromarray(arr[y0 : y1 + 1, x0 : x1 + 1], mode="RGBA")
    cw, ch = crop.size
    print(f"[INFO] Tight crop bbox=({x0},{y0},{x1},{y1}) size={cw}x{ch}")

    # Shift slightly left (px = center - 24) so the fluffy dragon tail on the right stays 100% inside 720px!
    scale = min((CANVAS_H - 38) / ch, (CANVAS_W * 0.88) / cw)
    nw, nh = int(round(cw * scale)), int(round(ch * scale))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    px = max(0, (CANVAS_W - nw) // 2 - 22)
    py = CANVAS_H - nh
    canvas.alpha_composite(resized, (px, py))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    parts_dir = OUT_DIR / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    tail_canvas = _extract_dragon_tail_layer(src_rgb, (x0, y0, x1, y1), scale, px, py)
    tail_canvas.save(parts_dir / "tail_extracted.png")

    # Composite body ON TOP of dragon tail for normal.png preview
    preview = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    preview.alpha_composite(tail_canvas)
    preview.alpha_composite(canvas)
    out_path = OUT_DIR / "normal.png"
    canvas.save(OUT_DIR / "body_clean.png")
    preview.save(out_path)
    print(f"[OK] Saved {out_path} + parts/tail_extracted.png ({CANVAS_W}x{CANVAS_H}, placed at ({px},{py}) size {nw}x{nh})")
    return preview


def synthesize_panic(normal_im: Image.Image) -> Image.Image:
    im = normal_im.copy().convert("RGBA")
    arr = np.array(im)
    alpha = arr[..., 3]
    yy = np.linspace(0.0, 1.0, CANVAS_H, dtype=np.float32)[:, None]
    gloom = np.clip(0.32 - np.abs(yy - 0.17) * 3.2, 0.0, 0.25)
    m = (alpha > 100) & (yy > 0.08) & (yy < 0.26)
    for ch, factor in ((0, -28.0), (1, -18.0), (2, 18.0)):
        arr[..., ch] = np.where(
            m,
            np.clip(arr[..., ch].astype(np.float32) + gloom * factor * 2.2, 0, 255),
            arr[..., ch],
        ).astype(np.uint8)
    out = Image.fromarray(arr, mode="RGBA")
    d = ImageDraw.Draw(out, "RGBA")
    for cx, cy, rx, ry in ((275, 138, 8, 11), (452, 148, 7, 10)):
        pts = [
            (cx, cy - ry * 1.4),
            (cx + rx * 0.9, cy),
            (cx + rx * 0.7, cy + ry * 0.8),
            (cx, cy + ry),
            (cx - rx * 0.7, cy + ry * 0.8),
            (cx - rx * 0.9, cy),
        ]
        d.polygon(pts, fill=(180, 248, 255, 245), outline=(26, 48, 56, 255), width=2)
    return out


def split_parts(normal_im: Image.Image) -> None:
    parts_dir = OUT_DIR / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    body_path = OUT_DIR / "body_clean.png"
    tail_src_path = parts_dir / "tail_extracted.png"
    body_im = Image.open(body_path).convert("RGBA") if body_path.exists() else normal_im
    panic_im = synthesize_panic(body_im)
    panic_im.save(OUT_DIR / "panic.png")

    H, W = CANVAS_H, CANVAS_W
    arr = np.array(body_im.convert("RGBA"))
    r, g, b, a = arr[..., 0].astype(np.float32), arr[..., 1].astype(np.float32), arr[..., 2].astype(np.float32), arr[..., 3]

    # Measure vertical span of opaque pixels for accurate automatic geometry tuning
    ys, xs = np.where(a > 40)
    top_y = int(ys.min())
    bot_y = int(ys.max())
    cx = int(np.median(xs[(ys > top_y + 60) & (ys < top_y + 220)]))
    span_h = bot_y - top_y
    print(f"[INFO] Character span: y={top_y}..{bot_y} (h={span_h}), head cx={cx}")

    def pt(dx: float, fy: float) -> tuple[int, int]:
        return (int(round(cx + dx)), int(round(top_y + span_h * fy)))

    # 1. Dragon tail (use clean recovered tail layer from original sheet!)
    if tail_src_path.exists():
        tail_im = Image.open(tail_src_path).convert("RGBA")
        # Remove tiny residual blue sky-ribbon triangle or far-right leaf tip inside 720x1080 space
        ta = np.array(tail_im)
        tr, tg, tb, tal = ta[..., 0].astype(np.float32), ta[..., 1].astype(np.float32), ta[..., 2].astype(np.float32), ta[..., 3]
        yy_c = np.linspace(0, 1, H)[:, None]
        xx_c = np.linspace(0, 1, W)[None, :]
        bad_tri = (xx_c > 0.61) & (xx_c < 0.76) & (yy_c > 0.69) & (yy_c < 0.85) & (tb > tr + 18) & (tr < 175)
        bad_far = (xx_c > 0.89) & (yy_c > 0.84) & (np.abs(tb - tr) < 28)
        # Keep only main tail connected component after stripping
        ta[..., 3] = np.where(bad_tri | bad_far, 0, tal).astype(np.uint8)
        tfg = ta[..., 3] > 24
        lbl, num = ndimage.label(tfg)
        if num > 1:
            cnt = np.bincount(lbl.ravel()); cnt[0] = 0
            ta[..., 3] = np.where(lbl == int(cnt.argmax()), ta[..., 3], 0).astype(np.uint8)
        tail_clean = Image.fromarray(ta, "RGBA")
        tail_clean.save(parts_dir / "tail.png")
        # Refresh clean composite normal.png too!
        comp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        comp.alpha_composite(tail_clean)
        comp.alpha_composite(body_im)
        comp.save(OUT_DIR / "normal.png")
    else:
        m_tail = _soft_poly(
            H, W,
            [pt(24, 0.56), pt(340, 0.68), pt(360, 0.96), pt(68, 0.96), pt(48, 0.78), pt(12, 0.62)],
            feather=6.0,
        )
        m_right_leg = _soft_poly(H, W, [pt(-10, 0.56), pt(72, 0.56), pt(76, 1.01), pt(-14, 1.01)], feather=4.0)
        m_tail = np.clip(m_tail - m_right_leg, 0, 1)
        _apply_mask(body_im, m_tail).save(parts_dir / "tail.png")

    normal_im = body_im  # Use clean body_im for all remaining upper/body part splits!

    # 2. Translucent turquoise celestial hagoromo ribbon (left & right outer arcs + trailing ribbons)
    m_hg_l = _soft_poly(
        H, W,
        [pt(-280, 0.19), pt(-80, 0.21), pt(-74, 0.34), pt(-112, 0.50), pt(-122, 0.88), pt(-290, 0.88)],
        feather=5.0,
    )
    m_hg_r = _soft_poly(
        H, W,
        [pt(80, 0.21), pt(280, 0.19), pt(290, 0.88), pt(122, 0.88), pt(112, 0.50), pt(74, 0.34)],
        feather=5.0,
    )
    is_cyan_ribbon = ((b > r + 14) & (g > r + 12) & (a > 20)).astype(np.float32)
    m_hagoromo = np.clip(np.maximum(m_hg_l, m_hg_r) * np.clip(is_cyan_ribbon + 0.35, 0, 1), 0, 1)
    # Subtract the arms/hands region so sleeves stay cleanly on arm layers
    m_arm_l_keep = _soft_poly(H, W, [pt(-186, 0.27), pt(-88, 0.25), pt(-86, 0.45), pt(-142, 0.52), pt(-208, 0.48)], feather=4.0)
    m_arm_r_keep = _soft_poly(H, W, [pt(88, 0.25), pt(186, 0.27), pt(208, 0.48), pt(142, 0.52), pt(86, 0.45)], feather=4.0)
    # Exclude skin-colored hands from hagoromo
    is_skin = ((r > 195) & (g > 150) & (b > 130) & (r > b + 20)).astype(np.float32)
    m_hagoromo = np.clip(m_hagoromo - is_skin * 0.95, 0, 1)
    _apply_mask(normal_im, m_hagoromo).save(parts_dir / "hagoromo.png")

    # 3. Dragon horns (crown_acc.png)
    m_horns = _soft_poly(
        H, W,
        [pt(-88, -0.02), pt(88, -0.02), pt(88, 0.082), pt(34, 0.082), pt(28, 0.03), pt(-28, 0.03), pt(-34, 0.082), pt(-88, 0.082)],
        feather=3.0,
    )
    _apply_mask(normal_im, m_horns).save(parts_dir / "crown_acc.png")

    # 4. Braid (side_hair_l.png — thick dark-jade braid over viewer-left chest/shoulder)
    m_braid = _soft_poly(
        H, W,
        [pt(-118, 0.14), pt(-26, 0.17), pt(-22, 0.46), pt(-78, 0.46), pt(-122, 0.30)],
        feather=4.5,
    )
    # Restrict braid to dark-jade hair color so skin chest stays on torso!
    is_dark_jade = ((r < 145) & (g < 170) & (b < 175)).astype(np.float32)
    m_braid_clean = m_braid * np.clip(is_dark_jade + 0.15, 0, 1)
    _apply_mask(normal_im, m_braid_clean).save(parts_dir / "side_hair_l.png")

    # 5. Loose right hair lock (side_hair_r.png)
    m_side_r = _soft_poly(
        H, W,
        [pt(48, 0.13), pt(106, 0.13), pt(102, 0.25), pt(52, 0.25)],
        feather=4.5,
    )
    _apply_mask(normal_im, m_side_r).save(parts_dir / "side_hair_r.png")

    # 6. Back hair depth layer behind neck
    m_back = _soft_poly(H, W, [pt(-126, 0.08), pt(126, 0.08), pt(126, 0.30), pt(-126, 0.30)], feather=8.0)
    back_im = _apply_mask(normal_im, m_back)
    ba = np.array(back_im)
    bv = ba[..., 3] > 10
    for ch, tgt in ((0, 32.0), (1, 72.0), (2, 74.0)):
        ba[..., ch] = np.where(bv, np.clip(ba[..., ch].astype(np.float32) * 0.72 + tgt * 0.28, 0, 255), ba[..., ch]).astype(np.uint8)
    Image.fromarray(ba, mode="RGBA").save(parts_dir / "back_hair.png")

    # 7. Head + Face (head_face.png / head_panic.png)
    m_head = _soft_poly(
        H, W,
        [pt(-108, 0.02), pt(108, 0.02), pt(110, 0.22), pt(64, 0.24), pt(0, 0.23), pt(-64, 0.24), pt(-110, 0.22)],
        feather=5.0,
    )
    m_head_clean = np.clip(m_head - m_horns * 0.85, 0, 1)
    _apply_mask(normal_im, m_head_clean).save(parts_dir / "head_face.png")
    _apply_mask(panic_im, m_head_clean).save(parts_dir / "head_panic.png")

    # 8. Articulated Arms (arm_l, arm_r)
    m_arm_l = np.clip(m_arm_l_keep - m_braid_clean * 0.65, 0, 1)
    m_arm_r = m_arm_r_keep
    _apply_mask(normal_im, m_arm_l).save(parts_dir / "arm_l.png")
    _apply_mask(normal_im, m_arm_r).save(parts_dir / "arm_r.png")

    # 9. Torso + Legs + Boots (anchored dead-flush at y=1079!)
    m_torso = _soft_poly(H, W, [pt(-118, 0.21), pt(118, 0.21), pt(132, 1.01), pt(-132, 1.01)], feather=4.0)
    if not tail_src_path.exists():
        m_torso = np.clip(m_torso - m_tail * 0.90, 0, 1)
    # Paint subtle skin neck cap behind chin so tilting head never shows a gap
    torso_base = _apply_mask(normal_im, m_torso)
    cap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dc = ImageDraw.Draw(cap, "RGBA")
    nx, ny = pt(0, 0.215)
    dc.rounded_rectangle([nx - 22, ny - 18, nx + 22, ny + 26], radius=14, fill=(248, 224, 214, 255))
    cap.alpha_composite(torso_base)
    cap.save(parts_dir / "torso.png")

    # Rig JSON with exact measured pivots & normalized face coordinates
    rig = {
        "width": W,
        "height": H,
        "fullBody": True,
        "bustZoom": 1.72,
        "bustFocusY": 0.42,
        "hasTail": True,
        "hasHagoromo": True,
        "hasCrownAcc": True,
        "pivots": {
            "neck": list(pt(0, 0.22)),
            "shoulderL": list(pt(-82, 0.265)),
            "shoulderR": list(pt(82, 0.265)),
            "templeL": list(pt(-62, 0.165)),
            "templeR": list(pt(68, 0.145)),
            "crown": list(pt(0, 0.068)),
            "tail": list(pt(36, 0.61)),
            "hagoromo": list(pt(0, 0.30)),
        },
        "face": {
            "eyeL": [round((cx - 32) / W, 4), round((top_y + span_h * 0.162) / H, 4)],
            "eyeR": [round((cx + 32) / W, 4), round((top_y + span_h * 0.162) / H, 4)],
            "mouth": [round(cx / W, 4), round((top_y + span_h * 0.195) / H, 4)],
            "center": [round(cx / W, 4), round((top_y + span_h * 0.165) / H, 4)],
            "eyeRadius": 0.022,
            "mouthRadius": 0.020,
            "faceRadius": 0.075,
        },
    }
    (OUT_DIR / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"[OK] Built 11-part Hisui Tenya full-body rig at {OUT_DIR / 'rig.json'}")


def main() -> None:
    if "--extract-only" in sys.argv:
        extract_normal()
        return
    normal_path = OUT_DIR / "normal.png"
    if not normal_path.exists():
        normal_im = extract_normal()
    else:
        normal_im = Image.open(normal_path).convert("RGBA")
    split_parts(normal_im)


if __name__ == "__main__":
    main()