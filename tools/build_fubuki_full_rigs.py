"""
Build 3 studio-grade, 100% coherent FULL-BODY articulated rigs for Shirakami Fubuki variants
from the single-artist Nano Banana 2:3 standing illustration:
  - models/fubuki-full-rig/          (Default White Fox — cyan irises, white coat/hair/tail, Sukonbu clip)
  - models/fubuki-glasses-full-rig/  (Glasses Fubuki — crimson semi-rimless anime glasses over layered eyes)
  - models/fubuki-kurokami-full-rig/ (Kurokami Alter — obsidian hair/ears/coat/tail, ruby-crimson irises & trim, no Sukonbu)

All 3 share Hisui-grade 17-part articulated architecture:
  - Layered moving irises (`eye_whites`, `iris_l`, `iris_r`) behind eyelashes/bangs cutout in `head_face`
  - Natural closed eyelids (`head_blink`), happy eye-smile + blush (`head_smile`), closed cat-fang lip-sync (`mouth_closed`)
  - Ghost-free 2-joint shoulder -> elbow -> forearm+hand arms (`arm_l`, `forearm_l`, `arm_r`, `forearm_r`)
  - Bouncing fox ears (`crown_acc`), swaying side locks/braid (`side_hair_l`, `side_hair_r`), wagging fluffy fox tail (`tail`)
  - Clean white-matte de-fringed alpha on dark desktops, sneaker soles dead-flush at y=1078..1079!
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
ART = Path(r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e")
SCRATCH = ART / "scratch"
SRC_ANIME = ART / "fubuki_vtuber_fullbody_1798205890027.jpg"
GLASSES_PNG = ROOT / "models" / "fubuki-glasses-live2d" / "glasses_fubuki.png"
MODELS = ROOT / "models"

CANVAS_W = 720
CANVAS_H = 1080


def extract_white_bg_clean(src_path: Path, gap_zones: list[tuple[float, float, float, float]] | None = None) -> Image.Image:
    """Extract subject from pure solid white background with zero tail/hair holes and dark-desktop defringing."""
    rgb = np.array(Image.open(src_path).convert("RGB"))
    H, W = rgb.shape[:2]
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)

    # 1. Outer connected white background
    cand_bg = (r >= 242) & (g >= 242) & (b >= 242) & (sat <= 12)
    lbl, _ = ndimage.label(cand_bg)
    border_ids = (
        set(np.unique(lbl[0, :])) | set(np.unique(lbl[-1, :]))
        | set(np.unique(lbl[:, 0])) | set(np.unique(lbl[:, -1]))
    )
    border_ids.discard(0)
    bg = np.isin(lbl, list(border_ids))

    # 2. Only clear enclosed pure-white gaps inside explicitly safe gap zones (e.g. between knees/ankles)
    if gap_zones:
        pure_w = (r >= 250) & (g >= 250) & (b >= 250) & (sat <= 4)
        plbl, pnum = ndimage.label(pure_w)
        if pnum > 0:
            pcnt = np.bincount(plbl.ravel())
            pcnt[0] = 0
            for cid in range(1, pnum + 1):
                if pcnt[cid] < 80:
                    continue
                cys, cxs = np.where(plbl == cid)
                cy_f = float(cys.mean()) / H
                cx_f = float(cxs.mean()) / W
                for fx0, fy0, fx1, fy1 in gap_zones:
                    if fx0 <= cx_f <= fx1 and fy0 <= cy_f <= fy1:
                        bg |= (plbl == cid)
                        break

    fg = ~bg
    # Remove tiny dust specks (< 120 px)
    flbl, fnum = ndimage.label(fg)
    if fnum > 1:
        fcnt = np.bincount(flbl.ravel())
        fcnt[0] = 0
        keep = fcnt >= 120
        keep[0] = False
        keep[int(fcnt.argmax())] = True
        fg = keep[flbl]

    # Close any tiny 1-260px interior holes inside solid silhouette (EXCLUDE label 0!)
    holes = ndimage.binary_fill_holes(fg) & (~fg)
    hlbl, hnum = ndimage.label(holes)
    if hnum > 0:
        hcnt = np.bincount(hlbl.ravel())
        hcnt[0] = 0
        small_ids = np.where((hcnt > 0) & (hcnt <= 260))[0]
        if len(small_ids) > 0:
            fg = fg | np.isin(hlbl, small_ids)

    # White-matte color decontamination along outer 1-2px border so dark desktops show zero chalky halo
    dist_out = ndimage.distance_transform_edt(~fg)
    dist_in = ndimage.distance_transform_edt(fg)
    alpha = np.where(fg, 1.0, 0.0).astype(np.float32)
    alpha = np.where((dist_out > 0) & (dist_out <= 1.2) & (r > 180) & (g > 180) & (b > 180), 0.0, alpha)

    rgb_f = rgb.astype(np.float32)
    eroded = ndimage.binary_erosion(fg, iterations=1)
    if eroded.any():
        _, idxs = ndimage.distance_transform_edt(~eroded, return_indices=True)
        inner_rgb = rgb_f[idxs[0], idxs[1]]
        inner_lum = 0.299 * inner_rgb[..., 0] + 0.587 * inner_rgb[..., 1] + 0.114 * inner_rgb[..., 2]
        cur_lum = 0.299 * r + 0.587 * g + 0.114 * b
        outer_ring = fg & (~eroded)
        # Never touch warm skin tones (fingers/ears) or colored trim; only darken true white matte fringe!
        is_skin_px = ((r - b) > 12.0) & ((r - g) >= 4.0)
        is_white_halo = outer_ring & (~is_skin_px) & (cur_lum > 218.0) & (cur_lum > inner_lum + 45.0) & (sat < 14.0)
        rgb_f[is_white_halo] = inner_rgb[is_white_halo]
        alpha[is_white_halo] = np.clip((255.0 - cur_lum[is_white_halo]) / 75.0, 0.25, 0.90)

    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(rgb_f, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def fit_720x1080(im: Image.Image, top_pad: int = 36, bot_pad: int = 1, max_w_frac: float = 0.94) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    ys, xs = np.where(arr[..., 3] > 32)
    crop = Image.fromarray(arr[ys.min():ys.max()+1, xs.min():xs.max()+1], "RGBA")
    cw, ch = crop.size
    sc = min((CANVAS_H - top_pad - bot_pad) / ch, (CANVAS_W * max_w_frac) / cw)
    nw, nh = int(round(cw * sc)), int(round(ch * sc))
    res = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    px = (CANVAS_W - nw) // 2
    py = CANVAS_H - bot_pad - nh
    out.alpha_composite(res, (px, py))
    return out


def _soft_poly(h: int, w: int, pts: list[tuple[int, int]], feather: float = 3.5) -> np.ndarray:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    if feather > 0:
        m = m.filter(ImageFilter.GaussianBlur(radius=feather))
    return np.array(m, dtype=np.float32) / 255.0


def _apply_mask(im: Image.Image, mask_f: np.ndarray) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    arr[..., 3] = np.clip(arr[..., 3].astype(np.float32) * mask_f, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _synthesize_panic(im: Image.Image, eye_y: float) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    h, w = arr.shape[:2]
    alpha = arr[..., 3]
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    fy = eye_y / h
    gloom = np.clip(0.32 - np.abs(yy - (fy - 0.02)) * 3.4, 0.0, 0.25)
    m = (alpha > 100) & (yy > fy - 0.10) & (yy < fy + 0.08)
    for ch, f in ((0, -28.0), (1, -18.0), (2, 18.0)):
        arr[..., ch] = np.where(m, np.clip(arr[..., ch] + gloom * f * 2.2, 0, 255), arr[..., ch]).astype(np.uint8)
    out = Image.fromarray(arr, "RGBA")
    d = ImageDraw.Draw(out, "RGBA")
    for cx, cy, rx, ry in ((268, int(eye_y - 36), 8, 12), (420, int(eye_y - 28), 7, 10)):
        pts = [(cx, cy - ry * 1.4), (cx + rx * 0.9, cy), (cx + rx * 0.7, cy + ry * 0.8), (cx, cy + ry), (cx - rx * 0.7, cy + ry * 0.8), (cx - rx * 0.9, cy)]
        d.polygon(pts, fill=(180, 248, 255, 245), outline=(26, 44, 62, 255), width=2)
    return out


def _draw_eye_arcs(size_wh: tuple[int, int], eye_centers: list[tuple[float, float]], mode: str, mid_x: float) -> Image.Image:
    W, H = size_wh
    S = 2
    layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    lash_col = (38, 44, 56, 255)
    crease_col = (224, 194, 190, 200)
    for cx, cy in eye_centers:
        scx, scy = cx * S, cy * S
        if mode == "blink":
            pts = [
                (scx - 14.5 * S, scy - 0.8 * S),
                (scx - 8.5 * S, scy + 2.8 * S),
                (scx, scy + 3.8 * S),
                (scx + 8.5 * S, scy + 2.8 * S),
                (scx + 14.5 * S, scy - 0.8 * S),
            ]
            d.line(pts, fill=lash_col, width=int(3.6 * S), joint="curve")
            sgn = -1 if cx < mid_x else 1
            d.line([(scx + sgn * 14.5 * S, scy - 0.8 * S), (scx + sgn * 17.5 * S, scy - 2.6 * S)], fill=lash_col, width=int(2.2 * S))
            d.line([(scx - 8 * S, scy - 2.8 * S), (scx, scy - 1.4 * S), (scx + 8 * S, scy - 2.8 * S)], fill=crease_col, width=int(1.4 * S))
        else:
            pts = [
                (scx - 14 * S, scy + 2.6 * S),
                (scx - 8 * S, scy - 2.8 * S),
                (scx, scy - 4.4 * S),
                (scx + 8 * S, scy - 2.8 * S),
                (scx + 14 * S, scy + 2.6 * S),
            ]
            d.line(pts, fill=lash_col, width=int(3.6 * S), joint="curve")
            d.line([(scx - 6.5 * S, scy + 4.8 * S), (scx + 6.5 * S, scy + 4.8 * S)], fill=crease_col, width=int(1.3 * S))
    return layer.resize((W, H), Image.Resampling.LANCZOS)


def _measure_eyes(arr: np.ndarray) -> tuple[tuple[float, float], tuple[float, float], float]:
    """Measure exact viewer-left & viewer-right cyan iris centroids + mouth center."""
    r = arr[..., 0].astype(np.float32)
    g = arr[..., 1].astype(np.float32)
    b = arr[..., 2].astype(np.float32)
    a = arr[..., 3]
    H, W = a.shape
    yy, xx = np.mgrid[0:H, 0:W]
    cyan = (a > 120) & (yy >= 180) & (yy <= 235) & (xx >= 260) & (xx <= 425) & ((g - r) > 22) & ((b - r) > 28)
    l_mask = cyan & (xx < 340)
    r_mask = cyan & (xx >= 340)
    if l_mask.any():
        ly, lx = np.where(l_mask)
        eye_l = (float(lx.mean()), float(ly.mean()))
    else:
        eye_l = (306.0, 206.0)
    if r_mask.any():
        ry, rx = np.where(r_mask)
        eye_r = (float(rx.mean()), float(ry.mean()))
    else:
        eye_r = (371.0, 206.0)
    mid_x = 0.5 * (eye_l[0] + eye_r[0])
    return eye_l, eye_r, mid_x


def _build_base_fubuki_rig(out_dir: Path) -> dict:
    # Safe gap zone: strictly between ankles/calves and between thighs (never inside white tail!)
    raw = extract_white_bg_clean(
        SRC_ANIME,
        gap_zones=[
            (0.45, 0.56, 0.56, 0.94),  # between legs/thighs
            (0.28, 0.51, 0.34, 0.57),  # left arm-hip triangle
            (0.66, 0.51, 0.72, 0.57),  # right arm-hip triangle
        ],
    )
    base_im = fit_720x1080(raw, top_pad=36, bot_pad=1, max_w_frac=0.94)
    arr = np.array(base_im)
    H, W = CANVAS_H, CANVAS_W
    r, g, b, a = arr[..., 0].astype(np.float32), arr[..., 1].astype(np.float32), arr[..., 2].astype(np.float32), arr[..., 3]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    yy = np.arange(H)[:, None]
    xx = np.arange(W)[None, :]

    eye_l_c, eye_r_c, mid_x = _measure_eyes(arr)
    print(f"[INFO] Measured Fubuki eyes: L={eye_l_c}, R={eye_r_c}, mid_x={mid_x:.1f}")
    ys, xs = np.where(a > 32)
    print(f"[INFO] Fubuki 720x1080 bbox: x={xs.min()}..{xs.max()} y={ys.min()}..{ys.max()}")

    parts_dir = out_dir / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    base_im.save(out_dir / "normal.png")
    panic_im = _synthesize_panic(base_im, eye_l_c[1])
    panic_im.save(out_dir / "panic.png")

    # 1. Fluffy Fox Tail (behind right thigh/skirt, curving out cleanly to x=628)
    m_tail_outer = _soft_poly(
        H, W,
        [(395, 622), (485, 610), (636, 618), (646, 845), (390, 845), (370, 690)],
        feather=4.5,
    )
    # Subtract the black thigh-high leg & skirt front edges so tail moves strictly behind her leg!
    m_leg_block = _soft_poly(
        H, W,
        [(350, 595), (422, 595), (418, 920), (350, 920)],
        feather=2.5,
    )
    m_skirt_block = _soft_poly(
        H, W,
        [(230, 520), (446, 520), (464, 628), (430, 642), (350, 650), (230, 635)],
        feather=2.5,
    )
    # Also exclude viewer-right forearm sleeve & hand (hand reaches around y=550..605, x=505..596)
    m_hand_block_r = _soft_poly(H, W, [(450, 495), (605, 495), (605, 612), (470, 612)], feather=2.0)
    m_tail = np.clip(m_tail_outer - m_leg_block - m_skirt_block - m_hand_block_r, 0, 1)
    # Extend tail stem slightly inward behind her right leg so wagging never shows a gap!
    tail_im = _apply_mask(base_im, m_tail)
    tail_arr = np.array(tail_im)
    # Paint subtle white fur root extension behind thigh (x=368..424, y=645..735)
    stem_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(stem_layer, "RGBA").ellipse([364, 626, 444, 738], fill=(236, 240, 246, 255))
    stem_layer.alpha_composite(tail_im)
    # Clip stem strictly to safe lower-behind area & keep ONLY the largest connected component (zero fingertip specks!)
    stem_m = _soft_poly(H, W, [(362, 620), (646, 615), (646, 845), (362, 845)], feather=3.0)
    tail_out = _apply_mask(stem_layer, stem_m)
    t_arr_c = np.array(tail_out)
    tlbl, tnum = ndimage.label(t_arr_c[..., 3] > 28)
    if tnum > 1:
        tcnt = np.bincount(tlbl.ravel()); tcnt[0] = 0
        t_arr_c[..., 3] = np.where(tlbl == int(tcnt.argmax()), t_arr_c[..., 3], 0).astype(np.uint8)
    Image.fromarray(t_arr_c, "RGBA").save(parts_dir / "tail.png")

    # 2. Fox ears (crown_acc.png) — upper ear triangles above head top y<=138
    m_ears = _soft_poly(
        H, W,
        [(220, 20), (456, 20), (456, 134), (382, 134), (370, 108), (308, 108), (296, 134), (220, 134)],
        feather=3.0,
    )
    # Include the ahoge carefully inside ears OR head — keeping ahoge in head looks cleaner when ears twitch!
    m_ahoge_excl = _soft_poly(H, W, [(310, 44), (368, 44), (368, 128), (310, 128)], feather=3.0)
    m_ears = np.clip(m_ears - m_ahoge_excl * 0.9, 0, 1)
    _apply_mask(base_im, m_ears).save(parts_dir / "crown_acc.png")

    # 3. Side hair / braid locks
    m_side_l = _soft_poly(H, W, [(224, 175), (278, 175), (282, 312), (224, 312)], feather=4.5)
    m_side_r = _soft_poly(H, W, [(386, 170), (456, 170), (452, 342), (392, 342)], feather=4.5)
    _apply_mask(base_im, m_side_l).save(parts_dir / "side_hair_l.png")
    _apply_mask(base_im, m_side_r).save(parts_dir / "side_hair_r.png")

    # 4. Back hair depth layer behind neck/shoulders
    m_back = _soft_poly(H, W, [(220, 118), (464, 118), (466, 332), (220, 332)], feather=8.0)
    bh_arr = np.array(_apply_mask(base_im, m_back))
    bv = bh_arr[..., 3] > 10
    for ch in range(3):
        bh_arr[..., ch] = np.where(bv, np.clip(bh_arr[..., ch].astype(np.float32) * 0.80 + 36, 0, 255), bh_arr[..., ch]).astype(np.uint8)
    Image.fromarray(bh_arr, "RGBA").save(parts_dir / "back_hair.png")

    # 5. TRUE LAYERED EYES & MOUTH (eye_whites, iris_l, iris_r, head_face cutout, head_blink, head_smile, mouth_closed)
    # 5a. Sclera base
    ew_im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ed = ImageDraw.Draw(ew_im, "RGBA")
    for cx_e, cy_e in (eye_l_c, eye_r_c):
        ed.ellipse([cx_e - 16.5, cy_e - 9.5, cx_e + 16.5, cy_e + 10.5], fill=(246, 248, 252, 255))
    ew_arr = np.array(ew_im)
    for cx_e, cy_e in (eye_l_c, eye_r_c):
        in_e = ((xx - cx_e) / 16.5) ** 2 + ((yy - cy_e) / 10.0) ** 2 <= 1.0
        sh = np.clip((cy_e - 1.5 - yy) / 7.0, 0.0, 1.0)
        ew_arr[..., 0] = np.where(in_e, np.clip(246 - sh * 38, 0, 255), ew_arr[..., 0]).astype(np.uint8)
        ew_arr[..., 1] = np.where(in_e, np.clip(248 - sh * 34, 0, 255), ew_arr[..., 1]).astype(np.uint8)
        ew_arr[..., 2] = np.where(in_e, np.clip(252 - sh * 22, 0, 255), ew_arr[..., 2]).astype(np.uint8)
    Image.fromarray(ew_arr, "RGBA").save(parts_dir / "eye_whites.png")

    # 5b. Aqua-cyan moving irises (`iris_l.png`, `iris_r.png`)
    for fn, (cx_e, cy_e) in (("iris_l.png", eye_l_c), ("iris_r.png", eye_r_c)):
        iris_arr = np.zeros((H, W, 4), dtype=np.uint8)
        dist = np.sqrt(((xx - cx_e) / 9.8) ** 2 + ((yy - (cy_e + 0.3)) / 9.5) ** 2)
        imask = np.clip((1.06 - dist) / 0.14, 0.0, 1.0)
        is_lash_or_white = ((yy < cy_e - 3.5) & (lum < 115)) | ((r > 224) & (g > 224) & (b > 224))
        for ch, rim_v in ((0, 28), (1, 108), (2, 128)):
            src_c = arr[..., ch].astype(np.float32)
            iris_arr[..., ch] = np.clip(np.where(is_lash_or_white, float(rim_v), src_c), 0, 255).astype(np.uint8)
        # Bright catchlight & crisp pupil
        hl = ((xx - (cx_e - 3.2)) / 2.3) ** 2 + ((yy - (cy_e - 3.0)) / 2.1) ** 2 <= 1.0
        iris_arr[hl, :3] = [255, 255, 255]
        pup = ((xx - cx_e) / 2.8) ** 2 + ((yy - (cy_e + 0.6)) / 3.2) ** 2 <= 1.0
        iris_arr[pup, 0] = np.clip(iris_arr[pup, 0] * 0.45, 0, 255).astype(np.uint8)
        iris_arr[pup, 1] = np.clip(iris_arr[pup, 1] * 0.55, 0, 255).astype(np.uint8)
        iris_arr[pup, 2] = np.clip(iris_arr[pup, 2] * 0.62, 0, 255).astype(np.uint8)
        iris_arr[..., 3] = np.clip(imask * 255, 0, 255).astype(np.uint8)
        Image.fromarray(iris_arr, "RGBA").save(parts_dir / fn)

    # 5c. Head mask + transparent eye sockets behind dark eyelashes & white bangs
    m_head = _soft_poly(
        H, W,
        [(220, 40), (456, 40), (458, 280), (404, 294), (338, 284), (274, 294), (218, 280)],
        feather=4.5,
    )
    m_head_clean = np.clip(m_head - m_ears * 0.85, 0, 1)
    head_cut = m_head_clean.copy()
    for cx_e, cy_e in (eye_l_c, eye_r_c):
        el_dist = ((xx - cx_e) / 14.5) ** 2 + ((yy - (cy_e + 0.6)) / 8.5) ** 2
        inside_eye = el_dist <= 1.0
        # Keep dark eyelashes opaque AND bright white bangs dipping down near upper eye (sat < 14, lum > 225, y < eye_y - 3)
        is_lash = lum < 105.0
        is_white_bang = (yy < cy_e - 3.2) & (lum > 222.0) & ((b - r) < 16.0)
        keep_front = is_lash | is_white_bang
        cut_alpha = np.where(inside_eye & (~keep_front), 0.0, 1.0).astype(np.float32)
        cut_soft = ndimage.gaussian_filter(cut_alpha, sigma=0.5)
        head_cut = np.where(inside_eye, head_cut * np.minimum(cut_alpha, cut_soft), head_cut)

    _apply_mask(base_im, head_cut).save(parts_dir / "head_face.png")
    _apply_mask(panic_im, m_head_clean).save(parts_dir / "head_panic.png")

    # 5d. `head_blink.png` & `head_smile.png` (cover dark open upper lash; sample skin tone cleanly!)
    skin_patch_mask = (xx >= 324) & (xx <= 352) & (yy >= 216) & (yy <= 230)
    skin_rgb = np.median(arr[skin_patch_mask, :3], axis=0) if skin_patch_mask.any() else np.array([252.0, 232.0, 224.0])
    sr, sg, sb = float(skin_rgb[0]), float(skin_rgb[1]), float(skin_rgb[2])
    print(f"[INFO] Sampled Fubuki skin RGB: ({sr:.0f}, {sg:.0f}, {sb:.0f})")

    for mode, fname in (("blink", "head_blink.png"), ("smile", "head_smile.png")):
        alpha_map = np.zeros((H, W), dtype=np.float32)
        for cx_e, cy_e in (eye_l_c, eye_r_c):
            # Taller oval covering 100% of dark open upper eyelid lash line cleanly!
            d_el = ((xx - cx_e) / 20.5) ** 2 + ((yy - (cy_e - 1.5)) / 14.5) ** 2
            pm = np.clip((1.06 - d_el) / 0.20, 0.0, 1.0)
            # Only preserve bright pure-white front hair strands (never dark brown upper eyelashes!)
            is_bang = (yy < cy_e - 3.5) & (lum > 226.0) & (np.abs(b - r) < 16.0)
            is_bang = ndimage.gaussian_filter(is_bang.astype(np.float32), sigma=0.45)
            alpha_map = np.maximum(alpha_map, pm * (1.0 - np.clip(is_bang * 1.15, 0.0, 1.0)))
        lid_grad = np.clip((eye_l_c[1] - 2.0 - yy.astype(np.float32)) / 12.0, 0.0, 1.0)
        patch = np.zeros((H, W, 4), dtype=np.uint8)
        patch[..., 0] = np.clip(sr - lid_grad * 4.0, 0, 255).astype(np.uint8)
        patch[..., 1] = np.clip(sg - lid_grad * 7.0, 0, 255).astype(np.uint8)
        patch[..., 2] = np.clip(sb - lid_grad * 8.0, 0, 255).astype(np.uint8)
        patch[..., 3] = np.clip(alpha_map * 255.0, 0, 255).astype(np.uint8)
        out_im = Image.fromarray(patch, "RGBA")
        out_im.alpha_composite(_draw_eye_arcs((W, H), [eye_l_c, eye_r_c], mode, mid_x))
        if mode == "smile":
            blush_a = Image.new("L", (W, H), 0)
            bd = ImageDraw.Draw(blush_a)
            bd.ellipse([eye_l_c[0] - 22, eye_l_c[1] + 12, eye_l_c[0] + 4, eye_l_c[1] + 25], fill=140)
            bd.ellipse([eye_r_c[0] - 4, eye_r_c[1] + 12, eye_r_c[0] + 22, eye_r_c[1] + 25], fill=140)
            blush_a = blush_a.filter(ImageFilter.GaussianBlur(radius=3.8))
            bl_arr = np.zeros((H, W, 4), dtype=np.uint8)
            bl_arr[..., 0] = 255; bl_arr[..., 1] = 128; bl_arr[..., 2] = 148; bl_arr[..., 3] = np.array(blush_a)
            bl_im = Image.fromarray(bl_arr, "RGBA")
            bl_im.alpha_composite(out_im)
            out_im = bl_im
        out_im.save(parts_dir / fname)

    # 5e. `mouth_closed.png` (covers open laughing mouth cleanly when not speaking -> cute `:3` cat-fang smile!)
    mc_a = Image.new("L", (W, H), 0)
    mx = mid_x
    my = 244.0
    # Sample open mouth exact bbox from pink/red mouth pixels
    mouth_roi = (xx >= 320) & (xx <= 358) & (yy >= 228) & (yy <= 264) & ((r - g) > 28) & ((r - b) > 25)
    if mouth_roi.any():
        my_ys, my_xs = np.where(mouth_roi)
        mx = float(my_xs.mean())
        my = float(my_ys.mean())
        ImageDraw.Draw(mc_a).ellipse([my_xs.min() - 8, my_ys.min() - 5, my_xs.max() + 9, my_ys.max() + 6], fill=255)
    else:
        ImageDraw.Draw(mc_a).ellipse([mx - 18, my - 12, mx + 18, my + 12], fill=255)
    print(f"[INFO] Measured Fubuki mouth center: ({mx:.1f}, {my:.1f})")
    mc_a = mc_a.filter(ImageFilter.GaussianBlur(radius=1.5))
    mc_arr = np.zeros((H, W, 4), dtype=np.uint8)
    mc_arr[..., 0] = int(sr); mc_arr[..., 1] = int(sg); mc_arr[..., 2] = int(sb)
    mc_arr[..., 3] = np.clip(np.array(mc_a, dtype=np.float32) * 1.18, 0, 255).astype(np.uint8)
    mc_im = Image.fromarray(mc_arr, "RGBA")
    ml = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0))
    mld = ImageDraw.Draw(ml, "RGBA")
    mld.line(
        [((mx - 9) * 2, (my - 1.5) * 2), ((mx - 4.5) * 2, (my + 1.5) * 2), (mx * 2, (my - 0.5) * 2), ((mx + 4.5) * 2, (my + 1.5) * 2), ((mx + 9) * 2, (my - 1.5) * 2)],
        fill=(138, 76, 84, 255), width=3, joint="curve",
    )
    mld.polygon([((mx + 4.2) * 2, (my + 0.6) * 2), ((mx + 5.6) * 2, (my + 3.8) * 2), ((mx + 7.2) * 2, (my + 0.2) * 2)], fill=(255, 254, 254, 255))
    mc_im.alpha_composite(ml.resize((W, H), Image.Resampling.LANCZOS))
    mc_im.save(parts_dir / "mouth_closed.png")

    # 6. GHOST-FREE 2-JOINT ARMS (using real jacket sleeves separated along exact sleeve/jacket gap!)
    # Viewer-left arm: shoulder=(246, 336), elbow=(196, 462), forearm+hand=(110..216, 442..610)
    # Viewer-right arm: shoulder=(430, 336), elbow=(478, 462), forearm+hand=(464..600, 442..610)
    m_upper_l = _soft_poly(
        H, W,
        [(270, 312), (242, 460), (156, 462), (186, 355), (222, 312)],
        feather=2.5,
    )
    m_fore_l = _soft_poly(
        H, W,
        [(240, 434), (218, 495), (188, 608), (82, 608), (86, 512), (156, 438)],
        feather=2.2,
    )
    m_upper_r = _soft_poly(
        H, W,
        [(406, 312), (454, 312), (490, 355), (520, 462), (434, 460)],
        feather=2.5,
    )
    m_fore_r = _soft_poly(
        H, W,
        [(436, 434), (520, 438), (594, 512), (602, 608), (488, 608), (458, 495)],
        feather=2.2,
    )
    # Exclude white front jacket flap that overlaps inside x=228..272, y=420..560
    m_torso_keep_l = _soft_poly(H, W, [(244, 392), (350, 392), (350, 645), (222, 645), (228, 520)], feather=2.0)
    m_torso_keep_r = _soft_poly(H, W, [(350, 392), (432, 392), (448, 520), (454, 645), (350, 645)], feather=2.0)
    m_upper_l = np.clip(m_upper_l - m_torso_keep_l * 0.96, 0, 1)
    m_fore_l = np.clip(m_fore_l - m_torso_keep_l * 0.98, 0, 1)
    m_upper_r = np.clip(m_upper_r - m_torso_keep_r * 0.96, 0, 1)
    m_fore_r = np.clip(m_fore_r - m_torso_keep_r * 0.98, 0, 1)

    _apply_mask(base_im, m_upper_l).save(parts_dir / "arm_l.png")
    _apply_mask(base_im, m_fore_l).save(parts_dir / "forearm_l.png")
    _apply_mask(base_im, m_upper_r).save(parts_dir / "arm_r.png")
    _apply_mask(base_im, m_fore_r).save(parts_dir / "forearm_r.png")

    # 7. Torso (jacket, sailor scarf, pleated skirt, thighs, stockings, sneakers flush at y=1078)
    sub_arms = ndimage.gaussian_filter(
        np.clip(ndimage.binary_dilation((m_upper_l + m_fore_l + m_upper_r + m_fore_r) > 0.25, iterations=1).astype(np.float32), 0, 1),
        sigma=0.7,
    )
    m_torso = _soft_poly(
        H, W,
        [(238, 272), (442, 272), (452, 420), (478, 610), (450, 1080), (226, 1080), (198, 610), (224, 420)],
        feather=2.5,
    )
    m_torso = np.clip(m_torso * (1.0 - sub_arms * 0.95), 0, 1)
    # Keep inner torso front panels & ENTIRE right black leg 100% opaque IN FRONT of wagging tail!
    torso_base = _apply_mask(base_im, np.maximum(m_torso, np.minimum(m_torso_keep_l + m_torso_keep_r, 1.0) * (a > 24)))
    # Subtract ONLY the outer protruding fox tail (strictly outside both legs/skirt: x > 426 OR tail lower curve below leg edge)
    ta_sub = np.array(Image.open(parts_dir / "tail.png"))[..., 3].astype(np.float32) / 255.0
    m_leg_protect = _soft_poly(H, W, [(224, 520), (424, 520), (424, 1080), (224, 1080)], feather=1.5)
    t_arr = np.array(torso_base)
    t_mask_keep = 1.0 - np.clip(ndimage.gaussian_filter(ta_sub, sigma=0.6) * (xx > 422) * (1.0 - m_leg_protect), 0, 1)
    t_arr[..., 3] = np.clip(t_arr[..., 3].astype(np.float32) * t_mask_keep, 0, 255).astype(np.uint8)
    cap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(cap, "RGBA").rounded_rectangle([318, 268, 360, 308], radius=14, fill=(int(sr), int(sg), int(sb), 255))
    cap.alpha_composite(Image.fromarray(t_arr, "RGBA"))
    cap.save(parts_dir / "torso.png")

    # Save thumb.png
    th_bg = Image.new("RGBA", (220, 220), (20, 24, 38, 255))
    hc = base_im.crop((185, 36, 495, 346)).resize((208, 208), Image.Resampling.LANCZOS)
    th_bg.alpha_composite(hc, (6, 8))
    th_bg.save(out_dir / "thumb.png")

    rig = {
        "width": W,
        "height": H,
        "fullBody": True,
        "bustZoom": 1.68,
        "bustFocusY": 0.44,
        "hasTail": True,
        "hasHagoromo": False,
        "hasCrownAcc": True,
        "hasLayeredEyes": True,
        "hasForearms": True,
        "restArmL": -0.18,
        "restArmR": 0.12,
        "headBox": [210, 42, 466, 294],
        "eyeLayer": {"maxDX": 5.5, "maxDY": 3.4},
        "pivots": {
            "neck": [338, 286],
            "shoulderL": [246, 340],
            "elbowL": [196, 462],
            "shoulderR": [430, 340],
            "elbowR": [478, 462],
            "templeL": [266, 224],
            "templeR": [412, 224],
            "crown": [338, 128],
            "tail": [400, 680],
        },
        "face": {
            "eyeL": [round(eye_l_c[0] / W, 4), round(eye_l_c[1] / H, 4)],
            "eyeR": [round(eye_r_c[0] / W, 4), round(eye_r_c[1] / H, 4)],
            "mouth": [round(mx / W, 4), round(my / H, 4)],
            "center": [round(mid_x / W, 4), round(eye_l_c[1] / H, 4)],
            "eyeRadius": 0.022,
            "mouthRadius": 0.020,
            "faceRadius": 0.075,
        },
    }
    (out_dir / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"[OK] Built coherent 17-part full-body rig: {out_dir}")
    return {"eye_l": eye_l_c, "eye_r": eye_r_c, "mid_x": mid_x, "skin": (sr, sg, sb), "mouth": (mx, my)}


def _build_glasses_variant(src_dir: Path, dst_dir: Path, info: dict) -> None:
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    shutil.copytree(src_dir, dst_dir)
    gl = Image.open(GLASSES_PNG).convert("RGBA")
    eye_l, eye_r = info["eye_l"], info["eye_r"]
    eye_span = eye_r[0] - eye_l[0]
    gw = int(round(eye_span * 1.92))
    gh = int(round(gl.height * (gw / gl.width)))
    gl_r = gl.resize((gw, gh), Image.Resampling.LANCZOS)
    gx = int(round(0.5 * (eye_l[0] + eye_r[0]) - gw / 2))
    gy = int(round(0.5 * (eye_l[1] + eye_r[1]) - gh * 0.50))

    # Composite crimson semi-rimless glasses onto face overlays ABOVE moving iris windows!
    for fname in ("head_face.png", "head_blink.png", "head_smile.png", "head_panic.png"):
        p = dst_dir / "parts" / fname
        if p.exists():
            im = Image.open(p).convert("RGBA")
            im.alpha_composite(gl_r, (gx, gy))
            im.save(p)
    norm = Image.open(dst_dir / "normal.png").convert("RGBA")
    norm.alpha_composite(gl_r, (gx, gy))
    norm.save(dst_dir / "normal.png")
    th_bg = Image.new("RGBA", (220, 220), (20, 24, 38, 255))
    hc = norm.crop((185, 36, 495, 346)).resize((208, 208), Image.Resampling.LANCZOS)
    th_bg.alpha_composite(hc, (6, 8))
    th_bg.save(dst_dir / "thumb.png")
    print(f"[OK] Built Glasses Fubuki full-body rig: {dst_dir} (glasses {gw}x{gh} at ({gx},{gy}))")


def _kurokami_recolor_rgba(im: Image.Image, mode: str = "body", skin_rgb: tuple[float, float, float] = (252, 232, 224)) -> Image.Image:
    """Skin-protected obsidian-black + ruby-crimson Kurokami Alter palette transform."""
    arr = np.array(im.convert("RGBA"))
    r = arr[..., 0].astype(np.float32)
    g = arr[..., 1].astype(np.float32)
    b = arr[..., 2].astype(np.float32)
    a = arr[..., 3]
    vis = a > 12
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    H, W = a.shape
    yy = np.arange(H)[:, None]
    xx = np.arange(W)[None, :]

    if mode == "iris":
        # Glowing ruby-crimson irises!
        nr = np.clip(145.0 + lum * 0.62, 0, 255)
        ng = np.clip(lum * 0.20, 0, 255)
        nb = np.clip(lum * 0.24 + 14.0, 0, 255)
        keep_hl = (r > 235) & (g > 235) & (b > 235)
        arr[..., 0] = np.where(vis & (~keep_hl), nr, r).astype(np.uint8)
        arr[..., 1] = np.where(vis & (~keep_hl), ng, g).astype(np.uint8)
        arr[..., 2] = np.where(vis & (~keep_hl), nb, b).astype(np.uint8)
        return Image.fromarray(arr, "RGBA")

    # Detect warm skin pixels accurately so face, neck, thighs & hands remain healthy warm anime peach!
    is_skin = vis & ((r - b) > 14.0) & ((r - g) >= 5.0) & (r > 185.0) & (g > 140.0)
    # Detect bright pink inner ear (preserve soft crimson-pink ear interior!)
    is_ear_in = is_skin & (yy < 160)
    # Detect aqua-cyan scarf/trim/sneaker accents -> turn glowing ruby-crimson!
    is_cyan = vis & (~is_skin) & ((b - r) > 20.0) & ((g - r) > 12.0)
    # Detect white/cool-grey hair, ears, coat, tail, white stocking -> turn glossy shaded obsidian black!
    # Protect eye whites strictly inside the two small eye ellipses (NOT white front bangs between eyes!)
    is_eye_white = (
        ((((xx - 310.0) / 16.5) ** 2 + ((yy - 210.0) / 9.5) ** 2) <= 1.0)
        | ((((xx - 370.4) / 16.5) ** 2 + ((yy - 210.0) / 9.5) ** 2) <= 1.0)
    ) & (lum > 205)
    is_face_teeth = ((((xx - 339.8) / 16.0) ** 2 + ((yy - 249.0) / 10.0) ** 2) <= 1.0) & (lum > 215)
    is_light_fabric = vis & (~is_skin) & (~is_cyan) & (~is_eye_white) & (~is_face_teeth) & (lum > 105.0) & (sat < 38.0)
    # Avoid blacking out sneaker white laces/soles slightly — turn them sleek dark slate/crimson!
    is_sole = is_light_fabric & (yy > 1056)

    nr, ng, nb = r.copy(), g.copy(), b.copy()
    # Cool glossy obsidian shading preserving anime highlight bands
    obs_l = np.clip(22.0 + (lum - 105.0) * 0.42, 16.0, 92.0)
    nr = np.where(is_light_fabric, obs_l, nr)
    ng = np.where(is_light_fabric, obs_l * 0.96, ng)
    nb = np.where(is_light_fabric, obs_l * 1.08 + 4.0, nb)
    nr = np.where(is_sole, np.clip(obs_l + 18, 0, 255), nr)

    # Ruby-crimson accents (scarf, trim, sneakers!)
    nr = np.where(is_cyan, np.clip(140.0 + lum * 0.56, 0, 255), nr)
    ng = np.where(is_cyan, np.clip(lum * 0.16, 0, 255), ng)
    nb = np.where(is_cyan, np.clip(lum * 0.22 + 18.0, 0, 255), nb)

    # Subtle crimson tint on inner fox ears
    nr = np.where(is_ear_in, np.clip(r * 0.72 + 40, 0, 255), nr)
    ng = np.where(is_ear_in, np.clip(g * 0.40, 0, 255), ng)
    nb = np.where(is_ear_in, np.clip(b * 0.45, 0, 255), nb)

    # Erase cute Sukonbu white mascot hairclip (on viewer's right bangs near x=374..414, y=132..172)
    clip_m = (xx >= 374) & (xx <= 416) & (yy >= 132) & (yy <= 174) & (~is_skin)
    if mode in ("head", "body"):
        nr = np.where(clip_m & vis, 38.0 + (lum - 100) * 0.22, nr)
        ng = np.where(clip_m & vis, 36.0 + (lum - 100) * 0.22, ng)
        nb = np.where(clip_m & vis, 44.0 + (lum - 100) * 0.24, nb)

    # Subtle dark yellow ear tag -> antique crimson-gold
    is_tag = vis & (yy >= 120) & (yy <= 170) & (xx < 268) & ((r - b) > 55) & (g > 150)
    nr = np.where(is_tag, 196.0, nr)
    ng = np.where(is_tag, 54.0, ng)
    nb = np.where(is_tag, 68.0, nb)

    arr[..., 0] = np.clip(nr, 0, 255).astype(np.uint8)
    arr[..., 1] = np.clip(ng, 0, 255).astype(np.uint8)
    arr[..., 2] = np.clip(nb, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _build_kurokami_variant(src_dir: Path, dst_dir: Path, info: dict) -> None:
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    shutil.copytree(src_dir, dst_dir)
    for fn in ("tail.png", "back_hair.png", "torso.png", "arm_l.png", "arm_r.png", "forearm_l.png", "forearm_r.png", "side_hair_l.png", "side_hair_r.png", "crown_acc.png"):
        p = dst_dir / "parts" / fn
        if p.exists():
            _kurokami_recolor_rgba(Image.open(p), "body", info["skin"]).save(p)
    for fn in ("head_face.png", "head_panic.png"):
        p = dst_dir / "parts" / fn
        if p.exists():
            _kurokami_recolor_rgba(Image.open(p), "head", info["skin"]).save(p)
    for fn in ("iris_l.png", "iris_r.png"):
        p = dst_dir / "parts" / fn
        if p.exists():
            _kurokami_recolor_rgba(Image.open(p), "iris", info["skin"]).save(p)
    norm = _kurokami_recolor_rgba(Image.open(dst_dir / "normal.png"), "body", info["skin"])
    norm.save(dst_dir / "normal.png")
    th_bg = Image.new("RGBA", (220, 220), (20, 24, 38, 255))
    hc = norm.crop((185, 36, 495, 346)).resize((208, 208), Image.Resampling.LANCZOS)
    th_bg.alpha_composite(hc, (6, 8))
    th_bg.save(dst_dir / "thumb.png")
    # Fill tiny interior holes inside black tail tip (e.g. from white highlight)
    for fn in ("tail.png",):
        tp = dst_dir / "parts" / fn
        if tp.exists():
            ta = np.array(Image.open(tp).convert("RGBA"))
            tfg = ta[..., 3] > 28
            tholes = ndimage.binary_fill_holes(tfg) & (~tfg)
            if tholes.any():
                med_rgb = np.median(ta[tfg, :3], axis=0)
                ta[tholes, 0] = int(med_rgb[0]); ta[tholes, 1] = int(med_rgb[1]); ta[tholes, 2] = int(med_rgb[2]); ta[tholes, 3] = 255
                Image.fromarray(ta, "RGBA").save(tp)
    print(f"[OK] Built Kurokami Fubuki full-body rig: {dst_dir}")


def _save_dark_preview(rig_dir: Path, out_png: Path) -> None:
    """Quick static composite check of assembled rig parts on dark desktop #0e121a."""
    bg = Image.new("RGBA", (CANVAS_W, CANVAS_H), (14, 18, 26, 255))
    for fn in ("tail.png", "back_hair.png", "torso.png", "arm_r.png", "forearm_r.png", "eye_whites.png", "iris_l.png", "iris_r.png", "head_face.png", "mouth_closed.png", "side_hair_l.png", "side_hair_r.png", "crown_acc.png", "arm_l.png", "forearm_l.png"):
        p = rig_dir / "parts" / fn
        if p.exists():
            bg.alpha_composite(Image.open(p).convert("RGBA"))
    # Draw crisp bright baseline at y=1079 to inspect sole grounding
    ImageDraw.Draw(bg, "RGBA").line([(0, 1079), (719, 1079)], fill=(56, 240, 180, 255), width=2)
    bg.save(out_png)


def main() -> None:
    default_dir = MODELS / "fubuki-full-rig"
    glasses_dir = MODELS / "fubuki-glasses-full-rig"
    kurokami_dir = MODELS / "fubuki-kurokami-full-rig"
    info = _build_base_fubuki_rig(default_dir)
    _build_glasses_variant(default_dir, glasses_dir, info)
    _build_kurokami_variant(default_dir, kurokami_dir, info)
    _save_dark_preview(default_dir, SCRATCH / "check_fubuki_full_rig.png")
    _save_dark_preview(glasses_dir, SCRATCH / "check_fubuki_glasses_rig.png")
    _save_dark_preview(kurokami_dir, SCRATCH / "check_fubuki_kurokami_rig.png")
    # Also save blink & smile zoom checks on default rig
    bg_b = Image.new("RGBA", (CANVAS_W, CANVAS_H), (14, 18, 26, 255))
    bg_s = Image.new("RGBA", (CANVAS_W, CANVAS_H), (14, 18, 26, 255))
    for bg, expr in ((bg_b, "head_blink.png"), (bg_s, "head_smile.png")):
        for fn in ("tail.png", "back_hair.png", "torso.png", "arm_r.png", "forearm_r.png", "eye_whites.png", "iris_l.png", "iris_r.png", "head_face.png", "mouth_closed.png", expr, "side_hair_l.png", "side_hair_r.png", "crown_acc.png", "arm_l.png", "forearm_l.png"):
            p = default_dir / "parts" / fn
            if p.exists():
                bg.alpha_composite(Image.open(p).convert("RGBA"))
    bg_b.crop((210, 120, 466, 300)).save(SCRATCH / "check_fubuki_blink.png")
    bg_s.crop((210, 120, 466, 300)).save(SCRATCH / "check_fubuki_smile.png")


if __name__ == "__main__":
    main()
