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


def _clean_trapped_scroll_paper(arr: np.ndarray) -> np.ndarray:
    """Strip cream/grey paper scroll blocks trapped inside upper hagoromo loops."""
    out = arr.copy()
    r = out[..., 0].astype(np.float32)
    g = out[..., 1].astype(np.float32)
    b = out[..., 2].astype(np.float32)
    a = out[..., 3].astype(np.float32)
    h, w = a.shape
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    yy = np.arange(h)[:, None]
    xx = np.arange(w)[None, :]

    # Small grey ink-cloud tip sticking far left past hagoromo loop (x < 146, y in 310..368)
    cloud_l = (xx < 146) & (yy >= 310) & (yy <= 368) & (sat < 26)
    # Trapped pale cream/grey scroll arc on viewer-left upper loop (x=152..262, y=288..372)
    # Keep actual translucent cyan hagoromo (g - r > 12 or b - r > 12) and warm skin shoulder (r - b > 18)!
    not_cyan = (b - r < 14) & (g - r < 12)
    not_skin = (r - b < 18) | (r < 225)
    loop_l = (xx >= 150) & (xx <= 260) & (yy >= 285) & (yy <= 376) & (sat < 18) & (r > 195) & not_cyan & not_skin
    # Trapped pale cream/grey scroll arc & ink-brush stroke on viewer-right upper loop (x=420..506, y=285..378)
    loop_r = (xx >= 420) & (xx <= 510) & (yy >= 285) & (yy <= 378) & (sat < 22) & (r > 165) & not_cyan & not_skin
    # Small grey scroll wisps hugging upper-outer white sleeve sides (x > 508, y < 370)
    wisp_r = (xx > 505) & (yy < 375) & (sat < 22)
    # Dark-grey paper shadow behind left shoulder hair (x < 210, y < 292)
    top_l = (xx < 210) & (yy < 292) & (sat < 22) & (a < 235)
    # Trapped grey smudge near right cuff outer edge (x=520..560, y=470..515)
    cuff_dust_r = (xx >= 522) & (yy >= 468) & (yy <= 506) & (sat < 16) & (r > 80) & (r < 170) & (a < 230)
    # Tiny detached pale specks near lower outer skirt/legs (y=700..860)
    lower_specks = (yy > 700) & (yy < 860) & ((xx < 255) | (xx > 445)) & (sat < 20)

    kill = cloud_l | loop_l | loop_r | wisp_r | top_l | cuff_dust_r | lower_specks
    out[..., 3] = np.where(kill, 0, out[..., 3]).astype(np.uint8)
    # Also softly clean tiny detached specks
    fg = out[..., 3] > 28
    lbl, num = ndimage.label(fg)
    if num > 1:
        cnt = np.bincount(lbl.ravel())
        cnt[0] = 0
        main_id = int(cnt.argmax())
        keep = (cnt >= 180)
        keep[0] = False
        keep[main_id] = True
        out[..., 3] = np.where(keep[lbl], out[..., 3], 0).astype(np.uint8)
    return out


def _draw_supersampled_eye_arcs(size_wh: tuple[int, int], eye_centers: list[tuple[float, float]], mode: str) -> Image.Image:
    """Draw crisp 2x-supersampled closed eyelids (blink) or happy arches (smile)."""
    W, H = size_wh
    S = 2
    layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    lash_col = (34, 48, 52, 255)
    crease_col = (228, 198, 192, 210)
    for cx, cy in eye_centers:
        scx, scy = cx * S, cy * S
        if mode == "blink":
            # Gentle downward-curved closed lash line (︶) — bolder for crisp 360x540 read!
            pts = [
                (scx - 13.5 * S, scy - 0.5 * S),
                (scx - 8 * S, scy + 2.8 * S),
                (scx, scy + 3.8 * S),
                (scx + 8 * S, scy + 2.8 * S),
                (scx + 13.5 * S, scy - 0.5 * S),
            ]
            d.line(pts, fill=lash_col, width=int(3.4 * S), joint="curve")
            is_left = cx < 340
            if is_left:
                d.line([(scx - 13.5 * S, scy - 0.5 * S), (scx - 16.5 * S, scy - 2.2 * S)], fill=lash_col, width=int(2.1 * S))
            else:
                d.line([(scx + 13.5 * S, scy - 0.5 * S), (scx + 16.5 * S, scy - 2.2 * S)], fill=lash_col, width=int(2.1 * S))
            cpts = [(scx - 8 * S, scy - 2.6 * S), (scx, scy - 1.3 * S), (scx + 8 * S, scy - 2.6 * S)]
            d.line(cpts, fill=crease_col, width=int(1.4 * S), joint="curve")
        else:
            # Happy upward-arched eye-smile (⌒) — crisp & unmistakable!
            pts = [
                (scx - 13 * S, scy + 2.4 * S),
                (scx - 7.5 * S, scy - 2.6 * S),
                (scx, scy - 4.0 * S),
                (scx + 7.5 * S, scy - 2.6 * S),
                (scx + 13 * S, scy + 2.4 * S),
            ]
            d.line(pts, fill=lash_col, width=int(3.4 * S), joint="curve")
            d.line([(scx - 6 * S, scy + 4.4 * S), (scx + 6 * S, scy + 4.4 * S)], fill=crease_col, width=int(1.3 * S))
    return layer.resize((W, H), Image.Resampling.LANCZOS)


def split_parts(normal_im: Image.Image) -> None:
    parts_dir = OUT_DIR / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    body_path = OUT_DIR / "body_clean.png"
    tail_src_path = parts_dir / "tail_extracted.png"
    raw_body_im = Image.open(body_path).convert("RGBA") if body_path.exists() else normal_im
    # Clean trapped beige/grey scroll paper chunks inside upper hagoromo loops
    body_arr = _clean_trapped_scroll_paper(np.array(raw_body_im))
    body_im = Image.fromarray(body_arr, mode="RGBA")
    panic_im = synthesize_panic(body_im)
    panic_im.save(OUT_DIR / "panic.png")

    H, W = CANVAS_H, CANVAS_W
    arr = body_arr
    r = arr[..., 0].astype(np.float32)
    g = arr[..., 1].astype(np.float32)
    b = arr[..., 2].astype(np.float32)
    a = arr[..., 3]
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    ys, xs = np.where(a > 40)
    top_y = int(ys.min())
    bot_y = int(ys.max())
    cx = int(np.median(xs[(ys > top_y + 60) & (ys < top_y + 220)]))
    span_h = bot_y - top_y
    print(f"[INFO] Character span: y={top_y}..{bot_y} (h={span_h}), head cx={cx}")

    def pt(dx: float, fy: float) -> tuple[int, int]:
        return (int(round(cx + dx)), int(round(top_y + span_h * fy)))

    # 1. Dragon tail (clean recovered tail layer)
    if tail_src_path.exists():
        tail_im = Image.open(tail_src_path).convert("RGBA")
        ta = np.array(tail_im)
        tr, tg, tb, tal = ta[..., 0].astype(np.float32), ta[..., 1].astype(np.float32), ta[..., 2].astype(np.float32), ta[..., 3]
        yy_c = np.linspace(0, 1, H)[:, None]
        xx_c = np.linspace(0, 1, W)[None, :]
        bad_tri = (xx_c > 0.61) & (xx_c < 0.76) & (yy_c > 0.69) & (yy_c < 0.85) & (tb > tr + 18) & (tr < 175)
        bad_far = (xx_c > 0.89) & (yy_c > 0.84) & (np.abs(tb - tr) < 28)
        ta[..., 3] = np.where(bad_tri | bad_far, 0, tal).astype(np.uint8)
        tfg = ta[..., 3] > 24
        lbl, num = ndimage.label(tfg)
        if num > 1:
            cnt = np.bincount(lbl.ravel()); cnt[0] = 0
            ta[..., 3] = np.where(lbl == int(cnt.argmax()), ta[..., 3], 0).astype(np.uint8)
        tail_clean = Image.fromarray(ta, "RGBA")
        tail_clean.save(parts_dir / "tail.png")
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

    normal_im = body_im
    yy = np.arange(H)[:, None]
    xx = np.arange(W)[None, :]

    # 2. Dragon horns (crown_acc.png)
    m_horns = _soft_poly(
        H, W,
        [pt(-88, -0.02), pt(88, -0.02), pt(88, 0.082), pt(34, 0.082), pt(28, 0.03), pt(-28, 0.03), pt(-34, 0.082), pt(-88, 0.082)],
        feather=3.0,
    )
    _apply_mask(normal_im, m_horns).save(parts_dir / "crown_acc.png")

    # 3. Braid (side_hair_l.png)
    m_braid = _soft_poly(
        H, W,
        [(225, 195), (308, 225), (312, 530), (255, 530), (222, 340)],
        feather=4.0,
    )
    is_dark_jade = ((r < 145) & (g < 170) & (b < 175)).astype(np.float32)
    m_braid_clean = m_braid * np.clip(is_dark_jade + 0.10, 0, 1)
    _apply_mask(normal_im, m_braid_clean).save(parts_dir / "side_hair_l.png")

    # 4. Loose right hair lock (side_hair_r.png)
    m_side_r = _soft_poly(H, W, [(380, 185), (438, 185), (434, 305), (384, 305)], feather=4.5)
    _apply_mask(normal_im, m_side_r).save(parts_dir / "side_hair_r.png")

    # 5. Back hair depth layer behind neck
    m_back = _soft_poly(H, W, [(206, 120), (468, 120), (468, 350), (206, 350)], feather=8.0)
    back_im = _apply_mask(normal_im, m_back)
    ba = np.array(back_im)
    bv = ba[..., 3] > 10
    for ch, tgt in ((0, 32.0), (1, 72.0), (2, 74.0)):
        ba[..., ch] = np.where(bv, np.clip(ba[..., ch].astype(np.float32) * 0.72 + tgt * 0.28, 0, 255), ba[..., ch]).astype(np.uint8)
    Image.fromarray(ba, mode="RGBA").save(parts_dir / "back_hair.png")

    # 6. TRUE LAYERED LIVE2D-STYLE EYES & MOUTH (eye_whites, iris_l/r, head_face cutout, head_blink, head_smile, mouth_closed)
    eye_l_c = (316.0, 175.2)
    eye_r_c = (367.0, 174.8)

    # 6a. Shaded sclera base (`eye_whites.png`)
    ew_arr = np.zeros((H, W, 4), dtype=np.uint8)
    ew_im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ed = ImageDraw.Draw(ew_im, "RGBA")
    for cx_e, cy_e in (eye_l_c, eye_r_c):
        ed.ellipse([cx_e - 15.5, cy_e - 8.5, cx_e + 15.5, cy_e + 9.5], fill=(246, 245, 250, 255))
    ew_arr = np.array(ew_im)
    # Soft upper-socket ambient shadow gradient
    for cx_e, cy_e in (eye_l_c, eye_r_c):
        in_e = ((xx - cx_e) / 15.5) ** 2 + ((yy - cy_e) / 9.0) ** 2 <= 1.0
        sh = np.clip((cy_e - 1.0 - yy) / 6.5, 0.0, 1.0)
        ew_arr[..., 0] = np.where(in_e, np.clip(246 - sh * 38, 0, 255), ew_arr[..., 0]).astype(np.uint8)
        ew_arr[..., 1] = np.where(in_e, np.clip(245 - sh * 34, 0, 255), ew_arr[..., 1]).astype(np.uint8)
        ew_arr[..., 2] = np.where(in_e, np.clip(250 - sh * 22, 0, 255), ew_arr[..., 2]).astype(np.uint8)
    Image.fromarray(ew_arr, "RGBA").save(parts_dir / "eye_whites.png")

    # 6b. Golden-amber irises (`iris_l.png`, `iris_r.png`) with completed dark rim + specular catchlight
    for fn, (cx_e, cy_e) in (("iris_l.png", eye_l_c), ("iris_r.png", eye_r_c)):
        iris_arr = np.zeros((H, W, 4), dtype=np.uint8)
        dist = np.sqrt(((xx - cx_e) / 8.8) ** 2 + ((yy - (cy_e + 0.3)) / 8.2) ** 2)
        imask = np.clip((1.06 - dist) / 0.14, 0.0, 1.0)
        # Copy genuine painted iris pixels where golden/amber, synthesize top arc rim if clipped by dark lash/bang
        is_lash_or_bang = (yy < cy_e - 2.0) & ((lum < 125) | (g > r + 4))
        for ch, rim_v in ((0, 118), (1, 74), (2, 28)):
            src_c = arr[..., ch].astype(np.float32)
            # Softly fill sclera edge pixels inside circle with warm amber rim
            is_white_edge = (r > 220) & (g > 215) & (b > 205)
            fill_c = np.where(is_lash_or_bang | is_white_edge, float(rim_v), src_c)
            iris_arr[..., ch] = np.clip(fill_c, 0, 255).astype(np.uint8)
        # Tiny bright specular highlight inside upper-left of iris
        hl = ((xx - (cx_e - 2.8)) / 2.0) ** 2 + ((yy - (cy_e - 2.6)) / 1.8) ** 2 <= 1.0
        iris_arr[hl, :3] = [255, 254, 248]
        # Crisp dark amber-brown pupil center dot
        pup = ((xx - cx_e) / 2.6) ** 2 + ((yy - (cy_e + 0.4)) / 2.8) ** 2 <= 1.0
        iris_arr[pup, 0] = np.clip(iris_arr[pup, 0] * 0.62, 0, 255).astype(np.uint8)
        iris_arr[pup, 1] = np.clip(iris_arr[pup, 1] * 0.48, 0, 255).astype(np.uint8)
        iris_arr[pup, 2] = np.clip(iris_arr[pup, 2] * 0.35, 0, 255).astype(np.uint8)
        iris_arr[..., 3] = np.clip(imask * 255, 0, 255).astype(np.uint8)
        Image.fromarray(iris_arr, "RGBA").save(parts_dir / fn)

    # 6c. `head_face.png` with transparent eye-socket windows behind dark eyelashes & jade bangs!
    m_head = _soft_poly(
        H, W,
        [(223, 60), (439, 60), (441, 272), (395, 290), (331, 282), (267, 290), (221, 272)],
        feather=5.0,
    )
    m_head_clean = np.clip(m_head - m_horns * 0.85, 0, 1)
    head_cut = m_head_clean.copy()
    for cx_e, cy_e in (eye_l_c, eye_r_c):
        el_dist = ((xx - cx_e) / 13.8) ** 2 + ((yy - (cy_e + 0.6)) / 7.5) ** 2
        inside_eye = el_dist <= 1.0
        # Keep dark eyelashes and jade bangs OPAQUE in front of moving irises!
        is_bang_or_lash = (lum < 118.0) | ((yy < 172.0) & (g > r + 3.0)) | ((yy < 170.5) & (lum < 165.0))
        cut_alpha = np.where(inside_eye & (~is_bang_or_lash), 0.0, 1.0).astype(np.float32)
        # Anti-alias only the cut boundary softly
        cut_soft = ndimage.gaussian_filter(cut_alpha, sigma=0.55)
        head_cut = np.where(inside_eye, head_cut * np.minimum(cut_alpha, cut_soft), head_cut)

    _apply_mask(normal_im, head_cut).save(parts_dir / "head_face.png")
    _apply_mask(panic_im, m_head_clean).save(parts_dir / "head_panic.png")

    # 6d. `head_blink.png` & `head_smile.png` (cover dark open upper lash completely; preserve ONLY teal/jade bangs!)
    for mode, fname in (("blink", "head_blink.png"), ("smile", "head_smile.png")):
        alpha_map = np.zeros((H, W), dtype=np.float32)
        for cx_e, cy_e in (eye_l_c, eye_r_c):
            d_el = ((xx - cx_e) / 17.5) ** 2 + ((yy - (cy_e - 0.8)) / 11.8) ** 2
            pm = np.clip((1.06 - d_el) / 0.22, 0.0, 1.0)
            # Strictly preserve teal/jade bangs ONLY (brown upper lash has r >= g so it gets covered cleanly!)
            is_cool_bang = (yy < 173.0) & (g - r >= 8.0) & (b - r >= 4.0)
            is_cool_bang = ndimage.gaussian_filter(is_cool_bang.astype(np.float32), sigma=0.45)
            alpha_map = np.maximum(alpha_map, pm * (1.0 - np.clip(is_cool_bang * 1.15, 0.0, 1.0)))
        lid_grad = np.clip((173.0 - yy.astype(np.float32)) / 7.0, 0.0, 1.0)
        patch = np.zeros((H, W, 4), dtype=np.uint8)
        patch[..., 0] = np.clip(247.0 - lid_grad * 13.0, 0, 255).astype(np.uint8)
        patch[..., 1] = np.clip(232.0 - lid_grad * 21.0, 0, 255).astype(np.uint8)
        patch[..., 2] = np.clip(229.0 - lid_grad * 23.0, 0, 255).astype(np.uint8)
        patch[..., 3] = np.clip(alpha_map * 255.0, 0, 255).astype(np.uint8)
        out_im = Image.fromarray(patch, "RGBA")
        out_im.alpha_composite(_draw_supersampled_eye_arcs((W, H), [eye_l_c, eye_r_c], mode))
        if mode == "smile":
            blush_a = Image.new("L", (W, H), 0)
            bd = ImageDraw.Draw(blush_a)
            bd.ellipse([292, 185, 314, 197], fill=145)
            bd.ellipse([368, 185, 390, 197], fill=145)
            blush_a = blush_a.filter(ImageFilter.GaussianBlur(radius=3.8))
            blush_arr = np.zeros((H, W, 4), dtype=np.uint8)
            blush_arr[..., 0] = 255
            blush_arr[..., 1] = 122
            blush_arr[..., 2] = 146
            blush_arr[..., 3] = np.array(blush_a)
            blush_im = Image.fromarray(blush_arr, "RGBA")
            blush_im.alpha_composite(out_im)
            out_im = blush_im
        out_im.save(parts_dir / fname)

    # 6e. `mouth_closed.png` (exact pale peach skin match -> seamless closed dragon smile + tiny fang!)
    mc_a = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mc_a).ellipse([330, 198, 353, 210], fill=255)
    mc_a = mc_a.filter(ImageFilter.GaussianBlur(radius=1.2))
    mc_arr = np.zeros((H, W, 4), dtype=np.uint8)
    mc_arr[..., 0] = 253
    mc_arr[..., 1] = 245
    mc_arr[..., 2] = 244
    mc_arr[..., 3] = np.clip(np.array(mc_a, dtype=np.float32) * 1.15, 0, 255).astype(np.uint8)
    mc_im = Image.fromarray(mc_arr, "RGBA")
    # Supersampled closed smile curve + tiny cute fang
    ml = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0))
    mld = ImageDraw.Draw(ml, "RGBA")
    mld.line(
        [(334 * 2, 203.2 * 2), (338 * 2, 205.2 * 2), (341.5 * 2, 204.2 * 2), (345 * 2, 205.2 * 2), (349 * 2, 203.2 * 2)],
        fill=(146, 86, 92, 255),
        width=3,
        joint="curve",
    )
    mld.polygon([(345.0 * 2, 204.8 * 2), (346.3 * 2, 207.2 * 2), (347.5 * 2, 204.6 * 2)], fill=(255, 252, 252, 255))
    mc_im.alpha_composite(ml.resize((W, H), Image.Resampling.LANCZOS))
    mc_im.save(parts_dir / "mouth_closed.png")

    # 7. GHOST-FREE 2-JOINT ARMS (real sheer upper arm + full puffy white forearm sleeve + ruffle cuff + ALL 5 fingers!)
    # Exact pink hip-bead circular protections so BeadL/BeadR NEVER get sliced!
    bead_l_circ = (((xx - 249.5) ** 2 + (yy - 484.5) ** 2) <= 16.0 ** 2).astype(np.float32)
    bead_r_circ = (((xx - 433.5) ** 2 + (yy - 484.5) ** 2) <= 16.0 ** 2).astype(np.float32)
    bead_excl = ndimage.gaussian_filter(np.maximum(bead_l_circ, bead_r_circ), sigma=0.8)

    # Strict bright cyan/teal hagoromo threshold (keeps soft cool-white puffy sleeves 100% intact!)
    is_strong_cyan = ((b - r > 22.0) & (g - r > 20.0) & (a > 20))
    keep_sleeve_or_hand = ndimage.gaussian_filter((~is_strong_cyan).astype(np.float32), sigma=0.7)

    # Forearm zones cover 100% of puffy white lower sleeve, brown ruffle cuff & ALL 5 fingers!
    poly_fore_l = _soft_poly(
        H, W,
        [(238, 412), (235, 502), (206, 520), (190, 578), (126, 578), (132, 495), (156, 442), (178, 412)],
        feather=2.5,
    )
    poly_fore_r = _soft_poly(
        H, W,
        [(442, 412), (502, 412), (526, 442), (550, 495), (558, 578), (490, 578), (474, 520), (445, 502)],
        feather=2.5,
    )
    # Upper arm zones cover bare shoulder/upper arm & sheer white sleeve drapes down to elbow (y=432)
    poly_upper_l = _soft_poly(
        H, W,
        [(264, 290), (244, 434), (172, 434), (186, 330), (222, 290)],
        feather=3.0,
    )
    poly_upper_r = _soft_poly(
        H, W,
        [(416, 290), (458, 290), (494, 330), (508, 434), (436, 434)],
        feather=3.0,
    )

    # Clean translucent left sleeve pixels directly inside forearm_l so left puff sleeve looks solid & bright
    m_fore_l = np.clip(poly_fore_l * np.where(yy > 498, 1.0, keep_sleeve_or_hand) - bead_excl, 0, 1)
    # Avoid pulling cyan skirt ribbon trailing down right next to hand fingers
    is_lower_teal_l = (yy > 505) & (xx > 168) & (g - r > 14.0) & (b - r > 16.0)
    m_fore_l = np.where(is_lower_teal_l, 0.0, m_fore_l)

    m_fore_r = np.clip(poly_fore_r * np.where(yy > 498, 1.0, keep_sleeve_or_hand) - bead_excl, 0, 1)
    is_lower_teal_r = (yy > 505) & (xx < 508) & (g - r > 14.0) & (b - r > 16.0)
    m_fore_r = np.where(is_lower_teal_r, 0.0, m_fore_r)

    m_upper_l = np.clip(poly_upper_l * keep_sleeve_or_hand - m_braid_clean * 0.85 - bead_excl, 0, 1)
    m_upper_r = np.clip(poly_upper_r * keep_sleeve_or_hand - bead_excl, 0, 1)

    # Build natural curved soft-shaded sheer anime upper-arm sleeves (2x supersampled, zero straight boxes!)
    def _build_upper_arm(sh_pt: tuple[int, int], el_pt: tuple[int, int], side_sgn: int, path: Path) -> None:
        S = 2
        sx, sy = sh_pt[0] * S, sh_pt[1] * S
        ex, ey = el_pt[0] * S, el_pt[1] * S
        sleeve = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sleeve, "RGBA")

        # Interpolate smooth curved puffy hanfu upper-arm silhouette (shoulder -> elbow)
        steps = 20
        outer_pts, inner_pts = [], []
        for i in range(steps + 1):
            t = i / steps
            cx_i = sx + (ex - sx) * t
            cy_i = sy + (ey - sy) * t
            # Slight graceful outward curve + puff near elbow
            puff = np.sin(t * np.pi) * 14.0 * S + t * 14.0 * S
            w_in = (10.0 + t * 10.0) * S
            w_out = (12.0 + puff)
            outer_pts.append((cx_i + side_sgn * w_out, cy_i))
            inner_pts.append((cx_i - side_sgn * w_in, cy_i))
        poly = outer_pts + list(reversed(inner_pts))
        sd.polygon(poly, fill=(242, 246, 248, 242))
        # Draw translucent skin/highlight/shadow/straps on separate layers & alpha_composite
        # so Pillow NEVER overwrites base sleeve alpha downward!
        skin_ly = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        ImageDraw.Draw(skin_ly, "RGBA").line([(sx, sy + 6 * S), (ex, ey - 2 * S)], fill=(252, 234, 226, 135), width=int(16 * S))
        sleeve.alpha_composite(skin_ly)
        hl_ly = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        hl_pts = [(p[0] - side_sgn * 5 * S, p[1]) for p in outer_pts[2:-2]]
        ImageDraw.Draw(hl_ly, "RGBA").line(hl_pts, fill=(255, 255, 255, 195), width=int(5.5 * S), joint="curve")
        sleeve.alpha_composite(hl_ly)
        sh_ly = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        sh_pts = [(p[0] + side_sgn * 2 * S, p[1]) for p in outer_pts[1:]]
        ImageDraw.Draw(sh_ly, "RGBA").line(sh_pts, fill=(182, 198, 206, 165), width=int(2.0 * S), joint="curve")
        sleeve.alpha_composite(sh_ly)
        st_ly = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        std = ImageDraw.Draw(st_ly, "RGBA")
        std.line([(sx - side_sgn * 10 * S, sy + 12 * S), (sx + side_sgn * 16 * S, sy + 4 * S)], fill=(208, 172, 122, 240), width=int(2.8 * S))
        std.ellipse([ex - 19 * S, ey - 10 * S, ex + 19 * S, ey + 14 * S], fill=(242, 246, 248, 242))
        sleeve.alpha_composite(st_ly)
        out_u = sleeve.resize((W, H), Image.Resampling.LANCZOS)
        # Soft feather on outer edge only
        ua = np.array(out_u)
        ua[..., 3] = np.array(Image.fromarray(ua[..., 3], "L").filter(ImageFilter.GaussianBlur(radius=0.8)))
        Image.fromarray(ua, "RGBA").save(path)

    _build_upper_arm((254, 304), (206, 424), -1, parts_dir / "arm_l.png")
    _build_upper_arm((424, 304), (476, 424), +1, parts_dir / "arm_r.png")
    # Save forearm_l / forearm_r (also gently brighten any dark teal-subtracted seam on forearm_l puff)
    fl_im = _apply_mask(normal_im, m_fore_l)
    fr_im = _apply_mask(normal_im, m_fore_r)
    fl_im.save(parts_dir / "forearm_l.png")
    fr_im.save(parts_dir / "forearm_r.png")

    # 8. Hagoromo ribbon with arms/hands cleanly SUBTRACTED (NO rectangular fake boxes, NO stray wisps!)
    m_hg_l = _soft_poly(H, W, [(95, 235), (264, 260), (268, 465), (234, 960), (105, 960)], feather=5.0)
    m_hg_r = _soft_poly(H, W, [(416, 260), (585, 235), (575, 960), (446, 960), (412, 465)], feather=5.0)
    is_cyan_ribbon = ((b > r + 13) & (g > r + 11) & (a > 20)).astype(np.float32)
    m_hagoromo = np.clip(np.maximum(m_hg_l, m_hg_r) * is_cyan_ribbon, 0, 1)
    # Subtract ONLY the real hands/cuffs/outer sleeves so the flowing teal ribbon stays continuous!
    sub_arms = ndimage.gaussian_filter(
        np.clip(ndimage.binary_dilation((m_fore_l + m_fore_r) > 0.25, iterations=1).astype(np.float32), 0, 1),
        sigma=0.8,
    )
    m_hagoromo = np.clip(m_hagoromo * (1.0 - sub_arms), 0, 1)
    # Strip isolated tiny specks (area < 90 px) such as the stray right-shoulder loop fragment
    hg_im = _apply_mask(normal_im, m_hagoromo)
    hga = np.array(hg_im)
    hlbl, hnum = ndimage.label(hga[..., 3] > 20)
    if hnum > 1:
        hcnt = np.bincount(hlbl.ravel()); hcnt[0] = 0
        hkeep = hcnt >= 220
        hkeep[0] = False
        hga[..., 3] = np.where(hkeep[hlbl], hga[..., 3], 0).astype(np.uint8)
    Image.fromarray(hga, "RGBA").save(parts_dir / "hagoromo.png")

    # 9. Torso + Pink Hip Beads + Legs + Boots (tight around qipao waist so ZERO static white sleeve slivers!)
    m_torso = _soft_poly(
        H, W,
        [(264, 260), (416, 260), (406, 335), (406, 455), (456, 486), (446, 1080), (234, 1080), (224, 486), (274, 455), (274, 335)],
        feather=3.0,
    )
    # Subtract upper arms/forearms cleanly EXCEPT keep pink hip beads 100% opaque circles!
    sub_all_arms = ndimage.gaussian_filter(
        np.clip(ndimage.binary_dilation((m_fore_l + m_fore_r + m_upper_l * 0.8 + m_upper_r * 0.8) > 0.25, iterations=1).astype(np.float32), 0, 1),
        sigma=0.8,
    )
    m_torso = np.clip(m_torso * (1.0 - sub_all_arms), 0, 1)
    m_torso = np.where((bead_l_circ > 0.5) | (bead_r_circ > 0.5), (a > 25).astype(np.float32), m_torso)
    torso_base = _apply_mask(normal_im, m_torso)
    cap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dc = ImageDraw.Draw(cap, "RGBA")
    nx, ny = 338, 258
    dc.rounded_rectangle([nx - 22, ny - 18, nx + 22, ny + 26], radius=14, fill=(248, 224, 214, 255))
    cap.alpha_composite(torso_base)
    cap.save(parts_dir / "torso.png")

    # Save rich rig.json with exact measured pivots, localized headBox, layered eyes & 2-joint forearms!
    rig = {
        "width": W,
        "height": H,
        "fullBody": True,
        "bustZoom": 1.72,
        "bustFocusY": 0.42,
        "hasTail": True,
        "hasHagoromo": True,
        "hasCrownAcc": True,
        "hasLayeredEyes": True,
        "hasForearms": True,
        "restArmL": -0.10,
        "restArmR": 0.06,
        "headBox": [210, 36, 466, 290],
        "eyeLayer": {"maxDX": 5.8, "maxDY": 3.4},
        "pivots": {
            "neck": [338, 258],
            "shoulderL": [254, 304],
            "elbowL": [206, 424],
            "shoulderR": [424, 304],
            "elbowR": [476, 424],
            "templeL": [274, 206],
            "templeR": [404, 188],
            "crown": [338, 108],
            "tail": [367, 673],
            "hagoromo": [338, 350],
        },
        "face": {
            "eyeL": [round(eye_l_c[0] / W, 4), round(eye_l_c[1] / H, 4)],
            "eyeR": [round(eye_r_c[0] / W, 4), round(eye_r_c[1] / H, 4)],
            "mouth": [round(341.4 / W, 4), round(204.5 / H, 4)],
            "center": [round(341.4 / W, 4), round(176.0 / H, 4)],
            "eyeRadius": 0.020,
            "mouthRadius": 0.018,
            "faceRadius": 0.072,
        },
    }
    (OUT_DIR / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"[OK] Built upgraded layered-eye + 2-joint ghost-free Hisui Tenya rig at {OUT_DIR / 'rig.json'}")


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