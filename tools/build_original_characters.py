"""
Build 6 studio-grade articulated FULL-BODY + WALKING + LEDGE-GRIPPING original AI character rigs
from the user-approved Nano Banana 2:3 A-pose illustrations + upgrade `hisui-tenya` with walking legs
and edge-gripping hands (plus shared `grip_hands.png` sprites for Fubuki Live2D models):

  - models/antigravity-a/   (Astral Zero-G Idol — detached prism halo, star pins, blue-violet inner hair)
  - models/antigravity-b/   (Starlight Research Maid — detached prism halo, twin-tails, frilled apron)
  - models/codex-a/         (White Dragon Architect — curved white-emerald horns, dragon tail, blazer)
  - models/codex-b/         (Emerald Cyber Coder — high ponytail, coding gloves, circuit techwear)
  - models/claude-a/        (Terracotta Literary Ojou-sama — 12-ray flower, capelet vest, Mary-Janes)
  - models/claude-b/        (Atelier Artisan Engineer — round gold glasses, braid, waistcoat)
  - models/hisui-tenya/     (UPGRADED: split walking legs behind qipao apron + brown-ruffle grip_hands.png)
  - models/fubuki-live2d/grip_hands.png
  - models/fubuki-kurokami-live2d/grip_hands.png
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
ART = Path(r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e")
SCR = ART / "scratch"
MODELS = ROOT / "models"

CANVAS_W = 720
CANVAS_H = 1080


def _soft_poly(h: int, w: int, pts: list[tuple[float, float]], feather: float = 3.0) -> np.ndarray:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).polygon([(float(x), float(y)) for x, y in pts], fill=255)
    if feather > 0:
        m = m.filter(ImageFilter.GaussianBlur(radius=feather))
    return np.array(m, dtype=np.float32) / 255.0


def _apply_mask(im: Image.Image, mask_f: np.ndarray) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    arr[..., 3] = np.clip(arr[..., 3].astype(np.float32) * mask_f, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _clean_white_matting(src_path: Path, session) -> Image.Image:
    """Combine rembg(isnet-anime) with pure-white hole cleanup & outer white-fringe decontamination."""
    from rembg import remove

    rgb_im = Image.open(src_path).convert("RGB")
    rgb = np.array(rgb_im)
    H, W = rgb.shape[:2]
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)

    # 1. Start from isnet-anime alpha (great at keeping thin white hair, white stockings, white sleeves!)
    rem = np.array(remove(rgb_im, session=session).convert("RGBA"))
    a_rem = rem[..., 3].astype(np.float32)

    # 2. Outer connected pure white background (guarantees crisp edges & clears halo interior hole!)
    is_bg_white = (r >= 246) & (g >= 246) & (b >= 246) & (sat <= 8)
    # Also remove pure white gaps inside armpits, between thighs/ankles, inside halo ring, and inside hair loops
    pure_w = (r >= 250) & (g >= 250) & (b >= 250) & (sat <= 5)
    lbl_w, num_w = ndimage.label(pure_w)
    hole_bg = np.zeros((H, W), dtype=bool)
    if num_w > 0:
        cnt_w = np.bincount(lbl_w.ravel())
        cnt_w[0] = 0
        # Border-connected white is definitely background
        border_ids = (
            set(np.unique(lbl_w[0, :])) | set(np.unique(lbl_w[-1, :]))
            | set(np.unique(lbl_w[:, 0])) | set(np.unique(lbl_w[:, -1]))
        )
        border_ids.discard(0)
        hole_bg |= np.isin(lbl_w, list(border_ids))
        # Large enclosed pure-white gaps where rembg agrees it's background (mean rembg alpha < 140)
        # OR pure-white hollow halo center (y < 0.12*H) / leg gap (y > 0.48*H, x in 0.44..0.56*W)
        for cid in range(1, num_w + 1):
            if cid in border_ids or cnt_w[cid] < 90:
                continue
            m_c = lbl_w == cid
            mean_rem = float(a_rem[m_c].mean())
            ys_c, xs_c = np.where(m_c)
            cy_f, cx_f = float(ys_c.mean()) / H, float(xs_c.mean()) / W
            in_halo = cy_f < 0.115 and 0.35 <= cx_f <= 0.65 and cnt_w[cid] >= 400
            in_leg_gap = cy_f > 0.50 and 0.44 <= cx_f <= 0.56 and cnt_w[cid] >= 120
            if mean_rem < 155.0 or in_halo or in_leg_gap:
                hole_bg |= m_c

    fg = (a_rem >= 32) & (~(is_bg_white & (a_rem < 210))) & (~hole_bg)
    # Remove tiny detached dust (< 120 px)
    flbl, fnum = ndimage.label(fg)
    if fnum > 1:
        fcnt = np.bincount(flbl.ravel())
        fcnt[0] = 0
        keep = fcnt >= 120
        keep[0] = False
        keep[int(fcnt.argmax())] = True
        fg = keep[flbl]

    # Alpha combines rembg softness inside edges with crisp zero on background/holes
    alpha = np.where(fg, np.clip(a_rem / 255.0, 0.0, 1.0), 0.0).astype(np.float32)
    alpha = np.where(fg & (alpha < 0.55) & (r > 235) & (g > 235) & (b > 235) & (sat < 10), 0.0, alpha)

    # 1px white-matte fringe decontamination along dark outlines
    rgb_f = rgb.astype(np.float32)
    eroded = ndimage.binary_erosion(fg, iterations=1)
    if eroded.any():
        _, idxs = ndimage.distance_transform_edt(~eroded, return_indices=True)
        in_rgb = rgb_f[idxs[0], idxs[1]]
        in_lum = 0.299 * in_rgb[..., 0] + 0.587 * in_rgb[..., 1] + 0.114 * in_rgb[..., 2]
        cur_lum = 0.299 * r + 0.587 * g + 0.114 * b
        ring = fg & (~eroded)
        is_skin = ((r - b) > 12.0) & ((r - g) >= 4.0)
        halo_px = ring & (~is_skin) & (cur_lum > 218.0) & (cur_lum > in_lum + 42.0) & (sat < 14.0)
        rgb_f[halo_px] = in_rgb[halo_px]
        alpha[halo_px] = np.clip((255.0 - cur_lum[halo_px]) / 75.0, 0.25, 0.88)

    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(rgb_f, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def _fit_canvas(im: Image.Image, top_pad: int = 28, bot_pad: int = 1, max_w_frac: float = 0.92) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    ys, xs = np.where(arr[..., 3] > 32)
    crop = Image.fromarray(arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1], "RGBA")
    cw, ch = crop.size
    sc = min((CANVAS_H - top_pad - bot_pad) / ch, (CANVAS_W * max_w_frac) / cw)
    nw, nh = int(round(cw * sc)), int(round(ch * sc))
    res = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    out.alpha_composite(res, ((CANVAS_W - nw) // 2, CANVAS_H - bot_pad - nh))
    return out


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
    for cx, cy, rx, ry in ((290, int(eye_y - 36), 8, 12), (434, int(eye_y - 26), 7, 10)):
        pts = [(cx, cy - ry * 1.4), (cx + rx * 0.9, cy), (cx + rx * 0.7, cy + ry * 0.8), (cx, cy + ry), (cx - rx * 0.7, cy + ry * 0.8), (cx - rx * 0.9, cy)]
        d.polygon(pts, fill=(180, 248, 255, 245), outline=(26, 44, 62, 255), width=2)
    return out


def _draw_eye_arcs(size_wh: tuple[int, int], eyes: list[tuple[float, float]], mode: str, mid_x: float, lash_rgb=(42, 38, 56)) -> Image.Image:
    W, H = size_wh
    S = 2
    layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    lc = (*lash_rgb, 255)
    crease_col = (224, 190, 186, 195)
    for cx, cy in eyes:
        scx, scy = cx * S, cy * S
        if mode == "blink":
            pts = [
                (scx - 14.5 * S, scy - 0.8 * S),
                (scx - 8.5 * S, scy + 2.8 * S),
                (scx, scy + 3.8 * S),
                (scx + 8.5 * S, scy + 2.8 * S),
                (scx + 14.5 * S, scy - 0.8 * S),
            ]
            d.line(pts, fill=lc, width=int(3.6 * S), joint="curve")
            sgn = -1 if cx < mid_x else 1
            d.line([(scx + sgn * 14.5 * S, scy - 0.8 * S), (scx + sgn * 17.5 * S, scy - 2.6 * S)], fill=lc, width=int(2.2 * S))
            d.line([(scx - 8 * S, scy - 2.8 * S), (scx, scy - 1.4 * S), (scx + 8 * S, scy - 2.8 * S)], fill=crease_col, width=int(1.4 * S))
        else:
            pts = [
                (scx - 14 * S, scy + 2.6 * S),
                (scx - 8 * S, scy - 2.8 * S),
                (scx, scy - 4.4 * S),
                (scx + 8 * S, scy - 2.8 * S),
                (scx + 14 * S, scy + 2.6 * S),
            ]
            d.line(pts, fill=lc, width=int(3.6 * S), joint="curve")
            d.line([(scx - 6.5 * S, scy + 4.8 * S), (scx + 6.5 * S, scy + 4.8 * S)], fill=crease_col, width=int(1.3 * S))
    return layer.resize((W, H), Image.Resampling.LANCZOS)


def _draw_glasses_overlay(size_wh: tuple[int, int], eye_l: tuple[float, float], eye_r: tuple[float, float]) -> Image.Image:
    """Thin chic round gold-rim glasses overlay matching Claude Concept B."""
    W, H = size_wh
    S = 2
    layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    gold_main = (196, 152, 82, 255)
    gold_hi = (232, 198, 126, 255)
    rx, ry = 18.0 * S, 16.5 * S
    for cx, cy in (eye_l, eye_r):
        scx, scy = cx * S, cy * S
        d.ellipse([scx - rx, scy - ry, scx + rx, scy + ry], outline=gold_main, width=int(2.4 * S))
        d.arc([scx - rx + 2 * S, scy - ry + 2 * S, scx + rx - 2 * S, scy + ry - 2 * S], 210, 320, fill=gold_hi, width=int(1.3 * S))
    # Delicate bridge & outer temples
    mx = 0.5 * (eye_l[0] + eye_r[0]) * S
    my = 0.5 * (eye_l[1] + eye_r[1]) * S
    d.arc([mx - 12 * S, my - 6 * S, mx + 12 * S, my + 8 * S], 200, 340, fill=gold_main, width=int(2.2 * S))
    d.line([(eye_l[0] * S - rx, eye_l[1] * S - 2 * S), (eye_l[0] * S - rx - 8 * S, eye_l[1] * S - 4 * S)], fill=gold_main, width=int(2.0 * S))
    d.line([(eye_r[0] * S + rx, eye_r[1] * S - 2 * S), (eye_r[0] * S + rx + 8 * S, eye_r[1] * S - 4 * S)], fill=gold_main, width=int(2.0 * S))
    return layer.resize((W, H), Image.Resampling.LANCZOS)


def _draw_mouth_open(size_wh: tuple[int, int], mx: float, my: float, skin_rgb: tuple[float, float, float]) -> Image.Image:
    """Cute 4x-supersampled anime open speaking mouth overlaid strictly during lip-sync."""
    W, H = size_wh
    S = 3
    # Soft skin patch erasing closed smile curve underneath
    patch_a = Image.new("L", (W, H), 0)
    ImageDraw.Draw(patch_a).ellipse([mx - 12, my - 7, mx + 12, my + 8], fill=255)
    patch_a = patch_a.filter(ImageFilter.GaussianBlur(radius=1.4))
    p_arr = np.zeros((H, W, 4), dtype=np.uint8)
    p_arr[..., 0] = int(skin_rgb[0])
    p_arr[..., 1] = int(skin_rgb[1])
    p_arr[..., 2] = int(skin_rgb[2])
    p_arr[..., 3] = np.array(patch_a)
    base = Image.fromarray(p_arr, "RGBA")

    ml = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(ml, "RGBA")
    smx, smy = mx * S, my * S
    # Rounded smiling 'D' mouth cavity
    box = [smx - 7.8 * S, smy - 3.6 * S, smx + 7.8 * S, smy + 7.4 * S]
    d.chord(box, start=0, end=180, fill=(146, 62, 74, 255), outline=(102, 42, 52, 255), width=int(1.6 * S))
    d.ellipse([smx - 5.2 * S, smy + 2.4 * S, smx + 5.2 * S, smy + 7.2 * S], fill=(238, 134, 146, 255))
    d.chord([smx - 6.6 * S, smy - 3.0 * S, smx + 6.6 * S, smy + 0.6 * S], start=0, end=180, fill=(255, 252, 252, 255))
    # Clean crisp upper lip curve
    d.line([(smx - 8.2 * S, smy - 1.2 * S), (smx, smy + 0.2 * S), (smx + 8.2 * S, smy - 1.2 * S)], fill=(116, 56, 62, 255), width=int(1.7 * S), joint="curve")
    base.alpha_composite(ml.resize((W, H), Image.Resampling.LANCZOS))
    return base


def build_grip_hands(
    out_path: Path,
    skin_rgb: tuple[int, int, int] = (252, 232, 224),
    cuff_style: str = "tech_navy",
    eye_only_crop: bool = False,
) -> None:
    """
    4x-supersampled symmetrical anime ledge-gripping hands + wrist cuffs (`360x110`).
    The ledge line sits at `y = 68` inside `360x110`:
      - y = 30..68: wrist cuff / sleeve edge resting above the taskbar/window edge
      - y = 68..88: 4 rounded curled anime fingers per hand draping OVER the edge + contact shadow!
    """
    W, H = 360, 110
    S = 3
    im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")

    sr, sg, sb = skin_rgb
    skin_fill = (sr, sg, sb, 255)
    skin_shade = (max(0, sr - 22), max(0, sg - 32), max(0, sb - 30), 255)
    nail_col = (255, 248, 246, 220)
    line_col = (68, 46, 54, 255)

    # Cuff palettes matching each character's exact outfit!
    palettes = {
        "tech_navy":    {"base": (244, 247, 254), "band": (34, 42, 74),  "trim": (66, 214, 255), "ruffle": False, "glove": False},
        "maid_frill":   {"base": (248, 248, 255), "band": (44, 48, 86),  "trim": (164, 186, 255), "ruffle": True,  "glove": False},
        "dragon_white": {"base": (246, 249, 252), "band": (42, 46, 56),  "trim": (16, 163, 127), "ruffle": False, "glove": False},
        "cyber_glove":  {"base": (36, 42, 48),    "band": (22, 26, 32),  "trim": (16, 198, 146), "ruffle": False, "glove": True},
        "knit_cream":   {"base": (244, 232, 210), "band": (106, 72, 54), "trim": (217, 119, 87), "ruffle": False, "glove": False},
        "shirt_white":  {"base": (250, 248, 246), "band": (122, 108, 96),"trim": (217, 119, 87), "ruffle": False, "glove": False},
        "hisui_ruffle": {"base": (244, 248, 248), "band": (88, 66, 56),  "trim": (56, 212, 206), "ruffle": True,  "glove": False},
        "fubuki_white": {"base": (248, 250, 252), "band": (36, 42, 58),  "trim": (56, 189, 248), "ruffle": False, "glove": False},
        "kuro_black":   {"base": (32, 32, 42),    "band": (18, 18, 26),  "trim": (214, 44, 68),  "ruffle": False, "glove": False},
    }
    pal = palettes.get(cuff_style, palettes["tech_navy"])
    ledge_y = 68 * S

    for side_sgn, cx_base in ((-1, 114), (1, 246)):
        cx = cx_base * S

        # Subtle soft drop-shadow UNDER fingers over the taskbar/window edge
        sh_ly = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh_ly, "RGBA")
        sd.ellipse([cx - 26 * S, ledge_y + 1 * S, cx + 26 * S, ledge_y + 21 * S], fill=(12, 16, 28, 115))
        sh_ly = sh_ly.filter(ImageFilter.GaussianBlur(radius=3.5 * S))
        im.alpha_composite(sh_ly)

        # Wrist cuff sleeve resting cleanly just ABOVE ledge line (y=36..68)
        if pal["ruffle"]:
            for rx_off in (-20, -10, 0, 10, 20):
                d.ellipse([(cx + rx_off * S) - 9 * S, 48 * S, (cx + rx_off * S) + 9 * S, 64 * S], fill=(*pal["base"], 255), outline=line_col, width=int(1.8 * S))
        d.polygon(
            [(cx - 25 * S, 36 * S), (cx + 25 * S, 36 * S), (cx + 22 * S, 59 * S), (cx - 22 * S, 59 * S)],
            fill=(*pal["base"], 255), outline=line_col, width=int(2.0 * S),
        )
        d.polygon(
            [(cx - 23 * S, 46 * S), (cx + 23 * S, 46 * S), (cx + 22 * S, 56 * S), (cx - 22 * S, 56 * S)],
            fill=(*pal["band"], 255), outline=line_col, width=int(1.5 * S),
        )
        d.line([(cx - 21 * S, 51 * S), (cx + 21 * S, 51 * S)], fill=(*pal["trim"], 255), width=int(3.0 * S))

        # Palm heel / back of hand pressing ledge edge (black fingerless glove for Codex B!)
        palm_col = (*pal["base"], 255) if pal["glove"] else skin_fill
        d.rounded_rectangle([cx - 21 * S, 54 * S, cx + 21 * S, 74 * S], radius=9 * S, fill=palm_col, outline=line_col, width=int(2.0 * S))
        if pal["glove"]:
            d.line([(cx - 12 * S, 62 * S), (cx + 12 * S, 62 * S)], fill=(*pal["trim"], 255), width=int(2.2 * S))

        # 4 sculpted rounded anime fingers hanging cleanly OVER ledge (y = 62..84, NO sharp claws!)
        finger_specs = [
            (-16.0, 16.5),  # outer pinky/index
            (-5.4,  20.0),  # ring/middle
            (5.4,   20.0),  # middle/ring
            (16.0,  17.0),  # inner index/pinky
        ]
        for fx_off, f_len in finger_specs:
            fx = cx + fx_off * S
            fy0 = 61 * S
            fy1 = (61 + f_len) * S
            fw = 5.4 * S
            # Rounded soft anime fingertip capsule
            d.rounded_rectangle([fx - fw, fy0, fx + fw, fy1], radius=fw * 0.96, fill=skin_fill)
            # Soft upper knuckle shade near ledge crest
            d.ellipse([fx - fw * 0.72, fy0 + 3 * S, fx + fw * 0.72, fy0 + 9 * S], fill=skin_shade)
            # Subtle warm blush & tiny nail sheen near rounded fingertip
            d.ellipse([fx - fw * 0.45, fy1 - 7.5 * S, fx + fw * 0.45, fy1 - 2.0 * S], fill=nail_col)
            # Clean crisp rounded G-pen contour (top tucked under palm heel)
            d.rounded_rectangle([fx - fw, fy0 - 1 * S, fx + fw, fy1], radius=fw * 0.96, outline=line_col, width=int(1.85 * S))
            # Softly blend top edge into palm heel so fingers look joined to hand!
            d.rectangle([fx - fw + 1.5 * S, fy0 - 2 * S, fx + fw - 1.5 * S, fy0 + 3.5 * S], fill=skin_fill)

        # Tiny outer knuckle curve line on thumb edge
        tx = cx - side_sgn * 20.5 * S
        d.arc([tx - 5 * S, 61 * S, tx + 5 * S, 76 * S], 90 if side_sgn > 0 else 270, 270 if side_sgn > 0 else 90, fill=line_col, width=int(1.7 * S))

    out = im.resize((W, H), Image.Resampling.LANCZOS)
    if eye_only_crop:
        # Leave clean fingers + subtle wrist band
        arr = np.array(out)
        arr[:44, :, 3] = 0
        out = Image.fromarray(arr, "RGBA")
    out.save(out_path)


def _measure_eye_pair(arr: np.ndarray, e_mode: str, y_lo: int, y_hi: int) -> tuple[tuple[float, float], tuple[float, float]]:
    r, g, b, a = arr[..., 0].astype(np.float32), arr[..., 1].astype(np.float32), arr[..., 2].astype(np.float32), arr[..., 3]
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    H, W = a.shape
    yy, xx = np.mgrid[0:H, 0:W]
    band = (a > 180) & (yy >= y_lo) & (yy <= y_hi)
    if e_mode == "blue":
        mask = band & ((b - r) > 28) & (b > 95)
    elif e_mode == "green":
        mask = band & ((g - r) > 22) & (g > 95)
    else:
        mask = band & ((r - b) > 36) & (sat > 42) & (g < 210) & (r > 105)
    lm = mask & (xx >= 305) & (xx <= 348)
    rm = mask & (xx >= 372) & (xx <= 415)
    el = (float(xx[lm].mean()), float(yy[lm].mean())) if lm.any() else (328.0, 0.5 * (y_lo + y_hi))
    er = (float(xx[rm].mean()), float(yy[rm].mean())) if rm.any() else (392.0, 0.5 * (y_lo + y_hi))
    return el, er


def _make_leg_cap(im: Image.Image, hip_xy: tuple[int, int], color_sample_box: tuple[int, int, int, int], side_sgn: int) -> Image.Image:
    """Paint a smooth rounded upper-thigh continuation cap above the leg cut so walking ±15° NEVER reveals a gap!"""
    arr = np.array(im.convert("RGBA"))
    x0, y0, x1, y1 = color_sample_box
    patch = arr[y0:y1, x0:x1]
    vis = patch[..., 3] > 180
    if vis.any():
        col = tuple(int(v) for v in np.median(patch[vis, :3], axis=0))
    else:
        col = (248, 228, 222)
    cap = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    hx, hy = hip_xy
    ImageDraw.Draw(cap, "RGBA").ellipse([hx - 34, hy - 34, hx + 34, hy + 48], fill=(*col, 255))
    cap.alpha_composite(im)
    return cap


def _build_one_original(cfg: dict, session) -> None:
    cid = cfg["id"]
    out_dir = MODELS / cid
    parts_dir = out_dir / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    H, W = CANVAS_H, CANVAS_W

    raw = _clean_white_matting(ART / cfg["src"], session)
    # Extract detached prism halo component BEFORE fitting so we can place halo_own.png independently!
    raw_arr = np.array(raw)
    halo_raw = np.zeros_like(raw_arr)
    if cfg.get("has_own_halo"):
        lbl, num = ndimage.label(raw_arr[..., 3] > 28)
        if num > 1:
            cnt = np.bincount(lbl.ravel())
            cnt[0] = 0
            main_id = int(cnt.argmax())
            for k in range(1, num + 1):
                if k == main_id or cnt[k] < 120:
                    continue
                ys_k, _ = np.where(lbl == k)
                if ys_k.max() < int(raw_arr.shape[0] * 0.14):
                    halo_raw[lbl == k] = raw_arr[lbl == k]
                    raw_arr[lbl == k, 3] = 0
    # Compute consistent crop bbox INCLUDING halo top so proportions & centering match the full artwork!
    full_alpha = np.maximum(raw_arr[..., 3], halo_raw[..., 3])
    ys_f, xs_f = np.where(full_alpha > 32)
    x0, x1 = int(xs_f.min()), int(xs_f.max())
    y0, y1 = int(ys_f.min()), int(ys_f.max())
    cw, ch = x1 - x0 + 1, y1 - y0 + 1
    top_pad, bot_pad = 28, 1
    sc = min((H - top_pad - bot_pad) / ch, (W * 0.92) / cw)
    nw, nh = int(round(cw * sc)), int(round(ch * sc))
    px = (W - nw) // 2
    py = H - bot_pad - nh

    body_crop = Image.fromarray(raw_arr[y0:y1 + 1, x0:x1 + 1], "RGBA").resize((nw, nh), Image.Resampling.LANCZOS)
    base_im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    base_im.alpha_composite(body_crop, (px, py))

    halo_im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if cfg.get("has_own_halo") and halo_raw[..., 3].any():
        h_crop = Image.fromarray(halo_raw[y0:y1 + 1, x0:x1 + 1], "RGBA").resize((nw, nh), Image.Resampling.LANCZOS)
        halo_im.alpha_composite(h_crop, (px, py))
        halo_im.save(parts_dir / "halo_own.png")

    # Full preview normal.png (body + halo)
    norm_full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    norm_full.alpha_composite(base_im)
    if cfg.get("has_own_halo"):
        norm_full.alpha_composite(halo_im)
    norm_full.save(out_dir / "normal.png")

    arr = np.array(base_im)
    r, g, b, a = arr[..., 0].astype(np.float32), arr[..., 1].astype(np.float32), arr[..., 2].astype(np.float32), arr[..., 3]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    yy, xx = np.mgrid[0:H, 0:W]

    # Measure or apply exact verified face landmarks
    if "eye_l" in cfg and "eye_r" in cfg:
        eye_l_c = tuple(float(v) for v in cfg["eye_l"])
        eye_r_c = tuple(float(v) for v in cfg["eye_r"])
    else:
        eye_l_c, eye_r_c = _measure_eye_pair(arr, cfg["eye_color"], cfg["eye_y_band"][0], cfg["eye_y_band"][1])
    mid_x = 0.5 * (eye_l_c[0] + eye_r_c[0])
    eye_y = 0.5 * (eye_l_c[1] + eye_r_c[1])
    if "skin_rgb" in cfg:
        skin_rgb = tuple(int(v) for v in cfg["skin_rgb"])
    else:
        sm_mask = (xx >= int(mid_x - 14)) & (xx <= int(mid_x + 14)) & (yy >= int(eye_y + 12)) & (yy <= int(eye_y + 26)) & (a > 200) & (lum > 215)
        if sm_mask.any():
            skin_rgb_f = np.median(arr[sm_mask, :3], axis=0)
        else:
            skin_rgb_f = np.array([252.0, 232.0, 224.0])
        skin_rgb = (int(skin_rgb_f[0]), int(skin_rgb_f[1]), int(skin_rgb_f[2]))
    if "mouth_xy" in cfg:
        mouth_x, mouth_y = float(cfg["mouth_xy"][0]), float(cfg["mouth_xy"][1])
    else:
        mouth_x = mid_x
        mouth_y = eye_y + cfg.get("mouth_dy", 33.0)
    nx, ny = int(round(mid_x)), int(round(cfg["neck_y"]))
    print(f"[INFO] {cid:14s} eyes=({eye_l_c[0]:.1f},{eye_l_c[1]:.1f})/({eye_r_c[0]:.1f},{eye_r_c[1]:.1f}) mouth=({mouth_x:.1f},{mouth_y:.1f}) skin={skin_rgb}")

    panic_im = _synthesize_panic(base_im, eye_y)
    panic_im.save(out_dir / "panic.png")

    # 1. Optional Dragon Tail (codex-a) strictly behind right leg
    has_tail = bool(cfg.get("tail_poly"))
    ta_sub = np.zeros((H, W), dtype=np.float32)
    if has_tail:
        m_tail = _soft_poly(H, W, cfg["tail_poly"], feather=3.5)
        m_leg_blk = _soft_poly(H, W, [(260, 560), (434, 560), (434, 1080), (260, 1080)], feather=2.0)
        m_sk_blk = _soft_poly(H, W, [(210, 500), (462, 500), (462, 622), (210, 622)], feather=2.0)
        m_tail = np.clip(m_tail - m_leg_blk * 0.96 - m_sk_blk * 0.96, 0, 1)
        tl = _apply_mask(base_im, m_tail)
        # Small white root extension behind right thigh so wagging never shows a gap
        stem = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(stem, "RGBA").ellipse([392, 608, 466, 704], fill=(228, 236, 240, 255))
        stem.alpha_composite(tl)
        stem = _apply_mask(stem, _soft_poly(H, W, [(390, 598), (640, 598), (640, 960), (390, 960)], feather=3.0))
        ta = np.array(stem)
        tlbl, tnum = ndimage.label(ta[..., 3] > 28)
        if tnum > 1:
            tcnt = np.bincount(tlbl.ravel()); tcnt[0] = 0
            ta[..., 3] = np.where(tlbl == int(tcnt.argmax()), ta[..., 3], 0).astype(np.uint8)
        Image.fromarray(ta, "RGBA").save(parts_dir / "tail.png")
        ta_sub = ta[..., 3].astype(np.float32) / 255.0

    # 2. Ghost-free 2-joint ARMS (upper arm + elbow forearm/hand, clean A-pose gap!)
    sh_l, el_l = cfg["sh_l"], cfg["el_l"]
    sh_r, el_r = cfg["sh_r"], cfg["el_r"]
    m_ul = _soft_poly(H, W, cfg["upper_l_poly"], feather=2.4)
    m_fl = _soft_poly(H, W, cfg["fore_l_poly"], feather=2.2)
    m_ur = _soft_poly(H, W, cfg["upper_r_poly"], feather=2.4)
    m_fr = _soft_poly(H, W, cfg["fore_r_poly"], feather=2.2)
    # Subtract inner torso/skirt panels so waist stays completely intact when arms swing!
    t_prot_l = _soft_poly(H, W, cfg["torso_keep_l"], feather=2.0)
    t_prot_r = _soft_poly(H, W, cfg["torso_keep_r"], feather=2.0)
    m_ul = np.clip(m_ul - t_prot_l * 0.96, 0, 1)
    m_fl = np.clip(m_fl - t_prot_l * 0.98, 0, 1)
    m_ur = np.clip(m_ur - t_prot_r * 0.96, 0, 1)
    m_fr = np.clip(m_fr - t_prot_r * 0.98, 0, 1)
    # Exclude tail from right forearm (codex-a)
    if has_tail:
        m_fr = np.clip(m_fr - ta_sub * 0.92, 0, 1)

    _apply_mask(base_im, m_ul).save(parts_dir / "arm_l.png")
    _apply_mask(base_im, m_fl).save(parts_dir / "forearm_l.png")
    _apply_mask(base_im, m_ur).save(parts_dir / "arm_r.png")
    _apply_mask(base_im, m_fr).save(parts_dir / "forearm_r.png")

    # 3. Walking LEGS (`leg_l.png`, `leg_r.png`) strictly behind opaque skirt hem!
    hip_y = cfg["hip_y"]
    hip_l = (int(round(mid_x - 38)), hip_y - 24)
    hip_r = (int(round(mid_x + 38)), hip_y - 24)
    m_leg_l = _soft_poly(H, W, [(170, hip_y - 8), (int(mid_x), hip_y - 8), (int(mid_x), 1080), (170, 1080)], feather=2.0)
    m_leg_r = _soft_poly(H, W, [(int(mid_x), hip_y - 8), (550, hip_y - 8), (550, 1080), (int(mid_x), 1080)], feather=2.0)
    if has_tail:
        m_leg_r = np.clip(m_leg_r * (1.0 - np.clip(ta_sub * (xx > 426), 0, 1)), 0, 1)
    # Subtract stray hanging hands below hip_y
    arm_low_sub = np.clip(ndimage.binary_dilation((m_fl + m_fr) > 0.25, iterations=1).astype(np.float32), 0, 1)
    m_leg_l = np.clip(m_leg_l * (1.0 - arm_low_sub), 0, 1)
    m_leg_r = np.clip(m_leg_r * (1.0 - arm_low_sub), 0, 1)

    leg_l_im = _make_leg_cap(_apply_mask(base_im, m_leg_l), hip_l, (int(mid_x - 62), hip_y + 18, int(mid_x - 16), hip_y + 44), -1)
    leg_r_im = _make_leg_cap(_apply_mask(base_im, m_leg_r), hip_r, (int(mid_x + 16), hip_y + 18, int(mid_x + 62), hip_y + 44), +1)
    leg_l_im.save(parts_dir / "leg_l.png")
    leg_r_im.save(parts_dir / "leg_r.png")

    # 4. TORSO (upper body + waist + FULL opaque skirt hem above hip_y; legs below skirt subtracted cleanly!)
    m_arms_all = ndimage.gaussian_filter(
        np.clip(ndimage.binary_dilation((m_ul + m_fl + m_ur + m_fr) > 0.25, iterations=1).astype(np.float32), 0, 1),
        sigma=0.7,
    )
    skirt_bot = cfg["skirt_bot"]
    m_torso = _soft_poly(
        H, W,
        [(160, ny - 14), (560, ny - 14), (560, skirt_bot), (160, skirt_bot)],
        feather=2.0,
    )
    # Keep inner chest/skirt fully solid
    m_torso = np.clip(m_torso * (1.0 - m_arms_all * 0.94), 0, 1)
    m_torso = np.maximum(m_torso, np.minimum(t_prot_l + t_prot_r, 1.0) * (yy <= skirt_bot) * (a > 24))
    if has_tail:
        m_torso = np.clip(m_torso * (1.0 - np.clip(ta_sub * (xx > 426), 0, 1)), 0, 1)
    torso_base = _apply_mask(base_im, m_torso)
    cap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(cap, "RGBA").rounded_rectangle([nx - 24, ny - 18, nx + 24, ny + 26], radius=14, fill=(*skin_rgb, 255))
    cap.alpha_composite(torso_base)
    cap.save(parts_dir / "torso.png")

    # 5. Crown accessories (dragon horns on codex-a, starburst flower on claude-a/b)
    has_crown = bool(cfg.get("crown_poly"))
    if has_crown:
        m_crown = _soft_poly(H, W, cfg["crown_poly"], feather=2.5)
        _apply_mask(base_im, m_crown).save(parts_dir / "crown_acc.png")
    else:
        m_crown = np.zeros((H, W), dtype=np.float32)
        Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(parts_dir / "crown_acc.png")

    # 6. Side hair locks (twin-tails / ponytail / wavy locks) & Back hair
    m_side_l = _soft_poly(H, W, cfg["side_l_poly"], feather=4.5)
    m_side_r = _soft_poly(H, W, cfg["side_r_poly"], feather=4.5)
    _apply_mask(base_im, np.clip(m_side_l - m_arms_all * 0.8, 0, 1)).save(parts_dir / "side_hair_l.png")
    _apply_mask(base_im, np.clip(m_side_r - m_arms_all * 0.8, 0, 1)).save(parts_dir / "side_hair_r.png")

    m_back = _soft_poly(H, W, [(170, 96), (550, 96), (550, ny + 96), (170, ny + 96)], feather=7.0)
    m_back = np.clip(m_back * (1.0 - m_arms_all * 0.85), 0, 1)
    bh_arr = np.array(_apply_mask(base_im, m_back))
    bv = bh_arr[..., 3] > 12
    for ch in range(3):
        bh_arr[..., ch] = np.where(bv, np.clip(bh_arr[..., ch].astype(np.float32) * 0.82 + 28, 0, 255), bh_arr[..., ch]).astype(np.uint8)
    Image.fromarray(bh_arr, "RGBA").save(parts_dir / "back_hair.png")

    # 7. TRUE LAYERED EYES & LIP-SYNC (eye_whites, iris_l/r, head_face cutout, head_blink, head_smile, mouth_open)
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

    for fn, (cx_e, cy_e) in (("iris_l.png", eye_l_c), ("iris_r.png", eye_r_c)):
        iris_arr = np.zeros((H, W, 4), dtype=np.uint8)
        dist = np.sqrt(((xx - cx_e) / 9.8) ** 2 + ((yy - (cy_e + 0.3)) / 9.6) ** 2)
        imask = np.clip((1.06 - dist) / 0.14, 0.0, 1.0)
        is_lash_or_w = ((yy < cy_e - 3.5) & (lum < 110)) | ((r > 228) & (g > 228) & (b > 228))
        # Subtle rim tint matched to eye color
        rim_cols = {"blue": (46, 56, 132), "green": (22, 92, 78), "amber": (136, 78, 36)}[cfg["eye_color"]]
        for ch, rim_v in enumerate(rim_cols):
            iris_arr[..., ch] = np.clip(np.where(is_lash_or_w, float(rim_v), arr[..., ch].astype(np.float32)), 0, 255).astype(np.uint8)
        hl = ((xx - (cx_e - 3.0)) / 2.2) ** 2 + ((yy - (cy_e - 2.9)) / 2.0) ** 2 <= 1.0
        iris_arr[hl, :3] = [255, 255, 255]
        pup = ((xx - cx_e) / 2.7) ** 2 + ((yy - (cy_e + 0.5)) / 3.0) ** 2 <= 1.0
        for ch in range(3):
            iris_arr[pup, ch] = np.clip(iris_arr[pup, ch] * 0.52, 0, 255).astype(np.uint8)
        iris_arr[..., 3] = np.clip(imask * 255, 0, 255).astype(np.uint8)
        Image.fromarray(iris_arr, "RGBA").save(parts_dir / fn)

    m_head = _soft_poly(H, W, cfg["head_poly"], feather=4.0)
    m_head_clean = np.clip(m_head - m_crown * 0.85, 0, 1)
    head_cut = m_head_clean.copy()
    has_gold_glasses = bool(cfg.get("has_gold_glasses"))
    for cx_e, cy_e in (eye_l_c, eye_r_c):
        el_dist = ((xx - cx_e) / 14.5) ** 2 + ((yy - (cy_e + 0.4)) / 8.8) ** 2
        inside_eye = el_dist <= 1.0
        is_lash = lum < 105.0
        is_bang = (yy < cy_e - 3.0) & (lum > 180.0) & ((r - b) < 20.0)
        is_gold_rim = has_gold_glasses & ((r - b) > 30.0) & (lum < 210.0) & (el_dist > 0.72)
        keep_front = is_lash | is_bang | is_gold_rim
        cut_a = np.where(inside_eye & (~keep_front), 0.0, 1.0).astype(np.float32)
        cut_soft = ndimage.gaussian_filter(cut_a, sigma=0.5)
        head_cut = np.where(inside_eye, head_cut * np.minimum(cut_a, cut_soft), head_cut)

    _apply_mask(base_im, head_cut).save(parts_dir / "head_face.png")
    _apply_mask(panic_im, m_head_clean).save(parts_dir / "head_panic.png")

    glasses_ov = _draw_glasses_overlay((W, H), eye_l_c, eye_r_c) if has_gold_glasses else None
    sr, sg, sb = skin_rgb
    for mode, fname in (("blink", "head_blink.png"), ("smile", "head_smile.png")):
        alpha_map = np.zeros((H, W), dtype=np.float32)
        for cx_e, cy_e in (eye_l_c, eye_r_c):
            d_el = ((xx - cx_e) / 19.5) ** 2 + ((yy - (cy_e - 1.0)) / 13.8) ** 2
            pm = np.clip((1.06 - d_el) / 0.22, 0.0, 1.0)
            # Preserve light silver/white bangs on silver-haired girls, bright terracotta bangs on Claude (never dark brown eyelashes!)
            if cfg["eye_color"] == "amber":
                is_bang = (yy < cy_e - 6.0) & ((r - g) > 22.0) & ((r - b) > 42.0) & (lum > 118.0) & (r > 165.0)
            else:
                is_bang = (yy < cy_e - 6.0) & (lum > 188.0) & ((r - b) < 16.0) & (b > 175.0)
            is_bang = ndimage.gaussian_filter(is_bang.astype(np.float32), sigma=0.45)
            alpha_map = np.maximum(alpha_map, pm * (1.0 - np.clip(is_bang * 1.1, 0.0, 1.0)))
        lid_grad = np.clip((eye_y - 2.0 - yy.astype(np.float32)) / 11.0, 0.0, 1.0)
        patch = np.zeros((H, W, 4), dtype=np.uint8)
        patch[..., 0] = np.clip(sr - lid_grad * 4.0, 0, 255).astype(np.uint8)
        patch[..., 1] = np.clip(sg - lid_grad * 7.0, 0, 255).astype(np.uint8)
        patch[..., 2] = np.clip(sb - lid_grad * 8.0, 0, 255).astype(np.uint8)
        patch[..., 3] = np.clip(alpha_map * 255.0, 0, 255).astype(np.uint8)
        out_im = Image.fromarray(patch, "RGBA")
        out_im.alpha_composite(_draw_eye_arcs((W, H), [eye_l_c, eye_r_c], mode, mid_x))
        if mode == "smile":
            bl_a = Image.new("L", (W, H), 0)
            bd = ImageDraw.Draw(bl_a)
            bd.ellipse([eye_l_c[0] - 20, eye_l_c[1] + 12, eye_l_c[0] + 4, eye_l_c[1] + 24], fill=135)
            bd.ellipse([eye_r_c[0] - 4, eye_r_c[1] + 12, eye_r_c[0] + 20, eye_r_c[1] + 24], fill=135)
            bl_a = bl_a.filter(ImageFilter.GaussianBlur(radius=3.5))
            ba = np.zeros((H, W, 4), dtype=np.uint8)
            ba[..., 0] = 255; ba[..., 1] = 126; ba[..., 2] = 148; ba[..., 3] = np.array(bl_a)
            bl_im = Image.fromarray(ba, "RGBA")
            bl_im.alpha_composite(out_im)
            out_im = bl_im
        if glasses_ov is not None:
            out_im.alpha_composite(glasses_ov)
        out_im.save(parts_dir / fname)

    _draw_mouth_open((W, H), mouth_x, mouth_y, skin_rgb).save(parts_dir / "mouth_open.png")

    # 8. Ledge-gripping anime hands sprite (`grip_hands.png` 360x110)
    build_grip_hands(parts_dir / "grip_hands.png", skin_rgb=skin_rgb, cuff_style=cfg["cuff_style"])

    # 9. Crisp 220x220 Control Panel thumbnail
    th = Image.new("RGBA", (220, 220), (16, 22, 36, 255))
    hc = norm_full.crop((170, 20, 550, 400)).resize((208, 208), Image.Resampling.LANCZOS)
    th.alpha_composite(hc, (6, 6))
    th.save(out_dir / "thumb.png")

    # 10. rig.json with full pivots (incl. hipL/hipR for walking, hasMouthOpen, hasGripHands, hasOwnHalo!)
    rig = {
        "width": W,
        "height": H,
        "fullBody": True,
        "bustZoom": 1.68,
        "bustFocusY": 0.42,
        "hasTail": has_tail,
        "hasHagoromo": False,
        "hasCrownAcc": has_crown,
        "hasLayeredEyes": True,
        "hasMouthOpen": True,
        "hasForearms": True,
        "hasLegs": True,
        "hasGripHands": True,
        "hasOwnHalo": bool(cfg.get("has_own_halo")),
        "restArmL": 0.0,
        "restArmR": 0.0,
        "headBox": cfg["head_box"],
        "eyeLayer": {"maxDX": 5.5, "maxDY": 3.4},
        "pivots": {
            "neck": [nx, ny],
            "shoulderL": list(sh_l),
            "elbowL": list(el_l),
            "shoulderR": list(sh_r),
            "elbowR": list(el_r),
            "hipL": list(hip_l),
            "hipR": list(hip_r),
            "templeL": list(cfg["temple_l"]),
            "templeR": list(cfg["temple_r"]),
            "crown": list(cfg["crown_pivot"]),
            "tail": list(cfg.get("tail_pivot", [428, 636])),
        },
        "face": {
            "eyeL": [round(eye_l_c[0] / W, 4), round(eye_l_c[1] / H, 4)],
            "eyeR": [round(eye_r_c[0] / W, 4), round(eye_r_c[1] / H, 4)],
            "mouth": [round(mouth_x / W, 4), round(mouth_y / H, 4)],
            "center": [round(mid_x / W, 4), round(eye_y / H, 4)],
            "eyeRadius": 0.022,
            "mouthRadius": 0.020,
            "faceRadius": 0.075,
        },
    }
    (out_dir / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"[OK] Built full-body walking+gripping rig: {out_dir}")


def upgrade_hisui_walking_and_grip() -> None:
    """Split Hisui Tenya's legs behind her central qipao apron panel + add brown-ruffle grip_hands.png."""
    h_dir = MODELS / "hisui-tenya"
    p_dir = h_dir / "parts"
    rig_p = h_dir / "rig.json"
    rig = json.loads(rig_p.read_text(encoding="utf-8"))
    body_im = Image.open(h_dir / "body_clean.png").convert("RGBA")
    arr = np.array(body_im)
    H, W = CANVAS_H, CANVAS_W
    yy, xx = np.mgrid[0:H, 0:W]

    # Remove stray lower teal wisps that might cling to knees/ankles when splitting legs
    hip_y = 656
    hip_l = (302, hip_y - 26)
    hip_r = (376, hip_y - 26)

    # Exclude bright flowing cyan hagoromo ribbon & upper sleeves/hands outside thighs
    r, g, b, a = arr[..., 0].astype(np.float32), arr[..., 1].astype(np.float32), arr[..., 2].astype(np.float32), arr[..., 3]
    is_outer_cyan = ((b - r) > 20) & ((g - r) > 16) & ((xx < 268) | (xx > 406)) & (yy < 840)
    m_leg_l = _soft_poly(H, W, [(240, hip_y - 8), (339, hip_y - 8), (339, 1080), (240, 1080)], feather=1.8)
    m_leg_r = _soft_poly(H, W, [(339, hip_y - 8), (438, hip_y - 8), (438, 1080), (339, 1080)], feather=1.8)
    m_leg_l = np.where(is_outer_cyan, 0.0, m_leg_l)
    m_leg_r = np.where(is_outer_cyan, 0.0, m_leg_r)

    leg_l_im = _make_leg_cap(_apply_mask(body_im, m_leg_l), hip_l, (282, 700, 326, 738), -1)
    leg_r_im = _make_leg_cap(_apply_mask(body_im, m_leg_r), hip_r, (352, 700, 396, 738), +1)
    leg_l_im.save(p_dir / "leg_l.png")
    leg_r_im.save(p_dir / "leg_r.png")

    # Keep central dark qipao apron panel (x=298..384, y=490..726) OPAQUE on top of leg_l & leg_r in torso.png!
    old_torso = Image.open(p_dir / "torso.png").convert("RGBA")
    t_arr = np.array(old_torso)
    apron_keep = _soft_poly(H, W, [(296, 480), (384, 480), (382, 650), (339, 732), (298, 650)], feather=2.0)
    keep_upper = (yy <= hip_y - 4).astype(np.float32)
    keep_mask = np.maximum(keep_upper, apron_keep)
    t_arr[..., 3] = np.clip(t_arr[..., 3].astype(np.float32) * keep_mask, 0, 255).astype(np.uint8)
    Image.fromarray(t_arr, "RGBA").save(p_dir / "torso.png")

    # Brown-ruffle ledge-gripping hands sprite!
    build_grip_hands(p_dir / "grip_hands.png", skin_rgb=(251, 234, 228), cuff_style="hisui_ruffle")

    rig["hasLegs"] = True
    rig["hasGripHands"] = True
    rig["pivots"]["hipL"] = list(hip_l)
    rig["pivots"]["hipR"] = list(hip_r)
    rig_p.write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print("[OK] Upgraded Hisui Tenya with walking legs + apron layer + brown-ruffle grip_hands.png")


def build_fubuki_grips() -> None:
    build_grip_hands(MODELS / "fubuki-live2d" / "grip_hands.png", skin_rgb=(252, 234, 226), cuff_style="fubuki_white")
    build_grip_hands(MODELS / "fubuki-kurokami-live2d" / "grip_hands.png", skin_rgb=(252, 234, 226), cuff_style="kuro_black")
    print("[OK] Saved Fubuki & Kurokami grip_hands.png")


CHARACTER_SPECS = [
    {
        "id": "antigravity-a",
        "src": "antigravity_chan_key_visual_1798210584782.jpg",
        "has_own_halo": True,
        "eye_color": "blue",
        "eye_y_band": (168, 206),
        "mouth_dy": 32.0,
        "neck_y": 258,
        "sh_l": (288, 304), "el_l": (254, 412),
        "sh_r": (432, 304), "el_r": (466, 412),
        "upper_l_poly": [(298, 286), (280, 418), (218, 418), (232, 325), (264, 286)],
        "fore_l_poly":  [(278, 396), (266, 456), (226, 560), (138, 560), (144, 470), (214, 396)],
        "upper_r_poly": [(422, 286), (456, 286), (488, 325), (502, 418), (440, 418)],
        "fore_r_poly":  [(442, 396), (506, 396), (576, 470), (582, 560), (494, 560), (454, 456)],
        "torso_keep_l": [(292, 280), (360, 280), (360, 622), (242, 622), (268, 460)],
        "torso_keep_r": [(360, 280), (428, 280), (452, 460), (478, 622), (360, 622)],
        "hip_y": 608, "skirt_bot": 626,
        "head_poly": [(252, 82), (468, 82), (470, 258), (408, 272), (360, 258), (312, 272), (250, 258)],
        "head_box": [244, 80, 476, 272],
        "side_l_poly": [(254, 155), (308, 155), (312, 268), (254, 268)],
        "side_r_poly": [(412, 155), (466, 155), (466, 268), (408, 268)],
        "temple_l": (286, 182), "temple_r": (434, 182),
        "crown_pivot": (360, 96),
        "cuff_style": "tech_navy",
    },
    {
        "id": "antigravity-b",
        "src": "antigravity_chan_starlight_research_maid_1798210640695.jpg",
        "has_own_halo": True,
        "eye_color": "blue",
        "eye_y_band": (166, 206),
        "mouth_dy": 32.0,
        "neck_y": 258,
        "sh_l": (288, 304), "el_l": (254, 412),
        "sh_r": (432, 304), "el_r": (466, 412),
        "upper_l_poly": [(298, 286), (282, 418), (218, 418), (234, 325), (264, 286)],
        "fore_l_poly":  [(280, 396), (266, 456), (222, 560), (138, 560), (144, 470), (214, 396)],
        "upper_r_poly": [(422, 286), (456, 286), (486, 325), (502, 418), (438, 418)],
        "fore_r_poly":  [(440, 396), (506, 396), (576, 470), (582, 560), (498, 560), (454, 456)],
        "torso_keep_l": [(292, 280), (360, 280), (360, 668), (212, 668), (254, 490)],
        "torso_keep_r": [(360, 280), (428, 280), (466, 490), (508, 668), (360, 668)],
        "hip_y": 644, "skirt_bot": 672,
        "head_poly": [(252, 82), (468, 82), (470, 258), (408, 272), (360, 258), (312, 272), (250, 258)],
        "head_box": [244, 80, 476, 274],
        "side_l_poly": [(198, 128), (296, 128), (296, 392), (190, 392)],
        "side_r_poly": [(424, 128), (522, 128), (530, 392), (424, 392)],
        "temple_l": (272, 148), "temple_r": (448, 148),
        "crown_pivot": (360, 96),
        "cuff_style": "maid_frill",
    },
    {
        "id": "codex-a",
        "src": "codex_chan_white_dragon_architect_1798210696041.jpg",
        "has_own_halo": False,
        "eye_color": "green",
        "eye_y_band": (162, 200),
        "mouth_dy": 32.0,
        "neck_y": 252,
        "sh_l": (286, 294), "el_l": (256, 408),
        "sh_r": (434, 294), "el_r": (464, 408),
        "upper_l_poly": [(296, 278), (282, 412), (222, 412), (236, 320), (264, 278)],
        "fore_l_poly":  [(282, 392), (268, 456), (226, 558), (146, 558), (154, 466), (218, 392)],
        "upper_r_poly": [(424, 278), (456, 278), (484, 320), (498, 412), (438, 412)],
        "fore_r_poly":  [(438, 392), (502, 392), (566, 466), (574, 558), (494, 558), (452, 456)],
        "torso_keep_l": [(290, 272), (360, 272), (360, 626), (232, 626), (264, 450)],
        "torso_keep_r": [(360, 272), (430, 272), (456, 450), (488, 626), (360, 626)],
        "hip_y": 612, "skirt_bot": 632,
        "head_poly": [(244, 72), (476, 72), (476, 254), (408, 268), (360, 254), (312, 268), (244, 254)],
        "head_box": [238, 60, 482, 270],
        "crown_poly": [(232, 16), (488, 16), (488, 134), (412, 134), (400, 96), (320, 96), (308, 134), (232, 134)],
        "crown_pivot": (360, 108),
        "tail_poly": [(418, 592), (528, 602), (618, 680), (626, 956), (420, 956), (416, 650)],
        "tail_pivot": (428, 634),
        "side_l_poly": [(190, 180), (288, 180), (292, 424), (176, 424)],
        "side_r_poly": [(432, 180), (530, 180), (544, 424), (428, 424)],
        "temple_l": (282, 184), "temple_r": (438, 184),
        "cuff_style": "dragon_white",
    },
    {
        "id": "codex-b",
        "src": "codex_chan_emerald_cyber_coder_key_visual_1798211177080.jpg",
        "has_own_halo": False,
        "eye_color": "green",
        "eye_y_band": (150, 180),
        "eye_l": (331, 165), "eye_r": (389, 165),
        "mouth_xy": (360, 198),
        "skin_rgb": (252, 233, 218),
        "neck_y": 258,
        "sh_l": (286, 304), "el_l": (252, 412),
        "sh_r": (434, 304), "el_r": (468, 412),
        "upper_l_poly": [(296, 286), (280, 416), (214, 416), (230, 326), (262, 286)],
        "fore_l_poly":  [(278, 396), (264, 456), (222, 566), (126, 566), (134, 466), (210, 396)],
        "upper_r_poly": [(424, 286), (458, 286), (490, 326), (506, 416), (440, 416)],
        "fore_r_poly":  [(442, 396), (510, 396), (586, 466), (594, 566), (498, 566), (456, 456)],
        "torso_keep_l": [(290, 278), (360, 278), (360, 608), (242, 608), (266, 460)],
        "torso_keep_r": [(360, 278), (430, 278), (454, 460), (478, 608), (360, 608)],
        "hip_y": 592, "skirt_bot": 612,
        "head_poly": [(252, 18), (472, 18), (472, 258), (408, 272), (360, 258), (312, 272), (252, 258)],
        "head_box": [244, 14, 480, 274],
        "side_l_poly": [(260, 150), (312, 150), (314, 268), (258, 268)],
        "side_r_poly": [(412, 74), (546, 74), (558, 394), (416, 394)],
        "temple_l": (286, 178), "temple_r": (428, 128),
        "crown_pivot": (360, 74),
        "cuff_style": "cyber_glove",
    },
    {
        "id": "claude-a",
        "src": "claude_chan_vtuber_fullbody_1798210952432.jpg",
        "has_own_halo": False,
        "eye_color": "amber",
        "eye_y_band": (136, 168),
        "eye_l": (329, 150), "eye_r": (391, 150),
        "mouth_xy": (360, 185),
        "skin_rgb": (253, 233, 215),
        "neck_y": 258,
        "sh_l": (286, 304), "el_l": (254, 412),
        "sh_r": (434, 304), "el_r": (466, 412),
        "upper_l_poly": [(296, 286), (282, 416), (220, 416), (236, 326), (264, 286)],
        "fore_l_poly":  [(280, 396), (266, 456), (226, 566), (144, 566), (150, 468), (216, 396)],
        "upper_r_poly": [(424, 286), (456, 286), (484, 326), (500, 416), (438, 416)],
        "fore_r_poly":  [(440, 396), (504, 396), (570, 468), (576, 566), (494, 566), (454, 456)],
        "torso_keep_l": [(290, 278), (360, 278), (360, 666), (224, 666), (256, 480)],
        "torso_keep_r": [(360, 278), (430, 278), (464, 480), (496, 666), (360, 666)],
        "hip_y": 644, "skirt_bot": 672,
        "head_poly": [(244, 18), (476, 18), (476, 260), (410, 272), (360, 258), (310, 272), (244, 260)],
        "head_box": [238, 14, 482, 274],
        "crown_poly": [(406, 104), (462, 104), (462, 138), (406, 138)],
        "crown_pivot": (428, 122),
        "side_l_poly": [(198, 168), (294, 168), (294, 408), (190, 408)],
        "side_r_poly": [(426, 168), (522, 168), (530, 408), (426, 408)],
        "temple_l": (284, 182), "temple_r": (436, 182),
        "cuff_style": "knit_cream",
    },
    {
        "id": "claude-b",
        "src": "claude_chan_artisan_engineer_key_visual_1798211339129.jpg",
        "has_own_halo": False,
        "has_gold_glasses": True,
        "eye_color": "amber",
        "eye_y_band": (134, 166),
        "eye_l": (328, 148), "eye_r": (392, 148),
        "mouth_xy": (360, 183),
        "skin_rgb": (252, 233, 216),
        "neck_y": 256,
        "sh_l": (288, 300), "el_l": (256, 404),
        "sh_r": (432, 300), "el_r": (464, 404),
        "upper_l_poly": [(298, 282), (282, 408), (222, 408), (236, 320), (266, 282)],
        "fore_l_poly":  [(282, 388), (268, 452), (228, 558), (146, 558), (154, 464), (218, 388)],
        "upper_r_poly": [(422, 282), (454, 282), (484, 320), (498, 408), (438, 408)],
        "fore_r_poly":  [(438, 388), (502, 388), (566, 464), (574, 558), (492, 558), (452, 452)],
        "torso_keep_l": [(292, 276), (360, 276), (360, 650), (218, 650), (254, 470)],
        "torso_keep_r": [(360, 276), (428, 276), (466, 470), (502, 650), (360, 650)],
        "hip_y": 628, "skirt_bot": 656,
        "head_poly": [(248, 18), (472, 18), (472, 258), (408, 270), (360, 256), (312, 270), (248, 258)],
        "head_box": [242, 14, 478, 272],
        "crown_poly": [(404, 114), (464, 114), (464, 172), (404, 172)],
        "crown_pivot": (432, 142),
        "side_l_poly": [(244, 152), (308, 152), (310, 272), (244, 272)],
        "side_r_poly": [(412, 152), (476, 152), (476, 272), (410, 272)],
        "temple_l": (282, 172), "temple_r": (438, 172),
        "cuff_style": "shirt_white",
    },
]


def save_diagnostic_sheet() -> None:
    """Save composite + walking stride + eye/blink/mouth_open + grip_hands check sheet."""
    all_ids = [c["id"] for c in CHARACTER_SPECS] + ["hisui-tenya"]
    tw, th = 220, 330
    sheet = Image.new("RGB", (tw * len(all_ids), th * 3 + 120), (14, 18, 28))
    d = ImageDraw.Draw(sheet)

    for i, cid in enumerate(all_ids):
        p_dir = MODELS / cid / "parts"
        rig = json.loads((MODELS / cid / "rig.json").read_text(encoding="utf-8"))
        # Row 0: Standing full composite
        comp = Image.new("RGBA", (CANVAS_W, CANVAS_H), (18, 22, 34, 255))
        for fn in ("tail.png", "hagoromo.png", "back_hair.png", "leg_l.png", "leg_r.png", "torso.png", "arm_r.png", "forearm_r.png", "eye_whites.png", "iris_l.png", "iris_r.png", "head_face.png", "side_hair_l.png", "side_hair_r.png", "crown_acc.png", "arm_l.png", "forearm_l.png", "halo_own.png"):
            fp = p_dir / fn
            if fp.exists():
                comp.alpha_composite(Image.open(fp).convert("RGBA"))
        sheet.paste(comp.resize((tw, th), Image.Resampling.LANCZOS).convert("RGB"), (i * tw, 0))
        d.text((i * tw + 8, 6), cid, fill=(100, 250, 190))

        # Row 1: Walking stride pose (+15° / -15° legs + counter-swing arms!) to prove zero skirt-hip gap!
        walk = Image.new("RGBA", (CANVAS_W, CANVAS_H), (18, 22, 34, 255))
        hl = tuple(rig["pivots"]["hipL"])
        hr = tuple(rig["pivots"]["hipR"])
        sl = tuple(rig["pivots"]["shoulderL"])
        sr = tuple(rig["pivots"]["shoulderR"])
        if (p_dir / "tail.png").exists():
            walk.alpha_composite(Image.open(p_dir / "tail.png").convert("RGBA"))
        if (p_dir / "back_hair.png").exists():
            walk.alpha_composite(Image.open(p_dir / "back_hair.png").convert("RGBA"))
        if (p_dir / "leg_l.png").exists():
            walk.alpha_composite(Image.open(p_dir / "leg_l.png").convert("RGBA").rotate(-10, center=hl, resample=Image.Resampling.BICUBIC))
        if (p_dir / "leg_r.png").exists():
            walk.alpha_composite(Image.open(p_dir / "leg_r.png").convert("RGBA").rotate(10, center=hr, resample=Image.Resampling.BICUBIC))
        walk.alpha_composite(Image.open(p_dir / "torso.png").convert("RGBA"))
        for fn, piv, ang in (("arm_r.png", sr, -8), ("forearm_r.png", sr, -8), ("arm_l.png", sl, 8), ("forearm_l.png", sl, 8)):
            fp = p_dir / fn
            if fp.exists():
                walk.alpha_composite(Image.open(fp).convert("RGBA").rotate(ang, center=piv, resample=Image.Resampling.BICUBIC))
        for fn in ("eye_whites.png", "iris_l.png", "iris_r.png", "head_face.png", "mouth_open.png", "head_smile.png", "side_hair_l.png", "side_hair_r.png", "crown_acc.png", "halo_own.png"):
            fp = p_dir / fn
            if fp.exists():
                walk.alpha_composite(Image.open(fp).convert("RGBA"))
        sheet.paste(walk.resize((tw, th), Image.Resampling.LANCZOS).convert("RGB"), (i * tw, th))
        d.text((i * tw + 8, th + 6), f"{cid} stride+smile", fill=(255, 220, 120))

        # Row 2: Zoomed face blink/mouth_open crop
        z_box = (260, 76, 460, 276)
        face_z = walk.crop(z_box).resize((tw, tw), Image.Resampling.LANCZOS)
        sheet.paste(face_z.convert("RGB"), (i * tw, th * 2))

        # Row 3: Grip hands over simulated dark taskbar edge!
        gp = p_dir / "grip_hands.png"
        if gp.exists():
            gb = Image.new("RGBA", (360, 110), (30, 36, 52, 255))
            ImageDraw.Draw(gb).rectangle([0, 68, 360, 110], fill=(12, 16, 26, 255))
            ImageDraw.Draw(gb).line([(0, 68), (360, 68)], fill=(70, 90, 120, 255), width=2)
            gb.alpha_composite(Image.open(gp).convert("RGBA"))
            sheet.paste(gb.resize((tw, 80), Image.Resampling.LANCZOS).convert("RGB"), (i * tw, th * 2 + tw + 12))

    out = SCR / "check_6_rigs_and_grips.png"
    sheet.save(out)
    print(f"[SAVED] {out}")


def main() -> None:
    from rembg import new_session

    session = new_session("isnet-anime")
    for cfg in CHARACTER_SPECS:
        _build_one_original(cfg, session)
    upgrade_hisui_walking_and_grip()
    build_fubuki_grips()
    save_diagnostic_sheet()


if __name__ == "__main__":
    main()
