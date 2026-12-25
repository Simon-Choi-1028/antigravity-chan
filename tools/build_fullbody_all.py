"""
Build 100% coherent, single-artist FULL-BODY + BUST assets for ALL SD, Pixel, and Gekkiga models
(ZERO Frankenstein head-swaps, ZERO pasted belts, shoe soles dead-flush at y=1078..1079 / bottom row):

  - models/antigravity-sd/      (720x1080 fullBody SD from Nano Banana chibi_tpose)
  - models/codex-sd/            (720x1080 fullBody SD from coherent codex_chan_chibi_fullbody)
  - models/claude-sd/           (720x1080 fullBody SD from coherent claude_chan_chibi_apose)
  - models/fubuki-sd/           (720x1080 fullBody SD from coherent shirakami_fubuki_chibi_fullbody)
  - models/antigravity-pixel/   (full_a.png 90x135 + full_b.png 60x90, soles flush on row gh-1)
  - models/fubuki-pixel/        (normal.png 90x90 + full.png 90x135 + thumb.png from fubuki_16bit_pixel_sprite)
  - models/antigravity-gekkiga/ (full_normal.png + full_panic.png 720x1080, boots flush at y=1078..1079)
  - models/fubuki-gekkiga/      (normal/panic 720x720 + full_normal/full_panic 720x1080 + meta.json + thumb.png)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
ART = Path(r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e")
SCRATCH = ART / "scratch"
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


sys.path.insert(0, str(ROOT / "tools"))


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


def _synthesize_panic(im: Image.Image, eye_frac_y: float = 0.30) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    h, w = arr.shape[:2]
    alpha = arr[..., 3]
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    gloom = np.clip(0.34 - np.abs(yy - (eye_frac_y - 0.03)) * 2.8, 0.0, 0.25)
    m = (alpha > 90) & (yy > max(0.04, eye_frac_y - 0.14)) & (yy < eye_frac_y + 0.09)
    for ch, f in ((0, -28.0), (1, -18.0), (2, 18.0)):
        arr[..., ch] = np.where(m, np.clip(arr[..., ch] + gloom * f * 2.2, 0, 255), arr[..., ch]).astype(np.uint8)
    out = Image.fromarray(arr, "RGBA")
    d = ImageDraw.Draw(out, "RGBA")
    for cx, cy, rx, ry in (
        (int(w * 0.26), int(h * (eye_frac_y - 0.08)), 10, 14),
        (int(w * 0.74), int(h * (eye_frac_y - 0.06)), 9, 12),
    ):
        pts = [(cx, cy - ry * 1.4), (cx + rx * 0.9, cy), (cx + rx * 0.7, cy + ry * 0.8), (cx, cy + ry), (cx - rx * 0.7, cy + ry * 0.8), (cx - rx * 0.9, cy)]
        d.polygon(pts, fill=(180, 248, 255, 245), outline=(30, 44, 68, 255), width=2)
    return out


def _build_coherent_sd_rig(
    out_dir: Path,
    full_im: Image.Image,
    neck_xy: tuple[int, int],
    sh_l: tuple[int, int],
    sh_r: tuple[int, int],
    arm_l_poly: list[tuple[int, int]],
    arm_r_poly: list[tuple[int, int]],
    head_poly: list[tuple[int, int]],
    side_l_poly: list[tuple[int, int]],
    side_r_poly: list[tuple[int, int]],
    crown_mask: np.ndarray | None,
    crown_pivot: tuple[int, int],
    tail_poly: list[tuple[int, int]] | None,
    tail_pivot: tuple[int, int],
    face_meta: dict,
    rest_arm_l: float = 0.0,
    rest_arm_r: float = 0.0,
    bust_zoom: float = 1.56,
    bust_focus_y: float = 0.44,
    strip_under_collar_hair: bool = False,
    arm_color_filter: str | None = None,
    back_hair_y_end: int | None = None,
    inpaint_tail_behind_arm_r: bool = False,
) -> None:
    W, H = 720, 1080
    parts_dir = out_dir / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    nx, ny = neck_xy
    eye_fy = face_meta["eyeL"][1]

    panic_im = _synthesize_panic(full_im, eye_frac_y=eye_fy)
    full_im.save(out_dir / "normal.png")
    panic_im.save(out_dir / "panic.png")

    m_arm_l = _soft_poly(H, W, arm_l_poly, feather=2.2)
    m_arm_r = _soft_poly(H, W, arm_r_poly, feather=2.2)

    if arm_color_filter == "codex_sleeve":
        # Keep only dark charcoal blazer, emerald cuff piping, white wrist cuff, or warm hand skin — NOT long white back hair!
        f_arr = np.array(full_im.convert("RGBA"))
        fr, fg, fb, fa = f_arr[..., 0].astype(np.float32), f_arr[..., 1].astype(np.float32), f_arr[..., 2].astype(np.float32), f_arr[..., 3]
        flum = 0.299 * fr + 0.587 * fg + 0.114 * fb
        yy = np.arange(H)[:, None]
        is_sleeve_or_hand = (
            (fa > 20)
            & (
                (flum < 168.0)
                | ((fg - fr) > 10.0)
                | ((fr - fb) > 10.0)
                | ((yy >= 635) & (yy <= 690) & (flum < 238.0))
            )
        ).astype(np.float32)
        keep_sh = ndimage.gaussian_filter(is_sleeve_or_hand, sigma=0.7)
        # Keep cuff/hand completely solid once outside hair width (x < 176 or x > 544)
        xx = np.arange(W)[None, :]
        outer_hand = ((xx < 178) | (xx > 542)).astype(np.float32)
        sh_f = np.maximum(keep_sh, outer_hand)
        m_arm_l = np.clip(m_arm_l * sh_f, 0, 1)
        m_arm_r = np.clip(m_arm_r * sh_f, 0, 1)

    # Tail (strictly behind torso/legs)
    has_tail = tail_poly is not None
    ta_sub = np.zeros((H, W), dtype=np.float32)
    if tail_poly is not None:
        m_tail = _soft_poly(H, W, tail_poly, feather=3.0)
        if not inpaint_tail_behind_arm_r:
            # Protect thigh/skirt/right-hand area so tail stays cleanly behind legs & hand
            m_tail = np.clip(m_tail - m_arm_r * 0.98, 0, 1)
        m_leg_block = _soft_poly(H, W, [(180, 480), (432, 480), (432, 1080), (180, 1080)], feather=2.0)
        m_tail_vis = np.clip(m_tail - m_leg_block * 0.98, 0, 1)
        _tl_im = _apply_mask(full_im, m_tail_vis)
        _ta = np.array(_tl_im)
        if inpaint_tail_behind_arm_r:
            # Fill sleeve/hand overlap inside Fubuki SD's smooth white fluffy tail so waving arm_r shows continuous white fur!
            yy = np.arange(H)[:, None]
            xx = np.arange(W)[None, :]
            arm_overlap = (m_arm_r > 0.12) & (xx >= 445) & (xx <= 595) & (yy >= 600) & (yy <= 746) & (_ta[..., 3] > 20)
            if arm_overlap.any():
                _ta[arm_overlap, 0] = 240
                _ta[arm_overlap, 1] = 243
                _ta[arm_overlap, 2] = 248
                _ta[arm_overlap, 3] = 255
        _tlbl, _tnum = ndimage.label(_ta[..., 3] > 28)
        if _tnum > 1:
            _tcnt = np.bincount(_tlbl.ravel()); _tcnt[0] = 0
            _ta[..., 3] = np.where(_tlbl == int(_tcnt.argmax()), _ta[..., 3], 0).astype(np.uint8)
        Image.fromarray(_ta, "RGBA").save(parts_dir / "tail.png")
        ta_sub = _ta[..., 3].astype(np.float32) / 255.0

    # Arms
    _apply_mask(full_im, m_arm_l).save(parts_dir / "arm_l.png")
    _apply_mask(full_im, m_arm_r).save(parts_dir / "arm_r.png")

    # Torso (narrow central body so outer fingertips & chopped outer hair NEVER stick to torso.png!)
    m_arm_sub = ndimage.gaussian_filter(
        ndimage.binary_dilation((m_arm_l + m_arm_r) > 0.22, iterations=2).astype(np.float32),
        sigma=0.7,
    )
    m_torso = _soft_poly(
        H, W,
        [(nx - 115, ny - 12), (nx + 115, ny - 12), (nx + 145, 760), (nx + 135, 1080), (nx - 135, 1080), (nx - 145, 760)],
        feather=2.5,
    )
    m_torso = np.clip(m_torso * (1.0 - m_arm_sub * 0.96), 0, 1)
    if has_tail:
        m_leg_prot = _soft_poly(H, W, [(180, 480), (432, 480), (432, 1080), (180, 1080)], feather=1.5)
        m_torso = np.clip(m_torso * (1.0 - np.clip(ta_sub * (1.0 - m_leg_prot), 0, 1)), 0, 1)
    torso_im = _apply_mask(full_im, m_torso)

    if strip_under_collar_hair:
        # Clean the two tiny violet hair-tip chevrons beneath Antigravity-chan SD's collar
        tarr = np.array(torso_im)
        tr, tg, tb, ta = tarr[..., 0].astype(np.float32), tarr[..., 1].astype(np.float32), tarr[..., 2].astype(np.float32), tarr[..., 3]
        yy = np.arange(H)[:, None]
        xx = np.arange(W)[None, :]
        is_violet_tip = (yy >= ny + 14) & (yy <= ny + 62) & ((xx < 268) | (xx > 452)) & (tb > tg + 14)
        tarr[..., 3] = np.where(is_violet_tip, 0, ta).astype(np.uint8)
        torso_im = Image.fromarray(tarr, "RGBA")

    cap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(cap, "RGBA").rounded_rectangle([nx - 28, ny - 22, nx + 28, ny + 22], radius=14, fill=(252, 232, 222, 255))
    cap.alpha_composite(torso_im)
    cap.save(parts_dir / "torso.png")

    # Crown accessories (fox ears / dragon horns / starburst flower)
    has_crown = crown_mask is not None
    if crown_mask is not None:
        _apply_mask(full_im, crown_mask).save(parts_dir / "crown_acc.png")
    else:
        Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(parts_dir / "crown_acc.png")

    # Head layer (subtract only crown where cleanly detached, and only arms below chin)
    m_head = _soft_poly(H, W, head_poly, feather=4.0)
    if crown_mask is not None:
        m_head = np.clip(m_head - crown_mask * 0.90, 0, 1)
    arm_below = m_arm_sub.copy()
    arm_below[:ny + 10, :] = 0.0
    m_head = np.clip(m_head * (1.0 - arm_below * 0.9), 0, 1)
    head_im = _apply_mask(full_im, m_head)
    head_panic_im = _apply_mask(panic_im, m_head)
    head_im.save(parts_dir / "head_face.png")
    head_panic_im.save(parts_dir / "head_panic.png")

    # Back hair depth & swaying side hair locks (extend continuous back hair behind Codex's waving arms!)
    bh_end = back_hair_y_end if back_hair_y_end is not None else (ny + 60)
    m_back = _soft_poly(H, W, [(70, 130), (650, 130), (650, bh_end), (70, bh_end)], feather=7.0)
    if back_hair_y_end is None:
        m_back = np.clip(m_back * (1.0 - m_arm_sub * 0.98), 0, 1)
    else:
        # Remove dark charcoal sleeves/hands from Codex back_hair so only bright silky hair stays behind!
        b_arr_src = np.array(full_im.convert("RGBA"))
        br, bg_c, bb_c = b_arr_src[..., 0].astype(np.float32), b_arr_src[..., 1].astype(np.float32), b_arr_src[..., 2].astype(np.float32)
        blum = 0.299 * br + 0.587 * bg_c + 0.114 * bb_c
        yy = np.arange(H)[:, None]
        is_dark_blazer = (yy > ny + 10) & (blum < 155.0)
        is_skin_hand = (yy > 620) & ((br - bb_c) > 12.0)
        m_back = np.clip(m_back * (1.0 - ndimage.gaussian_filter((is_dark_blazer | is_skin_hand).astype(np.float32), sigma=0.7)), 0, 1)
    bh_arr = np.array(_apply_mask(full_im, m_back))
    bv = bh_arr[..., 3] > 12
    for ch in range(3):
        bh_arr[..., ch] = np.where(bv, np.clip(bh_arr[..., ch].astype(np.float32) * 0.80 + 34, 0, 255), bh_arr[..., ch]).astype(np.uint8)
    Image.fromarray(bh_arr, "RGBA").save(parts_dir / "back_hair.png")

    _apply_mask(head_im, _soft_poly(H, W, side_l_poly, feather=5.0)).save(parts_dir / "side_hair_l.png")
    _apply_mask(head_im, _soft_poly(H, W, side_r_poly, feather=5.0)).save(parts_dir / "side_hair_r.png")

    # When restArmL/R rotates T-pose arms down into relaxed A-pose, save composite A-pose as normal.png
    # so derived pixel-art sprites (`antigravity-pixel`) inherit the natural relaxed pose!
    if abs(rest_arm_l) > 0.05 or abs(rest_arm_r) > 0.05:
        comp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        comp.alpha_composite(Image.fromarray(bh_arr, "RGBA"))
        comp.alpha_composite(cap)
        arm_l_im = _apply_mask(full_im, m_arm_l).rotate(
            float(np.rad2deg(-rest_arm_l)), center=sh_l, resample=Image.Resampling.BICUBIC
        )
        arm_r_im = _apply_mask(full_im, m_arm_r).rotate(
            float(np.rad2deg(-rest_arm_r)), center=sh_r, resample=Image.Resampling.BICUBIC
        )
        comp.alpha_composite(arm_l_im)
        comp.alpha_composite(arm_r_im)
        comp.alpha_composite(head_im)
        if crown_mask is not None:
            comp.alpha_composite(_apply_mask(full_im, crown_mask))
        comp.save(out_dir / "normal.png")

    # Update thumb.png from crisp coherent face/head
    th_bg = Image.new("RGBA", (220, 220), (20, 24, 38, 255))
    h_crop = full_im.crop((90, 24, 630, ny + 72))
    h_crop.thumbnail((204, 204), Image.Resampling.LANCZOS)
    th_bg.alpha_composite(h_crop, ((220 - h_crop.width) // 2, 10))
    th_bg.save(out_dir / "thumb.png")

    rig = {
        "width": W,
        "height": H,
        "fullBody": True,
        "bustZoom": bust_zoom,
        "bustFocusY": bust_focus_y,
        "hasTail": has_tail,
        "hasHagoromo": False,
        "hasCrownAcc": has_crown,
        "restArmL": rest_arm_l,
        "restArmR": rest_arm_r,
        "pivots": {
            "neck": [nx, ny],
            "shoulderL": list(sh_l),
            "shoulderR": list(sh_r),
            "templeL": [int((side_l_poly[0][0] + side_l_poly[1][0]) / 2), int(ny * 0.62)],
            "templeR": [int((side_r_poly[0][0] + side_r_poly[1][0]) / 2), int(ny * 0.62)],
            "crown": list(crown_pivot),
            "tail": list(tail_pivot),
        },
        "face": face_meta,
    }
    (out_dir / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"[OK] Built coherent 720x1080 SD rig: {out_dir}")


def build_all_sd() -> None:
    W, H = 720, 1080

    # 1. Antigravity-chan SD (single coherent Nano Banana chibi T-pose -> grounded at y=1078 + cleaned hair chevrons!)
    ag_src = ART / "antigravity_chan_chibi_tpose_1798192949038.jpg"
    ag_raw = extract_white_bg_clean(ag_src, gap_zones=[(0.46, 0.72, 0.54, 0.92)])
    # Drop detached halo ring (separate component strictly above y=0.22 * H) so live halo.png tracks cleanly!
    a_arr = np.array(ag_raw)
    flbl, fnum = ndimage.label(a_arr[..., 3] > 28)
    if fnum > 1:
        fcnt = np.bincount(flbl.ravel()); fcnt[0] = 0
        main_id = int(fcnt.argmax())
        keep = np.zeros(fnum + 1, dtype=bool); keep[main_id] = True
        for cid in range(1, fnum + 1):
            if cid != main_id and fcnt[cid] >= 180:
                if np.where(flbl == cid)[0].max() >= int(a_arr.shape[0] * 0.22):
                    keep[cid] = True
        a_arr[..., 3] = np.where(keep[flbl], a_arr[..., 3], 0).astype(np.uint8)
    ag_full = fit_720x1080(Image.fromarray(a_arr, "RGBA"), top_pad=116, bot_pad=1, max_w_frac=0.94)
    _build_coherent_sd_rig(
        MODELS / "antigravity-sd",
        ag_full,
        neck_xy=(360, 536),
        sh_l=(268, 568),
        sh_r=(452, 568),
        arm_l_poly=[(64, 520), (272, 520), (272, 660), (64, 660)],
        arm_r_poly=[(448, 520), (656, 520), (656, 660), (448, 660)],
        head_poly=[(86, 20), (634, 20), (634, 548), (500, 562), (360, 550), (220, 562), (86, 548)],
        side_l_poly=[(95, 240), (242, 240), (246, 544), (100, 544)],
        side_r_poly=[(478, 240), (625, 240), (620, 544), (474, 544)],
        crown_mask=None,
        crown_pivot=(360, 140),
        tail_poly=None,
        tail_pivot=(360, 760),
        face_meta={"eyeL": [0.42, 0.36], "eyeR": [0.58, 0.36], "mouth": [0.50, 0.43], "center": [0.50, 0.36], "eyeRadius": 0.04, "mouthRadius": 0.035, "faceRadius": 0.14},
        rest_arm_l=-0.92,
        rest_arm_r=0.92,
        strip_under_collar_hair=True,
    )

    # 2. Shirakami Fubuki SD (100% coherent Nano Banana chibi full-body!)
    fb_raw = extract_white_bg_clean(
        ART / "shirakami_fubuki_chibi_fullbody_1798205850160.jpg",
        gap_zones=[(0.46, 0.72, 0.54, 0.90), (0.20, 0.60, 0.25, 0.70), (0.75, 0.60, 0.80, 0.70)],
    )
    fb_full = fit_720x1080(fb_raw, top_pad=42, bot_pad=1, max_w_frac=0.94)
    fb_ears = _soft_poly(H, W, [(100, 20), (570, 20), (570, 210), (432, 210), (412, 165), (242, 165), (222, 210), (100, 210)], feather=3.5)
    fb_ahoge = _soft_poly(H, W, [(275, 50), (382, 50), (382, 165), (275, 165)], feather=3.0)
    _build_coherent_sd_rig(
        MODELS / "fubuki-sd",
        fb_full,
        neck_xy=(328, 512),
        sh_l=(212, 560),
        sh_r=(444, 560),
        # Tight sleeve+hand polygons; white tail behind arm_r is smoothly filled so waving shows ZERO black gap!
        arm_l_poly=[(210, 534), (222, 568), (190, 668), (180, 766), (52, 766), (56, 686), (156, 616)],
        arm_r_poly=[(438, 534), (488, 600), (596, 688), (596, 744), (502, 746), (486, 695), (458, 646), (434, 578)],
        head_poly=[(96, 30), (566, 30), (566, 520), (460, 536), (328, 516), (196, 536), (96, 520)],
        side_l_poly=[(108, 250), (224, 250), (226, 520), (108, 520)],
        side_r_poly=[(418, 250), (552, 250), (552, 540), (418, 540)],
        crown_mask=np.clip(fb_ears - fb_ahoge * 0.9, 0, 1),
        crown_pivot=(328, 178),
        tail_poly=[(416, 488), (668, 488), (668, 868), (416, 868)],
        tail_pivot=(436, 765),
        face_meta={"eyeL": [0.367, 0.348], "eyeR": [0.547, 0.348], "mouth": [0.456, 0.411], "center": [0.457, 0.348], "eyeRadius": 0.044, "mouthRadius": 0.035, "faceRadius": 0.14},
        inpaint_tail_behind_arm_r=True,
    )

    # 3. Codex-chan SD (100% coherent Nano Banana White Dragon Maiden chibi full-body!)
    cx_raw = extract_white_bg_clean(
        ART / "codex_chan_chibi_fullbody_1798205924133.jpg",
        gap_zones=[(0.46, 0.72, 0.54, 0.90)],
    )
    cx_full = fit_720x1080(cx_raw, top_pad=42, bot_pad=1, max_w_frac=0.94)
    cx_horn_l = _soft_poly(H, W, [(148, 24), (274, 24), (254, 260), (148, 260)], feather=3.0)
    cx_horn_r = _soft_poly(H, W, [(446, 24), (572, 24), (572, 260), (466, 260)], feather=3.0)
    _build_coherent_sd_rig(
        MODELS / "codex-sd",
        cx_full,
        neck_xy=(360, 456),
        sh_l=(262, 488),
        sh_r=(458, 488),
        arm_l_poly=[(266, 480), (276, 520), (236, 626), (202, 744), (92, 744), (104, 646), (206, 540)],
        arm_r_poly=[(454, 480), (514, 540), (616, 646), (628, 744), (518, 744), (484, 626), (444, 520)],
        head_poly=[(140, 24), (580, 24), (580, 466), (480, 476), (360, 460), (240, 476), (140, 466)],
        side_l_poly=[(150, 220), (262, 220), (266, 460), (150, 460)],
        side_r_poly=[(458, 220), (570, 220), (570, 460), (454, 460)],
        crown_mask=np.clip(np.maximum(cx_horn_l, cx_horn_r), 0, 1),
        crown_pivot=(360, 160),
        tail_poly=[(438, 704), (636, 704), (636, 876), (438, 876)],
        tail_pivot=(454, 792),
        face_meta={"eyeL": [0.406, 0.311], "eyeR": [0.592, 0.311], "mouth": [0.500, 0.374], "center": [0.500, 0.311], "eyeRadius": 0.044, "mouthRadius": 0.032, "faceRadius": 0.14},
        bust_zoom=1.42,
        bust_focus_y=0.47,
        arm_color_filter="codex_sleeve",
        back_hair_y_end=695,
    )

    # 4. Claude-chan SD (100% coherent Nano Banana Literary Ojou-sama chibi full-body!)
    cl_raw = extract_white_bg_clean(
        ART / "claude_chan_chibi_apose_1798206014106.jpg",
        gap_zones=[
            (0.46, 0.72, 0.54, 0.90),
            (0.18, 0.20, 0.26, 0.36),  # left outer bob curl gap
            (0.74, 0.20, 0.82, 0.36),  # right outer bob curl gap
        ],
    )
    cl_full = fit_720x1080(cl_raw, top_pad=42, bot_pad=1, max_w_frac=0.94)
    cl_flower = _soft_poly(H, W, [(172, 198), (242, 198), (242, 268), (172, 268)], feather=2.5)
    _build_coherent_sd_rig(
        MODELS / "claude-sd",
        cl_full,
        neck_xy=(360, 444),
        sh_l=(262, 478),
        sh_r=(458, 478),
        arm_l_poly=[(266, 470), (274, 514), (232, 622), (204, 758), (94, 758), (104, 668), (210, 540)],
        arm_r_poly=[(454, 470), (510, 540), (616, 668), (626, 758), (516, 758), (488, 622), (446, 514)],
        head_poly=[(116, 20), (604, 20), (604, 448), (490, 464), (360, 448), (230, 464), (116, 448)],
        side_l_poly=[(122, 200), (244, 200), (248, 448), (122, 448)],
        side_r_poly=[(476, 200), (598, 200), (598, 448), (472, 448)],
        crown_mask=cl_flower,
        crown_pivot=(208, 232),
        tail_poly=None,
        tail_pivot=(360, 740),
        face_meta={"eyeL": [0.403, 0.281], "eyeR": [0.597, 0.281], "mouth": [0.500, 0.350], "center": [0.500, 0.281], "eyeRadius": 0.044, "mouthRadius": 0.032, "faceRadius": 0.14},
    )


def _to_pixel_grid(fg_im: Image.Image, gw: int, gh: int, colors: int = 28, outline_rgb=(22, 26, 54), full_flush: bool = True) -> Image.Image:
    arr = np.array(fg_im.convert("RGBA"))
    ys, xs = np.where(arr[..., 3] > 32)
    crop = Image.fromarray(arr[ys.min():ys.max()+1, xs.min():xs.max()+1], "RGBA")
    cw, ch = crop.size
    # Reserve 2px top + 1px bottom outline so bottom 1px outline lands EXACTLY on row gh-1!
    pad_y = 5 if full_flush else 4
    sc = min((gh - pad_y) / max(1, ch), (gw - 4) / max(1, cw))
    nw, nh = max(1, int(round(cw * sc))), max(1, int(round(ch * sc)))
    sm = crop.resize((nw, nh), Image.Resampling.NEAREST)
    sa = np.array(sm)
    vis = sa[..., 3] > 128

    q = Image.fromarray(sa[..., :3], "RGB").quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    qa = np.array(q)
    out_s = np.zeros((nh, nw, 4), dtype=np.uint8)
    out_s[vis, :3] = qa[vis]
    out_s[vis, 3] = 255

    canvas = np.zeros((gh, gw, 4), dtype=np.uint8)
    px = (gw - nw) // 2
    py = max(2, gh - 1 - nh)
    canvas[py:py+nh, px:px+nw] = out_s

    mask = canvas[..., 3] > 128
    dil = ndimage.binary_dilation(mask)
    ring = dil & (~mask)
    canvas[ring, :3] = outline_rgb
    canvas[ring, 3] = 255
    return Image.fromarray(canvas, "RGBA")


def build_all_pixels() -> None:
    # Antigravity pixel full-body (shoes grounded on row gh-1!)
    ag_sd_norm = Image.open(MODELS / "antigravity-sd" / "normal.png").convert("RGBA")
    halo_p = ROOT / "assets" / "meshy_live2d" / "halo.png"
    if halo_p.exists():
        halo_im = Image.open(halo_p).convert("RGBA").resize((240, 62), Image.Resampling.LANCZOS)
        ag_sd_norm.alpha_composite(halo_im, ((720 - 240) // 2, 108))
    px_dir = MODELS / "antigravity-pixel"
    px_dir.mkdir(parents=True, exist_ok=True)
    _to_pixel_grid(ag_sd_norm, 90, 135, colors=30, full_flush=True).save(px_dir / "full_a.png")
    _to_pixel_grid(ag_sd_norm, 60, 90, colors=22, full_flush=True).save(px_dir / "full_b.png")
    print("[OK] Built antigravity-pixel full_a.png (90x135) + full_b.png (60x90) flush on row gh-1")

    # Coherent Fubuki 16-bit pixel sprite from Nano Banana!
    fb_px_src = ART / "fubuki_16bit_pixel_sprite_1798206046197.jpg"
    if fb_px_src.exists():
        fp_dir = MODELS / "fubuki-pixel"
        fp_dir.mkdir(parents=True, exist_ok=True)
        raw_fp = extract_white_bg_clean(fb_px_src, gap_zones=[(0.46, 0.72, 0.54, 0.90)])
        full_90 = _to_pixel_grid(raw_fp, 90, 135, colors=30, full_flush=True)
        full_90.save(fp_dir / "full.png")
        # Bust-up crop (upper 66% -> crisp 90x90 head/ears/sailor chest flush at row 89!)
        bust_crop = full_90.crop((0, 0, 90, 82))
        bust_90 = Image.new("RGBA", (90, 90), (0, 0, 0, 0))
        bust_90.alpha_composite(bust_crop, (0, 8))
        bust_90.save(fp_dir / "normal.png")
        th = Image.new("RGBA", (220, 220), (20, 24, 38, 255))
        th.alpha_composite(bust_90.resize((200, 200), Image.Resampling.NEAREST), (10, 10))
        th.save(fp_dir / "thumb.png")
        print("[OK] Built coherent fubuki-pixel (90x90 bust + 90x135 full + thumb)")


def _to_pure_gekkiga(fg_im: Image.Image, target_w: int, target_h: int, top_pad: int = 26, bot_pad: int = 1, panic: bool = False) -> Image.Image:
    import build_gekkiga_assets as bg

    fitted = fit_720x1080(fg_im, top_pad=top_pad, bot_pad=bot_pad, max_w_frac=0.92) if (target_w, target_h) == (720, 1080) else fg_im.resize((target_w, target_h), Image.Resampling.LANCZOS)
    arr = np.array(fitted)
    alpha_mask = arr[..., 3] > 90
    if panic:
        yy = np.linspace(0, 1, target_h)[:, None]
        gloom = (yy > 0.14) & (yy < 0.30)
        arr[..., :3] = np.where(gloom[..., None], np.clip(arr[..., :3].astype(np.float32) * 0.62, 0, 255), arr[..., :3]).astype(np.uint8)
    inked = bg.to_pure_gekkiga_ink(arr[..., :3], alpha_mask)
    out = Image.fromarray(inked, "RGBA")
    if panic:
        d = ImageDraw.Draw(out, "RGBA")
        for cx, cy, rx, ry in ((int(target_w * 0.32), int(target_h * 0.18), 10, 15), (int(target_w * 0.69), int(target_h * 0.20), 9, 13)):
            pts = [(cx, cy - ry * 1.4), (cx + rx * 0.9, cy), (cx + rx * 0.7, cy + ry * 0.8), (cx, cy + ry), (cx - rx * 0.7, cy + ry * 0.8), (cx - rx * 0.9, cy)]
            d.polygon(pts, fill=(252, 252, 250, 255), outline=(9, 10, 15, 255), width=3)
    return out


def _lower_tpose_arms(fg_im: Image.Image) -> Image.Image:
    arr = np.array(fg_im.convert("RGBA"))
    H, W = arr.shape[:2]
    m_l = np.zeros((H, W), dtype=np.uint8); m_l[248:385, :408] = 255
    m_r = np.zeros((H, W), dtype=np.uint8); m_r[248:385, 616:] = 255
    ml_f = np.array(Image.fromarray(m_l).filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float32) / 255.0
    mr_f = np.array(Image.fromarray(m_r).filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float32) / 255.0
    arm_l_arr = arr.copy(); arm_l_arr[..., 3] = np.clip(arr[..., 3] * ml_f, 0, 255).astype(np.uint8)
    arm_r_arr = arr.copy(); arm_r_arr[..., 3] = np.clip(arr[..., 3] * mr_f, 0, 255).astype(np.uint8)
    body_arr = arr.copy(); body_arr[..., 3] = np.clip(arr[..., 3] * (1.0 - np.clip(ml_f + mr_f, 0, 1)), 0, 255).astype(np.uint8)
    arm_l_rot = Image.fromarray(arm_l_arr, "RGBA").rotate(62, resample=Image.Resampling.BICUBIC, center=(408, 305))
    arm_r_rot = Image.fromarray(arm_r_arr, "RGBA").rotate(-62, resample=Image.Resampling.BICUBIC, center=(616, 305))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.alpha_composite(Image.fromarray(body_arr, "RGBA"))
    out.alpha_composite(arm_l_rot)
    out.alpha_composite(arm_r_rot)
    return out


def build_all_gekkiga(fubuki_gekkiga_src: Path | None = None) -> None:
    ref_path = ART / "antigravity_chan_tpose_ref_1798190805329.jpg"
    ag_ref_raw = extract_white_bg_clean(ref_path, gap_zones=[(0.46, 0.72, 0.54, 0.92)])
    ra = np.array(ag_ref_raw)
    flbl, fnum = ndimage.label(ra[..., 3] > 28)
    if fnum > 1:
        fcnt = np.bincount(flbl.ravel()); fcnt[0] = 0
        main_id = int(fcnt.argmax())
        keep = np.zeros(fnum + 1, dtype=bool); keep[main_id] = True
        for cid in range(1, fnum + 1):
            if cid != main_id and fcnt[cid] >= 180 and np.where(flbl == cid)[0].max() >= int(ra.shape[0] * 0.22):
                keep[cid] = True
        ra[..., 3] = np.where(keep[flbl], ra[..., 3], 0).astype(np.uint8)
    ag_ref_fg = _lower_tpose_arms(Image.fromarray(ra, "RGBA"))
    ag_g_dir = MODELS / "antigravity-gekkiga"
    _to_pure_gekkiga(ag_ref_fg, 720, 1080, top_pad=110, bot_pad=1, panic=False).save(ag_g_dir / "full_normal.png")
    _to_pure_gekkiga(ag_ref_fg, 720, 1080, top_pad=110, bot_pad=1, panic=True).save(ag_g_dir / "full_panic.png")
    meta_p = ag_g_dir / "meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    meta["full"] = {
        "normal": {"faceCenter": [0.50, 0.22], "eyeL": [0.46, 0.22], "eyeR": [0.54, 0.22], "mouth": [0.50, 0.25], "hairL": [0.38, 0.22], "hairR": [0.62, 0.22], "haloOffsetY": -224, "haloWidth": 116, "haloHeight": 32},
        "panic":  {"faceCenter": [0.50, 0.22], "eyeL": [0.46, 0.22], "eyeR": [0.54, 0.22], "mouth": [0.50, 0.25], "hairL": [0.38, 0.22], "hairR": [0.62, 0.22], "haloOffsetY": -224, "haloWidth": 116, "haloHeight": 32},
    }
    meta_p.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("[OK] Built antigravity-gekkiga full_normal.png + full_panic.png (flush y=1078)")

    if fubuki_gekkiga_src and fubuki_gekkiga_src.exists():
        fg_dir = MODELS / "fubuki-gekkiga"
        fg_dir.mkdir(parents=True, exist_ok=True)
        # Keep genuine Nano Banana sumi-ink illustration crisp! Remove halo.png if leftover.
        if (fg_dir / "halo.png").exists():
            (fg_dir / "halo.png").unlink()
        raw_fg = extract_white_bg_clean(fubuki_gekkiga_src, gap_zones=[(0.46, 0.65, 0.54, 0.94)])
        full_fg = fit_720x1080(raw_fg, top_pad=36, bot_pad=1, max_w_frac=0.94)
        # Pure monochrome sumi ink threshold (preserving subtle hatching anti-aliasing!)
        fa = np.array(full_fg)
        lum = (0.299 * fa[..., 0] + 0.587 * fa[..., 1] + 0.114 * fa[..., 2]).astype(np.float32)
        ink_l = np.clip((lum - 30.0) * 1.18, 0, 255).astype(np.uint8)
        fa[..., 0] = ink_l; fa[..., 1] = ink_l; fa[..., 2] = ink_l
        full_norm = Image.fromarray(fa, "RGBA")
        full_norm.save(fg_dir / "full_normal.png")

        # Panic full-body (dramatic shadow band + white sweat drops with bold black ink outline)
        fp_arr = fa.copy()
        yy = np.linspace(0, 1, 1080)[:, None]
        gloom = (yy > 0.14) & (yy < 0.25) & (fp_arr[..., 3] > 90)
        fp_arr[..., :3] = np.where(gloom[..., None], np.clip(fp_arr[..., :3].astype(np.float32) * 0.65, 0, 255), fp_arr[..., :3]).astype(np.uint8)
        full_panic = Image.fromarray(fp_arr, "RGBA")
        d = ImageDraw.Draw(full_panic, "RGBA")
        for cx, cy, rx, ry in ((256, 178, 10, 15), (464, 192, 9, 13)):
            pts = [(cx, cy - ry * 1.4), (cx + rx * 0.9, cy), (cx + rx * 0.7, cy + ry * 0.8), (cx, cy + ry), (cx - rx * 0.7, cy + ry * 0.8), (cx - rx * 0.9, cy)]
            d.polygon(pts, fill=(252, 252, 250, 255), outline=(9, 10, 15, 255), width=3)
        full_panic.save(fg_dir / "full_panic.png")

        # Bust-up crop flush at y=719 (upper torso/head/fox ears!)
        bn = full_norm.crop((90, 24, 630, 564)).resize((720, 720), Image.Resampling.LANCZOS)
        bp = full_panic.crop((90, 24, 630, 564)).resize((720, 720), Image.Resampling.LANCZOS)
        bn.save(fg_dir / "normal.png")
        bp.save(fg_dir / "panic.png")

        fb_meta = {
            "size": 720,
            "normal": {"faceCenter": [0.50, 0.42], "eyeL": [0.43, 0.40], "eyeR": [0.57, 0.40], "mouth": [0.50, 0.50], "hairL": [0.30, 0.42], "hairR": [0.70, 0.42], "haloOffsetY": -132},
            "panic":  {"faceCenter": [0.50, 0.42], "eyeL": [0.43, 0.40], "eyeR": [0.57, 0.40], "mouth": [0.50, 0.50], "hairL": [0.30, 0.42], "hairR": [0.70, 0.42], "haloOffsetY": -132},
            "full": {
                "normal": {"faceCenter": [0.50, 0.22], "eyeL": [0.45, 0.21], "eyeR": [0.55, 0.21], "mouth": [0.50, 0.25], "hairL": [0.32, 0.22], "hairR": [0.68, 0.22], "haloOffsetY": -224},
                "panic":  {"faceCenter": [0.50, 0.22], "eyeL": [0.45, 0.21], "eyeR": [0.55, 0.21], "mouth": [0.50, 0.25], "hairL": [0.32, 0.22], "hairR": [0.68, 0.22], "haloOffsetY": -224},
            },
        }
        (fg_dir / "meta.json").write_text(json.dumps(fb_meta, indent=2), encoding="utf-8")
        th = Image.new("RGBA", (220, 220), (242, 240, 234, 255))
        th.alpha_composite(bn.resize((210, 210), Image.Resampling.LANCZOS), (5, 10))
        th.save(fg_dir / "thumb.png")
        print("[OK] Built coherent fubuki-gekkiga (bust + full + meta + thumb)")


def main() -> None:
    fb_gek = None
    for p in sorted(ART.glob("*fubuki*gekkiga*.jpg")) + sorted(ART.glob("*gekkiga*fubuki*.jpg")):
        fb_gek = p
    if len(sys.argv) > 1 and sys.argv[1].startswith("--fubuki-gekkiga="):
        fb_gek = Path(sys.argv[1].split("=", 1)[1])
    if "--gekkiga-only" in sys.argv:
        build_all_gekkiga(fb_gek)
        return
    build_all_sd()
    build_all_pixels()
    build_all_gekkiga(fb_gek)


if __name__ == "__main__":
    main()
