"""
Build crisp 100% uncropped FULL-BODY + BUST assets for ALL remaining SD, Pixel, Gekkiga,
and Fubuki style variants (zero paid credits, using real high-res local anime/chibi art
and crisp transparent Cubism 4 Fubuki captures):

  - models/antigravity-sd/    (720x1080 fullBody SD from real Nano Banana chibi_tpose!)
  - models/codex-sd/          (720x1080 fullBody SD: real Codex chibi head + emerald/charcoal chibi body)
  - models/claude-sd/         (720x1080 fullBody SD: real Claude chibi head + cream/terracotta chibi body)
  - models/fubuki-sd/         (720x1080 fullBody SD: real Fubuki Live2D head/ears + white/cyan body + wagging fox tail!)
  - models/antigravity-pixel/ (adds full_a.png 90x135 + full_b.png 60x90)
  - models/fubuki-pixel/      (normal.png 90x90 + full.png 90x135 + thumb.png)
  - models/antigravity-gekkiga/ (adds full_normal.png + full_panic.png 720x1080 + updates meta.json)
  - models/fubuki-gekkiga/    (normal.png, panic.png, full_normal.png, full_panic.png, halo.png, meta.json, thumb.png)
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


def _extract_white_bg_fg(src_path: Path, keep_all_large: bool = True, drop_detached_halo: bool = False) -> Image.Image:
    rgb = np.array(Image.open(src_path).convert("RGB"))
    H, W = rgb.shape[:2]
    r, g, b = rgb[..., 0].astype(np.float32), rgb[..., 1].astype(np.float32), rgb[..., 2].astype(np.float32)
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    cand_bg = (r > 236) & (g > 236) & (b > 236) & (sat < 16)
    lbl, _ = ndimage.label(cand_bg)
    border_ids = (
        set(np.unique(lbl[0, :])) | set(np.unique(lbl[-1, :]))
        | set(np.unique(lbl[:, 0])) | set(np.unique(lbl[:, -1]))
    )
    border_ids.discard(0)
    bg = np.isin(lbl, list(border_ids))
    # Only clear enclosed white gaps in LOWER body region (yy > 0.48) so bright hair highlights NEVER punch holes!
    yy = np.linspace(0, 1, H)[:, None]
    pure_gap = (yy > 0.48) & (r > 248) & (g > 248) & (b > 248) & (sat < 6)
    glbl, gnum = ndimage.label(pure_gap)
    if gnum > 0:
        gcnt = np.bincount(glbl.ravel()); gcnt[0] = 0
        bg |= np.isin(glbl, np.where(gcnt >= 160)[0])
    fg = ~bg
    flbl, fnum = ndimage.label(fg)
    if fnum > 1:
        fcnt = np.bincount(flbl.ravel()); fcnt[0] = 0
        main_id = int(fcnt.argmax())
        if drop_detached_halo or not keep_all_large:
            # Remove detached floating halo ring (any component whose ymax < 0.22 * H)!
            keep = np.zeros(fnum + 1, dtype=bool)
            keep[main_id] = True
            if keep_all_large:
                for cid in range(1, fnum + 1):
                    if fcnt[cid] >= 180 and cid != main_id:
                        cys = np.where(flbl == cid)[0]
                        if cys.max() >= int(H * 0.22):
                            keep[cid] = True
            fg = keep[flbl]
        else:
            keep = fcnt >= 180
            keep[0] = False
            keep[main_id] = True
            fg = keep[flbl]
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., :3] = rgb
    alpha_f = ndimage.gaussian_filter(fg.astype(np.float32), sigma=0.5)
    rgba[..., 3] = np.clip(alpha_f * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def _fit_canvas(im: Image.Image, w: int, h: int, top_pad: int = 24, bot_pad: int = 10, max_w_frac: float = 0.90) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    ys, xs = np.where(arr[..., 3] > 24)
    if len(ys) == 0:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    crop = Image.fromarray(arr[ys.min():ys.max()+1, xs.min():xs.max()+1], "RGBA")
    cw, ch = crop.size
    avail_h = max(1, h - top_pad - bot_pad)
    avail_w = max(1, int(w * max_w_frac))
    sc = min(avail_h / ch, avail_w / cw)
    nw, nh = max(1, int(round(cw * sc))), max(1, int(round(ch * sc)))
    res = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(res, ((w - nw) // 2, h - bot_pad - nh))
    return out


def _soft_poly(h: int, w: int, pts: list[tuple[int, int]], feather: float = 4.0) -> np.ndarray:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    if feather > 0:
        m = m.filter(ImageFilter.GaussianBlur(radius=feather))
    return np.array(m, dtype=np.float32) / 255.0


def _apply_mask(im: Image.Image, mask_f: np.ndarray) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    arr[..., 3] = np.clip(arr[..., 3].astype(np.float32) * mask_f, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _synthesize_panic(im: Image.Image) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    h, w = arr.shape[:2]
    alpha = arr[..., 3]
    yy = np.linspace(0, 1, h)[:, None]
    gloom = np.clip(0.35 - np.abs(yy - 0.25) * 2.5, 0.0, 0.26)
    m = (alpha > 90) & (yy > 0.12) & (yy < 0.36)
    for ch, f in ((0, -28.0), (1, -18.0), (2, 18.0)):
        arr[..., ch] = np.where(m, np.clip(arr[..., ch] + gloom * f * 2.2, 0, 255), arr[..., ch]).astype(np.uint8)
    out = Image.fromarray(arr, "RGBA")
    d = ImageDraw.Draw(out, "RGBA")
    for cx, cy, rx, ry in ((int(w * 0.26), int(h * 0.18), 11, 15), (int(w * 0.74), int(h * 0.19), 10, 13)):
        pts = [(cx, cy - ry * 1.4), (cx + rx * 0.9, cy), (cx + rx * 0.7, cy + ry * 0.8), (cx, cy + ry), (cx - rx * 0.7, cy + ry * 0.8), (cx - rx * 0.9, cy)]
        d.polygon(pts, fill=(180, 248, 255, 245), outline=(30, 44, 68, 255), width=2)
    return out


def _recolor_chibi_body(chibi_fg: Image.Image, palette: str) -> Image.Image:
    """Recolor the real Nano Banana full-body chibi jacket/skirt/boots to match each persona!"""
    arr = np.array(chibi_fg.convert("RGBA"))
    H, W = arr.shape[:2]
    r, g, b, a = arr[..., 0].astype(np.float32), arr[..., 1].astype(np.float32), arr[..., 2].astype(np.float32), arr[..., 3]
    vis = a > 20
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    yy = np.linspace(0, 1, H)[:, None]

    # Protect legs/arms warm skin
    is_skin = vis & (r > 208) & ((r - b) > 16) & ((r - g) >= 5) & (yy > 0.45)
    is_cyan = vis & (~is_skin) & (b > r + 22) & (g > r + 14)
    is_dark = vis & (~is_skin) & (~is_cyan) & (lum < 145)
    is_light = vis & (~is_skin) & (~is_cyan) & (lum >= 145) & (yy > 0.42)

    nr, ng, nb = r.copy(), g.copy(), b.copy()
    if palette == "codex":
        # Matte charcoal + emerald-mint piping + crisp white skirt!
        nr = np.where(is_cyan, np.clip(r * 0.25 + 16, 0, 255), nr)
        ng = np.where(is_cyan, np.clip(g * 0.96 + 26, 0, 255), ng)
        nb = np.where(is_cyan, np.clip(b * 0.72 + 12, 0, 255), nb)
        nr = np.where(is_light & (yy < 0.72), np.clip(28 + lum * 0.22, 0, 255), nr)
        ng = np.where(is_light & (yy < 0.72), np.clip(32 + lum * 0.24, 0, 255), ng)
        nb = np.where(is_light & (yy < 0.72), np.clip(36 + lum * 0.24, 0, 255), nb)
    elif palette == "claude":
        # Cozy cream/warm terracotta cardigan + dark espresso skirt & leather loafers!
        nr = np.where(is_cyan, np.clip(218 + (lum - 140) * 0.25, 0, 255), nr)
        ng = np.where(is_cyan, np.clip(112 + (lum - 140) * 0.25, 0, 255), ng)
        nb = np.where(is_cyan, np.clip(64 + (lum - 140) * 0.20, 0, 255), nb)
        nr = np.where(is_dark, np.clip(48 + lum * 0.35, 0, 255), nr)
        ng = np.where(is_dark, np.clip(34 + lum * 0.28, 0, 255), ng)
        nb = np.where(is_dark, np.clip(28 + lum * 0.24, 0, 255), nb)
    elif palette == "fubuki":
        # Crisp white/black sailor jacket + sky-cyan trim + navy pleated skirt!
        nr = np.where(is_cyan, np.clip(r * 0.40 + 28, 0, 255), nr)
        ng = np.where(is_cyan, np.clip(g * 1.00 + 20, 0, 255), ng)
        nb = np.where(is_cyan, np.clip(b * 1.06 + 24, 0, 255), nb)

    arr[..., 0] = np.clip(nr, 0, 255).astype(np.uint8)
    arr[..., 1] = np.clip(ng, 0, 255).astype(np.uint8)
    arr[..., 2] = np.clip(nb, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _split_fullbody_tpose_sd(
    out_dir: Path,
    full_im: Image.Image,
    head_override: Image.Image | None,
    tail_im: Image.Image | None,
    neck_y: int,
    sh_l: tuple[int, int],
    sh_r: tuple[int, int],
    arm_l_poly: list[tuple[int, int]],
    arm_r_poly: list[tuple[int, int]],
    rest_arm_l: float,
    rest_arm_r: float,
    face_meta: dict,
    bust_zoom: float = 1.68,
    bust_focus_y: float = 0.45,
) -> None:
    """Split a 720x1080 full-body standing chibi into clean articulated SD parts with ZERO ghosting!"""
    W, H = 720, 1080
    parts_dir = out_dir / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    full_im.save(out_dir / "normal.png")
    panic_im = _synthesize_panic(full_im)
    panic_im.save(out_dir / "panic.png")

    m_arm_l = _soft_poly(H, W, arm_l_poly, feather=2.5)
    m_arm_r = _soft_poly(H, W, arm_r_poly, feather=2.5)

    # Clean torso/legs/shoes with BOTH arms completely subtracted!
    m_arm_sub = ndimage.gaussian_filter(
        ndimage.binary_dilation((m_arm_l + m_arm_r) > 0.15, iterations=3).astype(np.float32),
        sigma=0.7,
    )
    m_torso = _soft_poly(H, W, [(160, neck_y - 16), (560, neck_y - 16), (590, 1080), (130, 1080)], feather=3.0)
    m_torso = np.clip(m_torso * (1.0 - m_arm_sub), 0, 1)
    torso_base = _apply_mask(full_im, m_torso)
    cap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(cap, "RGBA").rounded_rectangle([326, neck_y - 26, 394, neck_y + 22], radius=16, fill=(249, 224, 214, 255))
    cap.alpha_composite(torso_base)
    cap.save(parts_dir / "torso.png")

    _apply_mask(full_im, m_arm_l).save(parts_dir / "arm_l.png")
    _apply_mask(full_im, m_arm_r).save(parts_dir / "arm_r.png")

    # Head layer (only subtract arm pixels BELOW chin y >= 546 so cheeks NEVER get notched!)
    arm_sub_head = m_arm_sub.copy()
    arm_sub_head[:546, :] = 0.0
    if head_override is not None:
        head_im = head_override
        head_panic_im = _synthesize_panic(head_override)
    else:
        m_head = _soft_poly(H, W, [(90, 10), (630, 10), (630, neck_y + 26), (500, neck_y + 38), (360, neck_y + 28), (220, neck_y + 38), (90, neck_y + 26)], feather=5.0)
        m_head = np.clip(m_head * (1.0 - arm_sub_head), 0, 1)
        head_im = _apply_mask(full_im, m_head)
        head_panic_im = _apply_mask(panic_im, m_head)
    head_im.save(parts_dir / "head_face.png")
    head_panic_im.save(parts_dir / "head_panic.png")

    # Back hair depth & side hair sway layers (also arm-free!)
    m_back = _soft_poly(H, W, [(105, 160), (615, 160), (620, neck_y + 20), (100, neck_y + 20)], feather=8.0)
    m_back = np.clip(m_back * (1.0 - arm_sub_head), 0, 1)
    bh = _apply_mask(head_im, m_back)
    bha = np.array(bh)
    bv = bha[..., 3] > 15
    for ch in range(3):
        bha[..., ch] = np.where(bv, np.clip(bha[..., ch].astype(np.float32) * 0.78 + 30, 0, 255), bha[..., ch]).astype(np.uint8)
    Image.fromarray(bha, "RGBA").save(parts_dir / "back_hair.png")

    m_sl = np.clip(_soft_poly(H, W, [(95, 240), (242, 240), (246, neck_y + 12), (100, neck_y + 12)], feather=6.0) * (1.0 - arm_sub_head), 0, 1)
    m_sr = np.clip(_soft_poly(H, W, [(478, 240), (625, 240), (620, neck_y + 12), (474, neck_y + 12)], feather=6.0) * (1.0 - arm_sub_head), 0, 1)
    _apply_mask(head_im, m_sl).save(parts_dir / "side_hair_l.png")
    _apply_mask(head_im, m_sr).save(parts_dir / "side_hair_r.png")
    Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(parts_dir / "crown_acc.png")

    has_tail = tail_im is not None
    if tail_im is not None:
        tail_im.save(parts_dir / "tail.png")

    # Update crisp full-portrait composite preview normal.png + thumb.png!
    comp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if tail_im is not None:
        comp.alpha_composite(tail_im)
    comp.alpha_composite(cap)
    comp.alpha_composite(_apply_mask(full_im, m_arm_l).rotate(int(np.rad2deg(-rest_arm_l)), center=sh_l, resample=Image.Resampling.BICUBIC))
    comp.alpha_composite(_apply_mask(full_im, m_arm_r).rotate(int(np.rad2deg(-rest_arm_r)), center=sh_r, resample=Image.Resampling.BICUBIC))
    comp.alpha_composite(head_im)
    comp.save(out_dir / "normal.png")

    th_bg = Image.new("RGBA", (220, 220), (20, 24, 38, 255))
    h_crop = head_im.crop((110, 40, 610, neck_y + 80))
    h_crop.thumbnail((200, 200), Image.Resampling.LANCZOS)
    th_bg.alpha_composite(h_crop, ((220 - h_crop.width) // 2, 14))
    th_bg.save(out_dir / "thumb.png")

    rig = {
        "width": W,
        "height": H,
        "fullBody": True,
        "bustZoom": bust_zoom,
        "bustFocusY": bust_focus_y,
        "hasTail": has_tail,
        "hasHagoromo": False,
        "hasCrownAcc": False,
        "restArmL": rest_arm_l,
        "restArmR": rest_arm_r,
        "pivots": {
            "neck": [360, neck_y],
            "shoulderL": list(sh_l),
            "shoulderR": list(sh_r),
            "templeL": [220, int(neck_y * 0.62)],
            "templeR": [500, int(neck_y * 0.62)],
            "crown": [360, 130],
            "tail": [360, 740],
        },
        "face": face_meta,
    }
    (out_dir / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"[OK] Built 720x1080 full-body SD rig: {out_dir}")


def build_all_sd() -> None:
    chibi_src = ART / "antigravity_chan_chibi_tpose_1798192949038.jpg"
    # Connected-component halo removal keeps 100% of hair crown & forehead highlight intact!
    ag_raw = _extract_white_bg_fg(chibi_src, keep_all_large=True, drop_detached_halo=True)
    ag_full = _fit_canvas(ag_raw, 720, 1080, top_pad=112, bot_pad=16, max_w_frac=0.94)

    arr = np.array(ag_full)
    ys, xs = np.where(arr[..., 3] > 30)
    top_y, bot_y = int(ys.min()), int(ys.max())
    print(f"[INFO] ag_full chibi span: y={top_y}..{bot_y}")
    _split_fullbody_tpose_sd(
        MODELS / "antigravity-sd",
        ag_full,
        head_override=None,
        tail_im=None,
        neck_y=528,
        sh_l=(268, 560),
        sh_r=(452, 560),
        arm_l_poly=[(64, 515), (272, 515), (272, 650), (64, 650)],
        arm_r_poly=[(448, 515), (656, 515), (656, 650), (448, 650)],
        rest_arm_l=-0.92,
        rest_arm_r=0.92,
        face_meta={"eyeL": [0.42, 0.36], "eyeR": [0.58, 0.36], "mouth": [0.50, 0.43], "center": [0.50, 0.36], "eyeRadius": 0.04, "mouthRadius": 0.035, "faceRadius": 0.14},
        bust_zoom=1.55,
        bust_focus_y=0.45,
    )

    def _mount_sister(name: str, bust_png: Path, palette: str, tail_path: Path | None = None, head_scale: float = 0.62, seat_y: int = 542):
        recol = _recolor_chibi_body(ag_raw, palette)
        body_full = _fit_canvas(recol, 720, 1080, top_pad=112, bot_pad=16, max_w_frac=0.94)
        b_arr = np.array(body_full)
        # Strip Antigravity's head + purple lower hair tips beside collar (keep collar & T-pose arms!)
        b_arr[:548, :, 3] = 0
        for yy_i in range(548, 586):
            b_arr[yy_i, :258, 3] = 0
            b_arr[yy_i, 462:, 3] = 0
        body_only = Image.fromarray(b_arr, "RGBA")

        hb = Image.open(bust_png).convert("RGBA")
        hba = np.array(hb)
        hh, hw = hba.shape[:2]
        yy_h = np.arange(hh)[:, None]
        xx_h = np.arange(hw)[None, :]
        if name == "codex-sd":
            # Strip waving right hand & dark jacket torso (keep full chin & white side hair locks!)
            kill = ((xx_h >= 500) & (yy_h >= 385)) | ((yy_h >= 492) & (xx_h >= 245) & (xx_h <= 490))
            fade = np.clip((522.0 - yy_h) / 14.0, 0.0, 1.0)
            hba[..., 3] = np.where(kill, 0, np.clip(hba[..., 3] * fade, 0, 255)).astype(np.uint8)
        elif name == "claude-sd":
            # Strip waving left hand & cardigan torso (keep full smiling mouth, chin & bangs!)
            kill = ((xx_h <= 220) & (yy_h >= 435)) | (yy_h >= 506)
            fade = np.clip((524.0 - yy_h) / 14.0, 0.0, 1.0)
            hba[..., 3] = np.where(kill, 0, np.clip(hba[..., 3] * fade, 0, 255)).astype(np.uint8)
        elif name == "fubuki-sd":
            # Keep full Fubuki mouth, chin, black choker & white side locks (cut strictly below choker y>=296!)
            kill = (yy_h >= 296) | (((xx_h < 95) | (xx_h > 265)) & (yy_h >= 266))
            fade = np.clip((298.0 - yy_h) / 14.0, 0.0, 1.0)
            hba[..., 3] = np.where(kill, 0, np.clip(hba[..., 3] * fade, 0, 255)).astype(np.uint8)

        hys, hxs = np.where(hba[..., 3] > 28)
        h_crop = Image.fromarray(hba[hys.min():hys.max()+1, hxs.min():hxs.max()+1], "RGBA")
        tw = int(round(720 * head_scale))
        th = int(round(h_crop.height * (tw / h_crop.width)))
        h_res = h_crop.resize((tw, th), Image.Resampling.LANCZOS)

        head_canvas = Image.new("RGBA", (720, 1080), (0, 0, 0, 0))
        hx = (720 - tw) // 2
        hy = max(24, seat_y - th)
        head_canvas.alpha_composite(h_res, (hx, hy))

        tail_canvas = None
        if tail_path and tail_path.exists():
            t_raw = Image.open(tail_path).convert("RGBA")
            t_raw = t_raw.resize((250, 290), Image.Resampling.LANCZOS)
            tail_canvas = Image.new("RGBA", (720, 1080), (0, 0, 0, 0))
            tail_canvas.alpha_composite(t_raw, (375, 580))

        _split_fullbody_tpose_sd(
            MODELS / name,
            body_only,
            head_override=head_canvas,
            tail_im=tail_canvas,
            neck_y=548,
            sh_l=(268, 560),
            sh_r=(452, 560),
            arm_l_poly=[(64, 515), (272, 515), (272, 650), (64, 650)],
            arm_r_poly=[(448, 515), (656, 515), (656, 650), (448, 650)],
            rest_arm_l=-0.92,
            rest_arm_r=0.92,
            face_meta={"eyeL": [0.42, 0.35], "eyeR": [0.58, 0.35], "mouth": [0.50, 0.43], "center": [0.50, 0.36], "eyeRadius": 0.04, "mouthRadius": 0.035, "faceRadius": 0.14},
            bust_zoom=1.55,
            bust_focus_y=0.45,
        )

    codex_head_src = SCRATCH / "codex_sd_head_orig.png"
    claude_head_src = SCRATCH / "claude_sd_head_orig.png"
    _mount_sister("codex-sd", codex_head_src, "codex", head_scale=0.62, seat_y=574)
    _mount_sister("claude-sd", claude_head_src, "claude", head_scale=0.62, seat_y=576)

    fbk_bust_path = SCRATCH / "fubuki_bust_trans.png"
    if fbk_bust_path.exists():
        _mount_sister(
            "fubuki-sd",
            fbk_bust_path,
            "fubuki",
            tail_path=MODELS / "fubuki-live2d" / "tail_fubuki.png",
            head_scale=0.56,
            seat_y=582,
        )


def _to_pixel_grid(fg_im: Image.Image, gw: int, gh: int, colors: int = 28, outline_rgb=(22, 26, 54)) -> Image.Image:
    arr = np.array(fg_im.convert("RGBA"))
    ys, xs = np.where(arr[..., 3] > 32)
    crop = Image.fromarray(arr[ys.min():ys.max()+1, xs.min():xs.max()+1], "RGBA")
    cw, ch = crop.size
    sc = min((gh - 6) / max(1, ch), (gw - 6) / max(1, cw))
    nw, nh = max(1, int(round(cw * sc))), max(1, int(round(ch * sc)))
    sm = crop.resize((nw, nh), Image.Resampling.NEAREST)
    sa = np.array(sm)
    vis = sa[..., 3] > 128

    q = Image.fromarray(sa[..., :3], "RGB").quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    qa = np.array(q)

    out_s = np.zeros((nh, nw, 4), dtype=np.uint8)
    out_s[vis, :3] = qa[vis]
    out_s[vis, 3] = 255

    # Guarantee >=2-dot top/bottom clearance even after 1-dot outline dilation!
    canvas = np.zeros((gh, gw, 4), dtype=np.uint8)
    px = (gw - nw) // 2
    py = gh - 3 - nh
    canvas[py:py+nh, px:px+nw] = out_s

    mask = canvas[..., 3] > 128
    dil = ndimage.binary_dilation(mask)
    ring = dil & (~mask)
    canvas[ring, :3] = outline_rgb
    canvas[ring, 3] = 255
    return Image.fromarray(canvas, "RGBA")


def build_all_pixels() -> None:
    # Use relaxed A-pose antigravity-sd/normal.png + live halo.png so full-body pixel isn't stiff T-pose!
    ag_sd_norm = Image.open(MODELS / "antigravity-sd" / "normal.png").convert("RGBA")
    halo_p = ROOT / "assets" / "meshy_live2d" / "halo.png"
    if halo_p.exists():
        halo_im = Image.open(halo_p).convert("RGBA").resize((240, 62), Image.Resampling.LANCZOS)
        ag_sd_norm.alpha_composite(halo_im, ((720 - 240) // 2, 108))
    px_dir = MODELS / "antigravity-pixel"
    px_dir.mkdir(parents=True, exist_ok=True)
    _to_pixel_grid(ag_sd_norm, 90, 135, colors=30).save(px_dir / "full_a.png")
    _to_pixel_grid(ag_sd_norm, 60, 90, colors=22).save(px_dir / "full_b.png")
    print("[OK] Built antigravity-pixel full_a.png (90x135) + full_b.png (60x90) in natural A-pose")

    fbk_bust_path = SCRATCH / "fubuki_bust_trans.png"
    fbk_sd_norm = MODELS / "fubuki-sd" / "normal.png"
    if fbk_bust_path.exists() and fbk_sd_norm.exists():
        fp_dir = MODELS / "fubuki-pixel"
        fp_dir.mkdir(parents=True, exist_ok=True)
        fb_im = Image.open(fbk_bust_path).convert("RGBA")
        ff_im = Image.open(fbk_sd_norm).convert("RGBA")
        p90 = _to_pixel_grid(fb_im, 90, 90, colors=28)
        p90.save(fp_dir / "normal.png")
        _to_pixel_grid(ff_im, 90, 135, colors=28).save(fp_dir / "full.png")
        th = Image.new("RGBA", (220, 220), (20, 24, 38, 255))
        th.alpha_composite(p90.resize((200, 200), Image.Resampling.NEAREST), (10, 10))
        th.save(fp_dir / "thumb.png")
        print("[OK] Built fubuki-pixel (90x90 bust + 90x135 full + thumb)")


def _to_pure_gekkiga(fg_im: Image.Image, target_w: int, target_h: int, top_pad: int = 26, bot_pad: int = 12, panic: bool = False) -> Image.Image:
    sys.path.insert(0, str(ROOT / "tools"))
    import build_gekkiga_assets as bg

    fitted = _fit_canvas(fg_im, target_w, target_h, top_pad=top_pad, bot_pad=bot_pad, max_w_frac=0.92)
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
    """Rotate stiff 90-deg T-pose arms on tpose_ref down into a relaxed natural standing A-pose."""
    arr = np.array(fg_im.convert("RGBA"))
    H, W = arr.shape[:2]
    # Arm zones strictly outside torso jacket (x < 405, x > 619, y in 248..385)
    m_l = np.zeros((H, W), dtype=np.uint8)
    m_l[248:385, :408] = 255
    m_r = np.zeros((H, W), dtype=np.uint8)
    m_r[248:385, 616:] = 255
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


def build_all_gekkiga() -> None:
    ref_path = ART / "antigravity_chan_tpose_ref_1798190805329.jpg"
    # Connected-component halo removal keeps 100% of skull/hair crown intact!
    ag_ref_raw = _extract_white_bg_fg(ref_path, keep_all_large=True, drop_detached_halo=True)
    ag_ref_fg = _lower_tpose_arms(ag_ref_raw)
    ag_g_dir = MODELS / "antigravity-gekkiga"
    _to_pure_gekkiga(ag_ref_fg, 720, 1080, top_pad=110, bot_pad=16, panic=False).save(ag_g_dir / "full_normal.png")
    _to_pure_gekkiga(ag_ref_fg, 720, 1080, top_pad=110, bot_pad=16, panic=True).save(ag_g_dir / "full_panic.png")
    meta_p = ag_g_dir / "meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    meta["full"] = {
        "normal": {"faceCenter": [0.50, 0.22], "eyeL": [0.46, 0.22], "eyeR": [0.54, 0.22], "mouth": [0.50, 0.25], "hairL": [0.38, 0.22], "hairR": [0.62, 0.22], "haloOffsetY": -224, "haloWidth": 116, "haloHeight": 32},
        "panic":  {"faceCenter": [0.50, 0.22], "eyeL": [0.46, 0.22], "eyeR": [0.54, 0.22], "mouth": [0.50, 0.25], "hairL": [0.38, 0.22], "hairR": [0.62, 0.22], "haloOffsetY": -224, "haloWidth": 116, "haloHeight": 32},
    }
    meta_p.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("[OK] Built antigravity-gekkiga full_normal.png + full_panic.png (720x1080)")

    fbk_bust_path = SCRATCH / "fubuki_bust_trans.png"
    fbk_sd_norm = MODELS / "fubuki-sd" / "normal.png"
    if fbk_bust_path.exists() and fbk_sd_norm.exists():
        fg_dir = MODELS / "fubuki-gekkiga"
        fg_dir.mkdir(parents=True, exist_ok=True)
        fb_im = Image.open(fbk_bust_path).convert("RGBA")
        ff_im = Image.open(fbk_sd_norm).convert("RGBA")
        bn = _to_pure_gekkiga(fb_im, 720, 720, top_pad=36, bot_pad=0, panic=False)
        bp = _to_pure_gekkiga(fb_im, 720, 720, top_pad=36, bot_pad=0, panic=True)
        bn.save(fg_dir / "normal.png")
        bp.save(fg_dir / "panic.png")
        _to_pure_gekkiga(ff_im, 720, 1080, top_pad=42, bot_pad=16, panic=False).save(fg_dir / "full_normal.png")
        _to_pure_gekkiga(ff_im, 720, 1080, top_pad=42, bot_pad=16, panic=True).save(fg_dir / "full_panic.png")
        fb_meta = {
            "size": 720,
            "normal": {"faceCenter": [0.50, 0.56], "eyeL": [0.43, 0.55], "eyeR": [0.57, 0.55], "mouth": [0.50, 0.67], "hairL": [0.28, 0.56], "hairR": [0.72, 0.56], "haloOffsetY": -132},
            "panic":  {"faceCenter": [0.50, 0.56], "eyeL": [0.43, 0.55], "eyeR": [0.57, 0.55], "mouth": [0.50, 0.67], "hairL": [0.28, 0.56], "hairR": [0.72, 0.56], "haloOffsetY": -132},
            "full": {
                "normal": {"faceCenter": [0.50, 0.28], "eyeL": [0.43, 0.28], "eyeR": [0.57, 0.28], "mouth": [0.50, 0.34], "hairL": [0.30, 0.28], "hairR": [0.70, 0.28], "haloOffsetY": -224},
                "panic":  {"faceCenter": [0.50, 0.28], "eyeL": [0.43, 0.28], "eyeR": [0.57, 0.28], "mouth": [0.50, 0.34], "hairL": [0.30, 0.28], "hairR": [0.70, 0.28], "haloOffsetY": -224},
            },
        }
        (fg_dir / "meta.json").write_text(json.dumps(fb_meta, indent=2), encoding="utf-8")
        th = Image.new("RGBA", (220, 220), (242, 240, 234, 255))
        bns = bn.resize((210, 210), Image.Resampling.LANCZOS)
        th.alpha_composite(bns, (5, 10))
        th.save(fg_dir / "thumb.png")
        print("[OK] Built fubuki-gekkiga (bust + full + meta + thumb)")


def main() -> None:
    build_all_sd()
    build_all_pixels()
    build_all_gekkiga()


if __name__ == "__main__":
    main()
