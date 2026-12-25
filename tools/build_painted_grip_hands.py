"""
Extract the studio-painted cute foreshortened moe gripping hands ("손만") from
`vtuber_taskbar_gripping_hands_v3_1798213711860.jpg` with ultra-clean matting
(zero white halo above the horizontal ledge, zero slate-navy fringe below it),
apply subtle per-character skin-tone matching, and write `grip_hands.png` (360x110,
ledge_y = 68) for all 9 2D / Live2D models:
  - models/antigravity-a/parts/grip_hands.png
  - models/antigravity-b/parts/grip_hands.png
  - models/codex-a/parts/grip_hands.png
  - models/codex-b/parts/grip_hands.png
  - models/claude-a/parts/grip_hands.png
  - models/claude-b/parts/grip_hands.png
  - models/hisui-tenya/parts/grip_hands.png
  - models/fubuki-live2d/grip_hands.png
  - models/fubuki-kurokami-live2d/grip_hands.png
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
ART = Path(r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e")
SCR = ART / "scratch"
MODELS = ROOT / "models"
SRC = ART / "vtuber_taskbar_gripping_hands_v3_1798213711860.jpg"

OUT_W = 360
OUT_H = 110
LEDGE_Y = 68

TARGETS = [
    ("antigravity-a", MODELS / "antigravity-a" / "parts" / "grip_hands.png", (253, 236, 229)),
    ("antigravity-b", MODELS / "antigravity-b" / "parts" / "grip_hands.png", (253, 237, 233)),
    ("codex-a", MODELS / "codex-a" / "parts" / "grip_hands.png", (252, 235, 228)),
    ("codex-b", MODELS / "codex-b" / "parts" / "grip_hands.png", (252, 233, 220)),
    ("claude-a", MODELS / "claude-a" / "parts" / "grip_hands.png", (253, 233, 217)),
    ("claude-b", MODELS / "claude-b" / "parts" / "grip_hands.png", (252, 233, 218)),
    ("hisui-tenya", MODELS / "hisui-tenya" / "parts" / "grip_hands.png", (251, 234, 228)),
    ("fubuki-live2d", MODELS / "fubuki-live2d" / "grip_hands.png", (252, 236, 228)),
    ("fubuki-kurokami-live2d", MODELS / "fubuki-kurokami-live2d" / "grip_hands.png", (250, 234, 228)),
]


def extract_clean_hands(src_path: Path) -> tuple[Image.Image, Image.Image, int, int]:
    """Return (left_hand_rgba, right_hand_rgba, bar_offset_l, bar_offset_r) where bar_offset is y_bar within each crop."""
    rgb = np.array(Image.open(src_path).convert("RGB"))
    H, W = rgb.shape[:2]
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)

    # 1. Detect exact horizontal slate-navy bar top edge from the far left/right clean margin columns
    margin_cols = np.concatenate([rgb[:, :int(W * 0.12), :], rgb[:, int(W * 0.88):, :]], axis=1)
    row_lum = margin_cols.mean(axis=(1, 2))
    # Transition row where luminance drops from ~255 down to ~35
    dark_rows = np.where(row_lum < 120)[0]
    y_bar = int(dark_rows[0])
    # Measure exact pure background colors right above and below y_bar
    bg_above = np.median(margin_cols[max(0, y_bar - 30):max(1, y_bar - 5), :, :].reshape(-1, 3), axis=0)
    bg_below = np.median(margin_cols[min(H - 5, y_bar + 10):min(H, y_bar + 40), :, :].reshape(-1, 3), axis=0)
    print(f"Detected bar edge y_bar={y_bar} ({W}x{H}), bg_above={bg_above.round(1)}, bg_below={bg_below.round(1)}")

    # 2. Separate hand pixels cleanly using BORDER-CONNECTED flood-fill (ZERO speckles inside pale ivory skin!)
    d_above = np.linalg.norm(rgb.astype(np.float32) - bg_above[None, None, :], axis=2)
    d_below = np.linalg.norm(rgb.astype(np.float32) - bg_below[None, None, :], axis=2)

    yy = np.arange(H)[:, None]
    is_above = yy < y_bar

    # Above y_bar: true background is pure-white pixels CONNECTED to the top/side image borders!
    # Interior bright ivory skin highlights are surrounded by warm-brown lineart so flood-fill NEVER touches them!
    white_cand = is_above & (r >= 246) & (g >= 244) & (b >= 242) & (d_above <= 16.0)
    w_lbl, _ = ndimage.label(white_cand)
    top_border_ids = set(np.unique(w_lbl[0, :])) | set(np.unique(w_lbl[:y_bar, 0])) | set(np.unique(w_lbl[:y_bar, -1]))
    top_border_ids.discard(0)
    outer_white_bg = np.isin(w_lbl, list(top_border_ids))
    # 1px feather transition ONLY right along the outer boundary contacting outer_white_bg
    outer_white_rim = is_above & (~outer_white_bg) & ndimage.binary_dilation(outer_white_bg, iterations=1)
    a_above = np.where(outer_white_bg, 0.0, 1.0)
    # Soften only dark outline pixels bordering pure white (never brighten/punch holes inside ivory skin!)
    a_above = np.where(outer_white_rim, np.clip((d_above - 4.0) / 14.0, 0.0, 1.0), a_above)

    # Below y_bar: solid dark slate bar (#1E2638) has B > R; hands & warm brown lineart have R >= B or high distance!
    a_below_dist = np.clip((d_below - 8.0) / 22.0, 0.0, 1.0)
    a_below_warm = np.clip(((r - b) - 2.0) / 12.0, 0.0, 1.0)
    a_below = np.maximum(a_below_dist, a_below_warm)
    bar_cand = (~is_above) & (d_below <= 14.0) & ((r - b) <= 2.0)
    b_lbl, _ = ndimage.label(bar_cand)
    bot_border_ids = set(np.unique(b_lbl[-1, :])) | set(np.unique(b_lbl[y_bar:, 0])) | set(np.unique(b_lbl[y_bar:, -1]))
    bot_border_ids.discard(0)
    outer_bar_bg = np.isin(b_lbl, list(bot_border_ids))
    a_below = np.where(outer_bar_bg, 0.0, np.where(ndimage.binary_dilation(outer_bar_bg, iterations=1), a_below, 1.0))

    # Suppress flat horizontal bar seam right along y_bar outside the two hands
    seam = np.abs(yy - y_bar) <= 1
    in_hand_x = (r - b) > 5.0
    a_raw = np.where(is_above, a_above, a_below)
    fg_seed = (a_raw > 0.35) & (~seam | in_hand_x)
    fg_seed = ndimage.binary_fill_holes(fg_seed)
    lbl, _ = ndimage.label(fg_seed)
    cnt = np.bincount(lbl.ravel())
    cnt[0] = 0
    top2 = np.argsort(cnt)[-2:]
    two_hands = np.isin(lbl, top2)
    # Fill ANY remaining 1px pinholes completely inside each hand component!
    two_hands = ndimage.binary_fill_holes(two_hands)
    near_hand = ndimage.binary_dilation(two_hands, iterations=2)
    alpha = np.where(two_hands, 1.0, np.where(near_hand, a_raw, 0.0))
    alpha = np.where(seam & (~ndimage.binary_dilation(two_hands & (~seam), iterations=1)), 0.0, alpha)
    alpha = np.where(alpha < 0.06, 0.0, alpha)

    # 3. Clean outer-rim decontamination (ONLY on semi-transparent border pixels — NEVER touch opaque interior skin!)
    rgb_f = rgb.astype(np.float32)
    bg_map = np.where(is_above[..., None], bg_above[None, None, :], bg_below[None, None, :])
    safe_a = np.maximum(alpha, 0.30)[..., None]
    edge = (alpha > 0.06) & (alpha < 0.94)
    decont = np.clip((rgb_f - bg_map * (1.0 - alpha[..., None])) / safe_a, 0.0, 255.0)
    inner = alpha >= 0.95
    _, idxs = ndimage.distance_transform_edt(~inner, return_indices=True)
    nearest_rgb = rgb_f[idxs[0], idxs[1]]
    out_rgb = np.where(edge[..., None], 0.45 * decont + 0.55 * nearest_rgb, rgb_f)

    # Clamp white fringe on outermost top outline pixels only
    lum = 0.299 * out_rgb[..., 0] + 0.587 * out_rgb[..., 1] + 0.114 * out_rgb[..., 2]
    halo = is_above & edge & (lum > 220)
    out_rgb[halo] = nearest_rgb[halo]

    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)

    # Split left & right components and crop tightly with 4px pad
    crops = []
    bars = []
    for cid in sorted(top2, key=lambda k: float(np.where(lbl == k)[1].mean())):
        ys, xs = np.where(lbl == cid)
        # Include 2px AA border
        y0 = max(0, int(ys.min()) - 2)
        y1 = min(H, int(ys.max()) + 3)
        x0 = max(0, int(xs.min()) - 2)
        x1 = min(W, int(xs.max()) + 3)
        sub = rgba[y0:y1, x0:x1].copy()
        # Keep only pixels belonging to this half (zero cross-bleed)
        mid_x = W // 2
        if x0 < mid_x < x1:
            if float(xs.mean()) < mid_x:
                sub[:, mid_x - x0:, 3] = 0
            else:
                sub[:, :mid_x - x0, 3] = 0
        # Ensure clean single-pixel straight trim? No, keep natural rounded fingertips!
        crops.append(Image.fromarray(sub, "RGBA"))
        bars.append(y_bar - y0)
        print(f"Hand crop: {sub.shape[1]}x{sub.shape[0]}, bar_y={y_bar - y0} (ratio w/h={sub.shape[1]/sub.shape[0]:.2f})")

    return crops[0], crops[1], bars[0], bars[1]


def tint_hand(im: Image.Image, target_skin: tuple[int, int, int]) -> Image.Image:
    """Apply subtle warm/cool multiplier shift so painted hands match each character's exact face skin tone."""
    arr = np.array(im.convert("RGBA")).astype(np.float32)
    a = arr[..., 3]
    # Measure base skin median inside bright non-lineart pixels of the hand
    skin_px = (a > 220) & (arr[..., 0] > 210) & (arr[..., 1] > 180)
    if skin_px.any():
        cur_med = np.median(arr[..., :3][skin_px], axis=0)
        # Gentle 65% strength shift toward target skin tone so rosy blush & brown lineart stay rich!
        ratio = np.clip(np.array(target_skin, dtype=np.float32) / np.maximum(cur_med, 1.0), 0.88, 1.10)
        mul = 1.0 + (ratio - 1.0) * 0.65
        arr[..., :3] = np.clip(arr[..., :3] * mul[None, None, :], 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def compose_grip_sheet(
    left_im: Image.Image,
    right_im: Image.Image,
    bar_l: int,
    bar_r: int,
    skin_rgb: tuple[int, int, int],
    target_w: int = 38,
    cx_offset: int = 50,
) -> Image.Image:
    canvas = Image.new("RGBA", (OUT_W, OUT_H), (0, 0, 0, 0))
    for side_im, bar_y, cx in ((tint_hand(left_im, skin_rgb), bar_l, 180 - cx_offset), (tint_hand(right_im, skin_rgb), bar_r, 180 + cx_offset)):
        sc = target_w / side_im.width
        nw = max(1, int(round(side_im.width * sc)))
        nh = max(1, int(round(side_im.height * sc)))
        res = side_im.resize((nw, nh), Image.Resampling.LANCZOS)
        bar_scaled = int(round(bar_y * sc))
        px = int(round(cx - nw / 2))
        py = LEDGE_Y - bar_scaled

        # Soft subtle contact shadow directly beneath the fingertips below LEDGE_Y
        sh = Image.new("RGBA", (OUT_W, OUT_H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh, "RGBA")
        overhang = max(6, nh - bar_scaled)
        sd.ellipse([px + 2, LEDGE_Y, px + nw - 2, LEDGE_Y + overhang + 5], fill=(8, 12, 22, 82))
        sh = sh.filter(ImageFilter.GaussianBlur(radius=2.5))
        # Mask shadow strictly BELOW LEDGE_Y so top white edge stays spotless!
        sh_arr = np.array(sh)
        sh_arr[:LEDGE_Y, :, 3] = 0
        canvas.alpha_composite(Image.fromarray(sh_arr, "RGBA"))

        canvas.alpha_composite(res, (px, py))
    return canvas


def build_verification_sheet(left_im: Image.Image, right_im: Image.Image, bar_l: int, bar_r: int) -> None:
    """Visual Gate A: 1:1 & 3x zoom eye_peek composites on dark taskbar + settled bust_lean check."""
    checks = [
        ("antigravity-b", "sd"),
        ("antigravity-a", "sd"),
        ("codex-a", "sd"),
        ("claude-a", "sd"),
        ("hisui-tenya", "sd"),
        ("fubuki-live2d", "live2d"),
    ]
    cw, ch = 360, 200
    sheet = Image.new("RGB", (cw * 3, ch * 2 + 230), (14, 18, 28))
    d = ImageDraw.Draw(sheet)

    for idx, (cid, kind) in enumerate(checks):
        col = idx % 3
        row = idx // 3
        ox, oy = col * cw, row * ch
        bg = Image.new("RGBA", (cw, ch), (34, 42, 54, 255))
        ledge_y = 148
        # Draw subtle dark taskbar strip
        bd = ImageDraw.Draw(bg, "RGBA")
        bd.rectangle([0, ledge_y, cw, ch], fill=(18, 22, 30, 255))
        bd.line([(0, ledge_y), (cw, ledge_y)], fill=(66, 76, 94, 255), width=1)

        if kind == "sd":
            p_dir = MODELS / cid / "parts"
            rig = json.loads((MODELS / cid / "rig.json").read_text(encoding="utf-8"))
            # Composite full face stack at 360x540
            full = Image.new("RGBA", (360, 540), (0, 0, 0, 0))
            for fn in ("back_hair.png", "torso.png", "eye_whites.png", "iris_l.png", "iris_r.png", "head_face.png", "side_hair_l.png", "side_hair_r.png", "crown_acc.png", "halo_own.png"):
                fp = p_dir / fn
                if fp.exists():
                    ly = Image.open(fp).convert("RGBA").resize((360, 540), Image.Resampling.LANCZOS)
                    full.alpha_composite(ly)
            eye_y = (rig.get("face", {}).get("eyeL", [0.46, 0.17])[1]) * 540.0
            crop_bot = int(round(eye_y + 28))
            crop_top = max(0, crop_bot - ledge_y)
            vis = full.crop((0, crop_top, 360, crop_bot))
            bg.alpha_composite(vis, (0, ledge_y - vis.height))
            gp = Image.open(p_dir / "grip_hands.png").convert("RGBA")
            bg.alpha_composite(gp, (0, ledge_y - LEDGE_Y))
        else:
            # Preview raw grip hands alone on simulated taskbar for Fubuki
            gp = Image.open(MODELS / cid / "grip_hands.png").convert("RGBA")
            bg.alpha_composite(gp, (0, ledge_y - LEDGE_Y))
            bd.text((120, 74), "Fubuki Live2D grip only", fill=(200, 220, 240, 255))

        sheet.paste(bg.convert("RGB"), (ox, oy))
        d.text((ox + 10, oy + 8), f"{cid} (1:1 eye_peek)", fill=(110, 250, 195))

    # Bottom row: 3x zoomed close-up of antigravity-b (exact model from user screenshot!) + raw isolated hands
    agb_crop = sheet.crop((90, 86, 270, 176)).resize((540, 220), Image.Resampling.LANCZOS)
    sheet.paste(agb_crop, (0, ch * 2 + 10))
    d.text((10, ch * 2 + 14), "ZOOM 3x: antigravity-b (compare vs media_1798213044451)", fill=(255, 220, 120))

    raw_bg = Image.new("RGBA", (540, 220), (24, 30, 44, 255))
    rd = ImageDraw.Draw(raw_bg, "RGBA")
    rd.rectangle([0, 120, 540, 220], fill=(15, 19, 28, 255))
    rd.line([(0, 120), (540, 120)], fill=(80, 96, 120, 255), width=2)
    raw_gp = Image.open(MODELS / "antigravity-b" / "parts" / "grip_hands.png").convert("RGBA")
    raw_bg.alpha_composite(raw_gp.crop((80, 42, 280, 102)).resize((500, 150), Image.Resampling.LANCZOS), (20, 120 - int(26 * 2.5)))
    sheet.paste(raw_bg.convert("RGB"), (540, ch * 2 + 10))
    d.text((552, ch * 2 + 14), "ZOOM 2.5x: Painted grip_hands.png (ZERO white/navy halo check)", fill=(140, 230, 255))

    out = SCR / "verify_painted_hands_zoom.png"
    sheet.save(out)
    print(f"[SAVED] {out}")


def main() -> None:
    left_im, right_im, bar_l, bar_r = extract_clean_hands(SRC)
    SCR.mkdir(parents=True, exist_ok=True)
    # Export high-res independent left/right RGBA hand sprites for Live2D golden-ratio eyeDist sizing!
    shared_dir = MODELS / "shared_hands"
    shared_dir.mkdir(parents=True, exist_ok=True)
    left_im.save(shared_dir / "hand_left.png")
    right_im.save(shared_dir / "hand_right.png")
    print(f"[OK] Saved shared hands: {shared_dir / 'hand_left.png'} ({left_im.size}), bar_y={bar_l}/{bar_r}")

    for cid, out_path, skin in TARGETS:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        rig_p = MODELS / cid / "rig.json"
        if rig_p.exists():
            rig = json.loads(rig_p.read_text(encoding="utf-8"))
            fe = rig.get("face", {})
            el = fe.get("eyeL", [0.46, 0.17])[0]
            er = fe.get("eyeR", [0.54, 0.17])[0]
            eye_dist = max(24.0, (er - el) * 360.0)
            target_w = int(max(34, min(38, round(1.08 * eye_dist))))
            cx_off = int(max(44, min(50, round(1.38 * eye_dist))))
        else:
            # Fubuki fallback composite (live2d_ctrl.js uses shared_hands/ directly!)
            eye_dist = 64.0
            target_w = 56
            cx_off = 79
        im = compose_grip_sheet(left_im, right_im, bar_l, bar_r, skin, target_w=target_w, cx_offset=cx_off)
        im.save(out_path)
        print(f"[OK] Saved {out_path} (eyeDist={eye_dist:.1f}, w={target_w}, off=±{cx_off})")
    build_verification_sheet(left_im, right_im, bar_l, bar_r)


if __name__ == "__main__":
    main()
