"""
Build Shirakami Fubuki Multi-Version Collection (Phase 1 — zero paid credits):
  1. models/fubuki-kurokami-live2d/  (Full Cubism 4 Kurokami black-fox / crimson-eye Live2D!)
  2. models/fubuki-glasses-live2d/   (Crimson half-rim glasses + Chibi mode accessory + thumb!)
  3. Shared Full-Body Hybrid Extensions (`lower_fubuki.png`, `tail_fubuki.png`,
     `lower_kurokami.png`, `tail_kurokami.png`) derived from high-res anime art so ALL 3
     Fubuki Live2D versions render 100% head-to-toe uncropped in Full-Body Mode!

Phase 2 (`--build-styles`):
  Using crisp transparent bust captures from Live2D (plus existing local high-res anime bases):
  4. models/fubuki-sd/               (720x1080 full-body + bust articulated multi-joint SD rig)
  5. models/fubuki-pixel/            (90x90 bust + 90x135 full-body crisp integer-dot pixel art)
  6. models/fubuki-gekkiga/          (720x720 bust + 720x1080 full-body pure B&W sumi-ink Gekkiga)
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
ART = Path(r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e")
FBK_SRC = ROOT / "models" / "fubuki-live2d"
KUR_DIR = ROOT / "models" / "fubuki-kurokami-live2d"
GLS_DIR = ROOT / "models" / "fubuki-glasses-live2d"


def _extract_white_bg_fg(src_path: Path) -> Image.Image:
    rgb = np.array(Image.open(src_path).convert("RGB"))
    r, g, b = rgb[..., 0].astype(np.float32), rgb[..., 1].astype(np.float32), rgb[..., 2].astype(np.float32)
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    cand_bg = (r > 238) & (g > 238) & (b > 238) & (sat < 16)
    lbl, _ = ndimage.label(cand_bg)
    border_ids = (
        set(np.unique(lbl[0, :]))
        | set(np.unique(lbl[-1, :]))
        | set(np.unique(lbl[:, 0]))
        | set(np.unique(lbl[:, -1]))
    )
    border_ids.discard(0)
    bg = np.isin(lbl, list(border_ids))
    # Also remove pure white gaps trapped between legs or under armpits
    pure_gap = (r > 249) & (g > 249) & (b > 249) & (sat < 6)
    glbl, gnum = ndimage.label(pure_gap)
    if gnum > 0:
        gcnt = np.bincount(glbl.ravel()); gcnt[0] = 0
        big_gaps = np.where(gcnt >= 220)[0]
        bg |= np.isin(glbl, big_gaps)
    fg = ~bg
    # Keep largest component (plus floating halo if small nearby)
    flbl, fnum = ndimage.label(fg)
    if fnum > 1:
        fcnt = np.bincount(flbl.ravel()); fcnt[0] = 0
        keep = fcnt >= 180
        keep[0] = False
        keep[int(fcnt.argmax())] = True
        fg = keep[flbl]
    rgba = np.zeros((rgb.shape[0], rgb.shape[1], 4), dtype=np.uint8)
    rgba[..., :3] = rgb
    alpha_f = ndimage.gaussian_filter(fg.astype(np.float32), sigma=0.55)
    rgba[..., 3] = np.clip(alpha_f * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def build_glasses_sprite(out_path: Path) -> Image.Image:
    """Crisp 4x-supersampled stylish crimson-red anime half-rim glasses."""
    W, H = 360, 128
    S = 3
    im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")

    red_main = (214, 34, 52, 255)
    red_dark = (128, 18, 30, 255)
    lens_tint = (232, 248, 255, 62)

    # Left and right lenses (sleek anime rounded-rectangular frame)
    for x0, x1 in ((28, 160), (200, 332)):
        box = [x0 * S, 24 * S, x1 * S, 102 * S]
        d.rounded_rectangle(box, radius=24 * S, fill=lens_tint, outline=red_dark, width=4 * S)
        # Diagonal subtle lens shine
        d.polygon(
            [(x0 * S + 18 * S, 94 * S), (x0 * S + 44 * S, 94 * S), (x0 * S + 84 * S, 28 * S), (x0 * S + 58 * S, 28 * S)],
            fill=(255, 255, 255, 118),
        )
        d.polygon(
            [(x0 * S + 92 * S, 28 * S), (x0 * S + 104 * S, 28 * S), (x0 * S + 64 * S, 94 * S), (x0 * S + 52 * S, 94 * S)],
            fill=(255, 255, 255, 68),
        )
        # Bold crimson upper rim + thin crisp lower frame
        d.rounded_rectangle(box, radius=24 * S, outline=red_main, width=3 * S)
        d.line([(x0 * S + 8 * S, 25 * S), (x1 * S - 8 * S, 25 * S)], fill=red_main, width=8 * S)
        d.line([(x0 * S - 10 * S, 32 * S), (x0 * S + 10 * S, 26 * S)], fill=red_main, width=5 * S) if x0 < 100 else d.line([(x1 * S - 10 * S, 26 * S), (x1 * S + 10 * S, 32 * S)], fill=red_main, width=5 * S)

    # Center crimson nose bridge
    d.arc([158 * S, 44 * S, 202 * S, 76 * S], start=190, end=350, fill=red_dark, width=6 * S)
    d.arc([158 * S, 42 * S, 202 * S, 74 * S], start=190, end=350, fill=red_main, width=4 * S)

    out = im.resize((W, H), Image.Resampling.LANCZOS)
    out.save(out_path)
    return out


def _catmull_rom(pts: list[tuple[float, float]], samples_per_seg: int = 8) -> list[tuple[float, float]]:
    out = []
    n = len(pts)
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    return out


def build_fox_tail_sprite(out_path: Path, dark_kurokami: bool = False) -> Image.Image:
    """Silky lush fluffy multi-tuft anime fox tail sprite (transparent RGBA)."""
    W, H = 360, 420
    S = 2
    im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    # Fluffy sculpted outer contour with 3 organic fur-tuft scallops along lower curve!
    ctrl = [
        (36, 352), (62, 286), (112, 224), (156, 152), (208, 92),
        (262, 42), (298, 22), (316, 56), (324, 118), (308, 174),
        (322, 198), (288, 240), (296, 262), (242, 304), (240, 326),
        (166, 352), (98, 376), (44, 370),
    ]
    pts_s = [(x * S, y * S) for x, y in _catmull_rom(ctrl, 8)]

    if dark_kurokami:
        base_col = (34, 34, 46, 255)
        shade_col = (18, 18, 26, 255)
        tip_col = (196, 38, 60, 255)
        outline_col = (12, 10, 16, 255)
        hi_col = (88, 84, 110, 165)
    else:
        base_col = (248, 250, 253, 255)
        shade_col = (204, 212, 228, 255)
        tip_col = (44, 48, 62, 255)
        outline_col = (72, 78, 96, 235)
        hi_col = (255, 255, 255, 235)

    mask_l = Image.new("L", (W * S, H * S), 0)
    ImageDraw.Draw(mask_l).polygon(pts_s, fill=255)
    inner = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    idraw = ImageDraw.Draw(inner, "RGBA")
    idraw.polygon(pts_s, fill=base_col)

    sh_ctrl = [(52, 368), (132, 324), (206, 266), (264, 198), (304, 128), (340, 164), (302, 264), (228, 330), (138, 374), (56, 388)]
    idraw.polygon([(x * S, y * S) for x, y in _catmull_rom(sh_ctrl, 6)], fill=shade_col)

    tip_poly = [
        (178, 134), (212, 116), (226, 152), (248, 120), (268, 162),
        (292, 130), (344, 154), (340, 10), (190, 10),
    ]
    idraw.polygon([(x * S, y * S) for x, y in tip_poly], fill=tip_col)

    hl_ctrl = [(82, 278), (136, 206), (196, 134), (222, 104), (234, 120), (186, 186), (126, 256), (92, 294)]
    idraw.polygon([(x * S, y * S) for x, y in _catmull_rom(hl_ctrl, 6)], fill=hi_col)

    im.paste(inner, (0, 0), mask_l)
    d = ImageDraw.Draw(im, "RGBA")
    d.line(pts_s + [pts_s[0]], fill=outline_col, width=int(2.4 * S), joint="curve")
    out = im.resize((W, H), Image.Resampling.LANCZOS)
    out.save(out_path)
    return out


def build_waist_belt_overlay(out_path: Path, dark_kurokami: bool = False) -> Image.Image:
    """High-waisted anime sailor ribbon-belt & flare sash concealing the .moc3 bust cut line."""
    W, H = 300, 96
    S = 2
    im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")
    if dark_kurokami:
        coat = (30, 30, 40, 255)
        belt = (20, 18, 28, 255)
        trim = (212, 42, 64, 255)
        buckle = (232, 232, 240, 255)
        outline = (10, 10, 16, 255)
    else:
        coat = (244, 246, 250, 255)
        belt = (34, 40, 56, 255)
        trim = (56, 189, 248, 255)
        buckle = (248, 250, 252, 255)
        outline = (62, 68, 86, 240)

    # Flared white/obsidian jacket hem band hugging waist seamlessly
    hem_pts = [(16 * S, 24 * S), (284 * S, 24 * S), (294 * S, 64 * S), (6 * S, 64 * S)]
    d.polygon(hem_pts, fill=coat, outline=outline)
    # Dark waistband sash
    d.rounded_rectangle([18 * S, 28 * S, 282 * S, 58 * S], radius=8 * S, fill=belt, outline=outline, width=2 * S)
    # Glowing accent piping along top & bottom of sash
    d.line([(20 * S, 36 * S), (280 * S, 36 * S)], fill=trim, width=3 * S)
    d.line([(20 * S, 50 * S), (280 * S, 50 * S)], fill=trim, width=2 * S)
    # Center silver-white buckle / ribbon bow clasp
    d.rounded_rectangle([126 * S, 26 * S, 174 * S, 60 * S], radius=8 * S, fill=buckle, outline=outline, width=2 * S)
    d.rounded_rectangle([136 * S, 34 * S, 164 * S, 52 * S], radius=4 * S, fill=trim)
    # Hanging sailor sash tails on left/right so lower transition looks natural!
    d.polygon([(118 * S, 56 * S), (138 * S, 56 * S), (124 * S, 90 * S), (104 * S, 86 * S)], fill=trim, outline=outline)
    d.polygon([(162 * S, 56 * S), (182 * S, 56 * S), (196 * S, 86 * S), (176 * S, 90 * S)], fill=trim, outline=outline)

    # Gently feather very outer left/right corners
    out = im.resize((W, H), Image.Resampling.LANCZOS)
    out.save(out_path)
    return out


def build_lower_body_from_ref(out_path: Path, dark_kurokami: bool = False) -> Image.Image:
    """
    Build clean lower-body anime outfit (coat tails + pleated skirt + legs + tall boots)
    from `antigravity_chan_tpose_ref_1798190805329.jpg`, strictly recolored to Fubuki or Kurokami!
    """
    ref_path = ART / "antigravity_chan_tpose_ref_1798190805329.jpg"
    fg = _extract_white_bg_fg(ref_path)
    arr = np.array(fg)
    H, W = arr.shape[:2]
    # Keep strictly from waist/upper-chest down (y >= 460..985) and strip outstretched T-pose arms!
    # In tpose_ref (1024x1024): skirt/hips x=385..640, waist y=460, feet y=985
    keep_mask = np.zeros((H, W), dtype=np.float32)
    keep_mask[445:998, 372:652] = 1.0
    # Smoothly feather top waist join so it tucks invisibly behind Live2D upper torso!
    top_fade = np.clip((np.arange(H)[:, None] - 445.0) / 36.0, 0.0, 1.0)
    keep_mask *= top_fade
    arr[..., 3] = np.clip(arr[..., 3].astype(np.float32) * keep_mask, 0, 255).astype(np.uint8)

    r = arr[..., 0].astype(np.float32)
    g = arr[..., 1].astype(np.float32)
    b = arr[..., 2].astype(np.float32)
    a = arr[..., 3]
    vis = a > 20
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    yy = np.arange(H)[:, None]

    # Identify skin (legs) vs outfit pixels
    is_skin = vis & (yy >= 580) & (yy <= 780) & (r > 210) & ((r - b) > 18) & ((r - g) >= 5)
    is_cyan_trim = vis & (b > r + 24) & (g > r + 18) & (~is_skin)
    is_skirt_purple = vis & (yy >= 505) & (yy <= 620) & (b > g + 8) & (sat > 14)
    is_white_coat = vis & (yy < 540) & (lum > 185) & (sat < 35) & (~is_skin)
    is_dark_boot = vis & (yy >= 720) & (lum < 140)

    nr, ng, nb = r.copy(), g.copy(), b.copy()
    if dark_kurokami:
        # Glossy obsidian coat/skirt/boots + glowing crimson-red trim!
        nr = np.where(is_white_coat | is_skirt_purple, 28 + lum * 0.16, nr)
        ng = np.where(is_white_coat | is_skirt_purple, 26 + lum * 0.15, ng)
        nb = np.where(is_white_coat | is_skirt_purple, 36 + lum * 0.18, nb)
        nr = np.where(is_cyan_trim, np.clip(b * 1.06 + 34, 0, 255), nr)
        ng = np.where(is_cyan_trim, np.clip(r * 0.35 + 16, 0, 255), ng)
        nb = np.where(is_cyan_trim, np.clip(r * 0.42 + 24, 0, 255), nb)
        # Black-red thigh-high boots
        nr = np.where(is_dark_boot, np.clip(lum * 0.45 + 10, 0, 255), nr)
        ng = np.where(is_dark_boot, np.clip(lum * 0.40 + 8, 0, 255), ng)
        nb = np.where(is_dark_boot, np.clip(lum * 0.46 + 14, 0, 255), nb)
    else:
        # Shirakami Fubuki default: crisp snow-white sailor coat hem, matte navy skirt, sky-cyan trim & black/cyan boots!
        nr = np.where(is_skirt_purple, 28 + lum * 0.22, nr)
        ng = np.where(is_skirt_purple, 34 + lum * 0.24, ng)
        nb = np.where(is_skirt_purple, 48 + lum * 0.28, nb)
        nr = np.where(is_cyan_trim, np.clip(r * 0.45 + 32, 0, 255), nr)
        ng = np.where(is_cyan_trim, np.clip(g * 1.02 + 22, 0, 255), ng)
        nb = np.where(is_cyan_trim, np.clip(b * 1.06 + 24, 0, 255), nb)

    arr[..., 0] = np.clip(nr, 0, 255).astype(np.uint8)
    arr[..., 1] = np.clip(ng, 0, 255).astype(np.uint8)
    arr[..., 2] = np.clip(nb, 0, 255).astype(np.uint8)

    ys, xs = np.where(arr[..., 3] > 20)
    crop = Image.fromarray(arr[ys.min():ys.max()+1, xs.min():xs.max()+1], "RGBA")
    crop.save(out_path)
    return crop


def build_kurokami_model() -> None:
    """Create full standalone Cubism 4 Kurokami Fubuki (`models/fubuki-kurokami-live2d/`)."""
    if KUR_DIR.exists():
        shutil.rmtree(KUR_DIR)
    (KUR_DIR / "Live 2D.4096").mkdir(parents=True, exist_ok=True)
    for fn in FBK_SRC.iterdir():
        if fn.is_file() and fn.name != "thumb.png":
            shutil.copy2(fn, KUR_DIR / fn.name)

    src_tex = FBK_SRC / "Live 2D.4096" / "texture_00.png"
    arr = np.array(Image.open(src_tex).convert("RGBA"))
    H, W = arr.shape[:2]
    r = arr[..., 0].astype(np.float32)
    g = arr[..., 1].astype(np.float32)
    b = arr[..., 2].astype(np.float32)
    a = arr[..., 3]
    vis = a > 12
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    yy = np.arange(H)[:, None]
    xx = np.arange(W)[None, :]

    # Strictly protect Face Base, Eye Sclera, Mouth/Teeth, and ALL warm peach Skin UV islands!
    in_face = (xx >= 1245) & (xx <= 1665) & (yy <= 585)
    in_sclera = (
        ((xx >= 2428) & (xx <= 2544) & (yy >= 408) & (yy <= 478))
        | ((xx >= 2654) & (xx <= 2768) & (yy >= 408) & (yy <= 478))
    )
    in_mouth = (
        ((xx >= 2538) & (xx <= 2738) & (yy >= 472) & (yy <= 522))
        | ((xx >= 3282) & (xx <= 3392) & (yy >= 472) & (yy <= 512))
    )
    is_warm_skin = (r > 188) & ((r - b) > 14) & ((r - g) >= 4) & (
        ((xx >= 3440) & (xx <= 3668) & (yy >= 258) & (yy <= 488))
        | ((xx >= 3682) & (xx <= 4026) & (yy <= 365))
        | ((xx >= 635) & (xx <= 1210) & (yy >= 95) & (yy <= 550))
    )
    protect = in_face | in_sclera | in_mouth | is_warm_skin

    # Detect cyan iris eyes, scarf, sailor trim & side accent strips
    in_iris = (
        ((xx >= 2242) & (xx <= 2312) & (yy >= 470) & (yy <= 544))
        | ((xx >= 3380) & (xx <= 3444) & (yy >= 294) & (yy <= 366))
    )
    is_cyan = vis & (~protect) & (in_iris | ((b > r + 18) & (g > r + 12) & (sat > 20)))

    # Everything else non-protected that isn't already pure dark black -> glossy Kurokami obsidian black!
    is_white_or_grey = vis & (~protect) & (~is_cyan) & (lum > 72)

    nr, ng, nb = r.copy(), g.copy(), b.copy()

    # Transform hair/ears/white coat -> rich obsidian charcoal with crisp glossy highlights & 3D shading!
    nr = np.where(is_white_or_grey, np.clip(18.0 + lum * 0.21, 0, 255), nr)
    ng = np.where(is_white_or_grey, np.clip(18.0 + lum * 0.20, 0, 255), ng)
    nb = np.where(is_white_or_grey, np.clip(26.0 + lum * 0.23, 0, 255), nb)

    # Transform cyan iris eyes & scarf/trim -> glowing crimson-ruby / dark wine!
    nr = np.where(is_cyan, np.clip(np.maximum(g, b) * 1.08 + 26.0, 0, 255), nr)
    ng = np.where(is_cyan, np.clip(r * 0.35 + g * 0.14, 0, 255), ng)
    nb = np.where(is_cyan, np.clip(r * 0.28 + b * 0.18, 0, 255), nb)

    arr[..., 0] = nr.astype(np.uint8)
    arr[..., 1] = ng.astype(np.uint8)
    arr[..., 2] = nb.astype(np.uint8)
    Image.fromarray(arr, "RGBA").save(KUR_DIR / "Live 2D.4096" / "texture_00.png")

    # Build shared Kurokami hybrid full-body extension, waist sash & tail
    build_lower_body_from_ref(KUR_DIR / "lower_kurokami.png", dark_kurokami=True)
    build_waist_belt_overlay(KUR_DIR / "waist_kurokami.png", dark_kurokami=True)
    build_fox_tail_sprite(KUR_DIR / "tail_kurokami.png", dark_kurokami=True)
    # Build quick placeholder thumb (updated cleanly from live Live2D capture in verify script!)
    src_th = np.array(Image.open(FBK_SRC / "thumb.png").convert("RGBA"))
    tr, tg, tb, ta = src_th[..., 0].astype(np.float32), src_th[..., 1].astype(np.float32), src_th[..., 2].astype(np.float32), src_th[..., 3]
    tlum = 0.299 * tr + 0.587 * tg + 0.114 * tb
    t_bg = (tlum < 40) & (tb > tr)
    t_skin = (tr > 215) & ((tr - tb) > 12) & (tlum > 195)
    t_cyan = (tb > tr + 25) & (tg > tr + 20)
    t_hair = (~t_bg) & (~t_skin) & (~t_cyan) & (tlum > 90)
    src_th[..., 0] = np.where(t_hair, np.clip(20 + tlum * 0.20, 0, 255), np.where(t_cyan, np.clip(tb * 1.1 + 20, 0, 255), tr)).astype(np.uint8)
    src_th[..., 1] = np.where(t_hair, np.clip(20 + tlum * 0.19, 0, 255), np.where(t_cyan, np.clip(tr * 0.35 + 10, 0, 255), tg)).astype(np.uint8)
    src_th[..., 2] = np.where(t_hair, np.clip(28 + tlum * 0.22, 0, 255), np.where(t_cyan, np.clip(tr * 0.35 + 18, 0, 255), tb)).astype(np.uint8)
    Image.fromarray(src_th, "RGBA").save(KUR_DIR / "thumb.png")
    print(f"[OK] Built Kurokami Fubuki Live2D at {KUR_DIR}")


def build_glasses_and_default_ext() -> None:
    GLS_DIR.mkdir(parents=True, exist_ok=True)
    glasses = build_glasses_sprite(GLS_DIR / "glasses_fubuki.png")
    build_lower_body_from_ref(FBK_SRC / "lower_fubuki.png", dark_kurokami=False)
    build_waist_belt_overlay(FBK_SRC / "waist_fubuki.png", dark_kurokami=False)
    build_fox_tail_sprite(FBK_SRC / "tail_fubuki.png", dark_kurokami=False)

    # Preview thumb wearing crimson glasses!
    th = Image.open(FBK_SRC / "thumb.png").convert("RGBA")
    g_sm = glasses.resize((92, 34), Image.Resampling.LANCZOS).rotate(14, expand=True, resample=Image.Resampling.BICUBIC)
    th.alpha_composite(g_sm, (48, 86))
    th.save(GLS_DIR / "thumb.png")
    print(f"[OK] Built Fubuki glasses + shared lower body & fox tail")


def main() -> None:
    build_kurokami_model()
    build_glasses_and_default_ext()


if __name__ == "__main__":
    main()
