"""
Build CLEAN TRUE PART-SPLIT multi-joint SD Chibi rigs for all 3 community-canonical sisters:
  - models/antigravity-sd/parts/*.png + rig.json  (Cosmic silver-blue-violet bob + Gemini star pins + floating halo)
  - models/codex-sd/parts/*.png       + rig.json  (GPT White Dragon Maiden: white hair + solid curved dragon horns + emerald eyes/blossom + charcoal/white/emerald dress)
  - models/claude-sd/parts/*.png      + rig.json  (Claude Literary Ojou-sama: warm milk-tea/terracotta wavy hair + 12-ray starburst flower + ivory/terracotta cardigan)

Fixes from visual audit:
- NO fake polygon trapezoid back-hair slabs (uses feathered real painted hair layers!).
- NO sticking-out opaque shoulder circles (arm joints stay tucked cleanly behind/inside sleeves!).
- NO blue/orange face mask bleeding (keeps chibi face skin 100% pure warm peach!).
"""
from __future__ import annotations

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
ART = Path(r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e")
SIZE = 720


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
    min_area = max(90, int(mask.size * 0.0008))
    good = counts >= min_area
    good[0] = False
    good[keep] = True
    return good[lbl]


def extract_framed(src_path: Path, top_margin_frac: float = 0.17, strict_border_key: bool = False) -> Image.Image:
    rgb = np.array(Image.open(src_path).convert("RGB"))
    r, g, b = rgb[..., 0].astype(np.float32), rgb[..., 1].astype(np.float32), rgb[..., 2].astype(np.float32)
    if strict_border_key and HAS_SCIPY:
        # Border-connected chroma key so interior emerald crystal horns/eyes stay 100% solid!
        cand_green = (g > 155.0) & (r < 120.0) & (b < 120.0) & (g > np.maximum(r, b) + 55.0)
        lbl, _ = ndimage.label(cand_green)
        border_labels = set(np.unique(lbl[0, :])) | set(np.unique(lbl[-1, :])) | set(np.unique(lbl[:, 0])) | set(np.unique(lbl[:, -1]))
        border_labels.discard(0)
        is_green = np.isin(lbl, list(border_labels))
        # Also remove small fully-enclosed green gaps between arm and hair only if very neon pure #00FF00
        pure_neon = (g > 210.0) & (r < 65.0) & (b < 65.0) & (g > np.maximum(r, b) + 145.0)
        is_green = is_green | pure_neon
    else:
        is_green = (g > 135.0) & (r < 120.0) & (b < 120.0) & (g > np.maximum(r, b) + 45.0)
    fg = _erode(_largest_keep(~is_green), iters=1)
    inner = _erode(fg, iters=2)
    rim = fg & (~inner)
    out = rgb.copy()
    if rim.any():
        rm = rim & (g > r + 35) & (g > b + 35)
        if rm.any():
            out[..., 1][rm] = np.clip(np.maximum(r, b)[rm] + 4.0, 0, 255).astype(np.uint8)
    rgba = np.zeros((rgb.shape[0], rgb.shape[1], 4), dtype=np.uint8)
    rgba[..., :3] = out
    rgba[..., 3] = np.where(fg, 255, 0).astype(np.uint8)

    ys, xs = np.where(fg)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    crop = Image.fromarray(rgba[y0 : y1 + 1, x0 : x1 + 1], mode="RGBA")
    cw, ch = crop.size
    scale = min((SIZE * (1.0 - top_margin_frac)) / ch, (SIZE * 0.90) / cw)
    nw, nh = int(round(cw * scale)), int(round(ch * scale))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.alpha_composite(resized, ((SIZE - nw) // 2, SIZE - nh))
    return canvas


def _soft_poly(h: int, w: int, pts: list[tuple[int, int]], feather: float = 5.0) -> np.ndarray:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    if feather > 0:
        m = m.filter(ImageFilter.GaussianBlur(radius=feather))
    return np.array(m, dtype=np.float32) / 255.0


def _apply_mask(im: Image.Image, mask_f: np.ndarray) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    arr[..., 3] = np.clip(arr[..., 3].astype(np.float32) * mask_f, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _inpaint_neck_cap(torso_im: Image.Image, cx: int = 360, top_y: int = 478, bot_y: int = 532) -> Image.Image:
    cap = Image.new("RGBA", torso_im.size, (0, 0, 0, 0))
    dc = ImageDraw.Draw(cap, "RGBA")
    dc.rounded_rectangle([cx - 30, top_y, cx + 30, bot_y], radius=20, fill=(246, 214, 200, 255))
    dc.ellipse([cx - 28, top_y, cx + 28, top_y + 24], fill=(226, 188, 174, 190))
    cap.alpha_composite(torso_im)
    return cap


def make_soft_back_hair(base_im: Image.Image, tint_rgb=(140, 152, 232)) -> Image.Image:
    """Feathered real hair depth layer behind neck — ZERO polygon slab artifacts!"""
    mask = _soft_poly(SIZE, SIZE, [(145, 250), (575, 250), (590, 520), (520, 580), (200, 580), (130, 520)], feather=10.0)
    out = _apply_mask(base_im, mask)
    oa = np.array(out)
    v = oa[..., 3] > 10
    for ch in range(3):
        oa[..., ch] = np.where(v, np.clip(oa[..., ch].astype(np.float32) * 0.78 + tint_rgb[ch] * 0.22, 0, 255), oa[..., ch]).astype(np.uint8)
    return Image.fromarray(oa, mode="RGBA")


def regrade_codex_white_dragon_sd(im: Image.Image) -> Image.Image:
    """GPT White Dragon Maiden: pristine white hair, vivid emerald eyes/inner hair, matte charcoal & emerald hoodie."""
    arr = np.array(im.convert("RGBA"))
    r, g, b, a = arr[..., 0].astype(np.float32), arr[..., 1].astype(np.float32), arr[..., 2].astype(np.float32), arr[..., 3]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    yy = np.linspace(0.0, 1.0, SIZE, dtype=np.float32)[:, None]

    # 1. Cyan/violet streaks & starry aqua eyes -> vivid OpenAI Emerald-Mint
    is_cool = (a > 30) & (b > r + 18) & (sat > 32)
    arr[..., 0] = np.where(is_cool, np.clip(r * 0.22 + 12.0, 0, 255), r).astype(np.uint8)
    arr[..., 1] = np.where(is_cool, np.clip(np.maximum(g, b) * 0.94 + 28.0, 0, 255), g).astype(np.uint8)
    arr[..., 2] = np.where(is_cool, np.clip(b * 0.68 + 20.0, 0, 255), b).astype(np.uint8)

    # 2. Purple hoodie shoulders (y > 0.62) -> sleek matte charcoal-black
    is_purple_hoodie = (a > 30) & (yy > 0.62) & (b > g + 16) & (sat > 24)
    arr[..., 0] = np.where(is_purple_hoodie, np.clip(lum * 0.26 + 14, 0, 255), arr[..., 0]).astype(np.uint8)
    arr[..., 1] = np.where(is_purple_hoodie, np.clip(lum * 0.28 + 16, 0, 255), arr[..., 1]).astype(np.uint8)
    arr[..., 2] = np.where(is_purple_hoodie, np.clip(lum * 0.31 + 20, 0, 255), arr[..., 2]).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def split_sd_parts(
    out_dir: Path,
    normal_im: Image.Image,
    panic_im: Image.Image,
    back_hair_im: Image.Image,
    crown_acc_im: Image.Image | None,
    has_waving_arm_left: bool = True,
    has_waving_arm_right: bool = False,
) -> None:
    parts_dir = out_dir / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    normal_im.save(out_dir / "normal.png")
    panic_im.save(out_dir / "panic.png")
    back_hair_im.save(parts_dir / "back_hair.png")

    # Separate articulated waving arm cleanly without opaque shoulder balls!
    arm_l_poly = [(68, 465), (232, 458), (242, 620), (222, 719), (82, 719), (58, 565)] if has_waving_arm_left else [(140, 535), (235, 535), (225, 719), (125, 719)]
    arm_r_poly = [(488, 445), (656, 445), (668, 585), (636, 719), (492, 719)] if has_waving_arm_right else [(488, 540), (620, 550), (635, 719), (498, 719)]

    m_arm_l = _soft_poly(SIZE, SIZE, arm_l_poly, feather=4.0)
    m_arm_r = _soft_poly(SIZE, SIZE, arm_r_poly, feather=4.0)
    m_head = _soft_poly(SIZE, SIZE, [(115, 105), (605, 105), (598, 520), (505, 555), (360, 548), (215, 555), (122, 520)], feather=6.0)
    if has_waving_arm_left:
        m_head = np.clip(m_head - _soft_poly(SIZE, SIZE, [(66, 460), (208, 455), (208, 575), (66, 575)], feather=3.5), 0, 1)
    if has_waving_arm_right:
        m_head = np.clip(m_head - _soft_poly(SIZE, SIZE, [(512, 445), (660, 445), (660, 575), (512, 575)], feather=3.5), 0, 1)

    m_side_l = _soft_poly(SIZE, SIZE, [(100, 310), (226, 310), (230, 548), (108, 548)], feather=6.0)
    m_side_r = _soft_poly(SIZE, SIZE, [(494, 310), (620, 310), (612, 548), (490, 548)], feather=6.0)

    # Keep torso slightly overlapping behind separated arm pivots so swinging ±25° never shows holes!
    m_torso = _soft_poly(SIZE, SIZE, [(155, 512), (565, 512), (582, 719), (138, 719)], feather=4.0)
    m_torso = np.clip(m_torso - m_arm_l * 0.55 - m_arm_r * 0.55, 0, 1)
    torso_im = _inpaint_neck_cap(_apply_mask(normal_im, m_torso))
    torso_im.save(parts_dir / "torso.png")

    _apply_mask(normal_im, m_arm_l).save(parts_dir / "arm_l.png")
    _apply_mask(normal_im, m_arm_r).save(parts_dir / "arm_r.png")
    _apply_mask(normal_im, m_side_l).save(parts_dir / "side_hair_l.png")
    _apply_mask(normal_im, m_side_r).save(parts_dir / "side_hair_r.png")

    head_im = _apply_mask(normal_im, np.clip(m_head - m_side_l * 0.35 - m_side_r * 0.35, 0, 1))
    head_panic_im = _apply_mask(panic_im, _soft_poly(SIZE, SIZE, [(108, 100), (612, 100), (605, 535), (505, 560), (360, 550), (215, 560), (115, 535)], feather=6.0))
    head_im.save(parts_dir / "head_face.png")
    head_panic_im.save(parts_dir / "head_panic.png")

    if crown_acc_im is not None:
        crown_acc_im.save(parts_dir / "crown_acc.png")
    else:
        Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0)).save(parts_dir / "crown_acc.png")

    rig = {
        "size": SIZE,
        "pivots": {
            "neck": [360, 520],
            "shoulderL": [228, 592],
            "shoulderR": [496, 592],
            "templeL": [196, 326],
            "templeR": [524, 326],
            "crown": [360, 200],
        },
        "face": {
            "eyeL": [0.40, 0.50],
            "eyeR": [0.60, 0.50],
            "mouth": [0.50, 0.61],
            "center": [0.50, 0.50],
        },
        "hasCrownAcc": crown_acc_im is not None,
    }
    (out_dir / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"[OK] Built CLEAN 8-part SD rig at {out_dir / 'rig.json'}")


def synthesize_panic_overlay(normal_im: Image.Image) -> Image.Image:
    im = normal_im.copy().convert("RGBA")
    arr = np.array(im)
    alpha = arr[..., 3]
    yy = np.linspace(0.0, 1.0, SIZE, dtype=np.float32)[:, None]
    gloom = np.clip((0.52 - np.abs(yy - 0.38) * 3.0), 0.0, 0.28)
    m = (alpha > 100) & (yy > 0.22) & (yy < 0.54)
    for ch, factor in ((0, -28.0), (1, -18.0), (2, 16.0)):
        arr[..., ch] = np.where(m, np.clip(arr[..., ch].astype(np.float32) + gloom * factor * 2.2, 0, 255), arr[..., ch]).astype(np.uint8)
    out = Image.fromarray(arr, mode="RGBA")
    d = ImageDraw.Draw(out, "RGBA")
    for cx, cy, rx, ry in ((145, 240, 13, 17), (112, 295, 10, 13), (582, 250, 12, 16)):
        pts = [(cx, cy - ry * 1.4), (cx + rx * 0.9, cy), (cx + rx * 0.7, cy + ry * 0.8), (cx, cy + ry), (cx - rx * 0.7, cy + ry * 0.8), (cx - rx * 0.9, cy)]
        d.polygon(pts, fill=(180, 244, 255, 245), outline=(44, 56, 86, 255), width=3)
    return out


def make_crown_canvas(src_png: Path, cx: int, cy: int, w: int, h: int) -> Image.Image:
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    orn = Image.open(src_png).convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
    canvas.alpha_composite(orn, (cx - w // 2, cy - h // 2))
    return canvas


def main() -> None:
    ag_norm_src = ART / "antigravity_chan_chibi_green_1798187497942.jpg"
    ag_panic_src = ART / "antigravity_chan_panic_sd_1798187495984.jpg"
    cl_norm_src = ART / "claude_code_chan_chibi_1798187831908.jpg"

    # 1. Antigravity-chan SD (clean original colors — ZERO blue face band!)
    ag_n = extract_framed(ag_norm_src)
    ag_p = extract_framed(ag_panic_src)
    split_sd_parts(
        ROOT / "models" / "antigravity-sd",
        ag_n,
        ag_p,
        make_soft_back_hair(ag_n, (142, 152, 236)),
        crown_acc_im=None,
        has_waving_arm_left=True,
    )

    # 2. Codex-chan SD (NATIVE Nano Banana White Dragon Maiden sprite with crystal dragon horns!)
    cx_native_src = ART / "codex_chan_chibi_sprite_1798190546454.jpg"
    if cx_native_src.exists():
        # Top margin smaller because crystal horns already have headroom inside native sprite
        cx_n = extract_framed(cx_native_src, top_margin_frac=0.06, strict_border_key=True)
        cx_p = synthesize_panic_overlay(cx_n)
        split_sd_parts(
            ROOT / "models" / "codex-sd",
            cx_n,
            cx_p,
            make_soft_back_hair(cx_n, (196, 232, 224)),
            crown_acc_im=None,
            has_waving_arm_left=False,
            has_waving_arm_right=True,
        )
    else:
        cx_n = regrade_codex_white_dragon_sd(extract_framed(ag_norm_src))
        cx_p = synthesize_panic_overlay(cx_n)
        horns_path = ROOT / "assets" / "meshy_live2d" / "horns_codex.png"
        horns_acc = make_crown_canvas(horns_path, 360, 198, 250, 126) if horns_path.exists() else None
        split_sd_parts(
            ROOT / "models" / "codex-sd",
            cx_n,
            cx_p,
            make_soft_back_hair(cx_n, (186, 224, 218)),
            crown_acc_im=horns_acc,
            has_waving_arm_left=True,
        )

    # 3. Claude-chan SD (clean warm original milk-tea/terracotta SD art — ZERO hard oval line across bangs!)
    cl_n = extract_framed(cl_norm_src)
    cl_p = synthesize_panic_overlay(cl_n)
    flower_path = ROOT / "assets" / "meshy_live2d" / "flower_claude.png"
    flower_acc = make_crown_canvas(flower_path, 256, 286, 86, 86) if flower_path.exists() else None
    split_sd_parts(
        ROOT / "models" / "claude-sd",
        cl_n,
        cl_p,
        make_soft_back_hair(cl_n, (226, 146, 108)),
        crown_acc_im=flower_acc,
        has_waving_arm_left=True,
    )


if __name__ == "__main__":
    main()
