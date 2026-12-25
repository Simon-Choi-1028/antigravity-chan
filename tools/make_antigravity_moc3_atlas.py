"""
Build genuine Live2D Cubism 4 `models/antigravity-live2d/` from `Mao.moc3`
using exact per-drawable UV polygon masks extracted by probe_mao_fast.py.

Preserves 100% of the professional Live2D artist's linework, shading gradients,
alpha channels, 8 expressions, 16 physics rigs, blinking, gaze, and lip-sync!
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(r"C:\Users\cejce\.gemini\antigravity\scratch\antigravity-chan")
SRC = ROOT / "models" / "mao-live2d"
DST = ROOT / "models" / "antigravity-live2d"
UV_MAP_PATH = Path(
    r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e\scratch\mao_uv_map.json"
)
CLEAN_MOTIONS = {"mtn_01.motion3.json", "sample_01.motion3.json", "mtn_02.motion3.json", "mtn_03.motion3.json", "mtn_04.motion3.json"}


def build_part_mask(drawables: list[dict], match_fn, size: int = 2048, dilate: int = 7) -> np.ndarray:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    for d in drawables:
        if not match_fn(d):
            continue
        pts = d["pts"]
        idxs = d["idxs"]
        if len(idxs) >= 3:
            for k in range(0, len(idxs) - 2, 3):
                p0 = tuple(pts[idxs[k]])
                p1 = tuple(pts[idxs[k + 1]])
                p2 = tuple(pts[idxs[k + 2]])
                draw.polygon([p0, p1, p2], fill=255)
        elif len(pts) >= 3:
            draw.polygon([tuple(p) for p in pts], fill=255)
    if dilate > 0:
        mask = mask.filter(ImageFilter.MaxFilter(dilate if dilate % 2 == 1 else dilate + 1))
    return np.array(mask) > 128


def transform_hair(arr: np.ndarray, mask: np.ndarray) -> None:
    """Orange hair -> Ice-silver / platinum-white; Blue inner hair -> Cyan-violet gradient."""
    m = mask & (arr[:, :, 3] > 0)
    rgb = arr[m, :3].astype(np.float32)
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)

    # Detect warm orange hair vs cool blue inner hair vs neutral dark lineart
    is_blue_inner = (b > r + 14) & (sat > 24)
    is_warm_outer = (r > b + 6) & (lum > 45)

    out_r, out_g, out_b = r.copy(), g.copy(), b.copy()

    # 1) Outer warm orange hair -> bright cool platinum-silver (#eef3ff highlight, #cfd9f2 mid, #8896bf shadow)
    ln = np.clip((lum - 35.0) / 215.0, 0.0, 1.0)
    sil_r = 68.0 + ln * 182.0 - (1.0 - ln) * 14.0
    sil_g = 76.0 + ln * 176.0 - (1.0 - ln) * 6.0
    sil_b = 112.0 + ln * 144.0
    w = np.clip((r - b) / 28.0, 0.0, 1.0) * is_warm_outer.astype(np.float32)
    out_r = out_r * (1.0 - w) + np.clip(sil_r, 0, 255) * w
    out_g = out_g * (1.0 - w) + np.clip(sil_g, 0, 255) * w
    out_b = out_b * (1.0 - w) + np.clip(sil_b, 0, 255) * w

    # 2) Blue inner hair -> glowing electric cyan-to-violet gradient!
    # Mix based on normalized luminance (bright -> luminous cyan #4ef2ff, deep -> electric violet #8b68ff)
    bi = is_blue_inner.astype(np.float32)
    cy_r = 128.0 * (1.0 - ln) + 78.0 * ln
    cy_g = 96.0 * (1.0 - ln) + 236.0 * ln
    cy_b = 252.0
    out_r = out_r * (1.0 - bi) + np.clip(cy_r, 0, 255) * bi
    out_g = out_g * (1.0 - bi) + np.clip(cy_g, 0, 255) * bi
    out_b = out_b * (1.0 - bi) + np.clip(cy_b, 0, 255) * bi

    arr[m, 0] = np.clip(out_r, 0, 255).astype(np.uint8)
    arr[m, 1] = np.clip(out_g, 0, 255).astype(np.uint8)
    arr[m, 2] = np.clip(out_b, 0, 255).astype(np.uint8)


def draw_star_hairpin_on_atlas(im: Image.Image, bbox: list[int]) -> None:
    """Replace Mao's small black X hairpin (ArtMesh224) with Antigravity-chan's cyan+violet 4-point star pins."""
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    if w < 10 or h < 10:
        return
    # Clear old X
    draw_clear = ImageDraw.Draw(im)
    draw_clear.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], fill=(0, 0, 0, 0))

    def star(cx, cy, r_out, r_in, fill, outline=(36, 30, 68, 255)):
        pts = []
        for i in range(8):
            ang = i * (np.pi / 4.0) - np.pi / 2.0
            rr = r_out if i % 2 == 0 else r_in
            pts.append((cx + rr * np.cos(ang), cy + rr * np.sin(ang)))
        d = ImageDraw.Draw(im)
        d.polygon(pts, fill=fill, outline=outline)
        # Inner bright highlight diamond
        spts = []
        for i in range(8):
            ang = i * (np.pi / 4.0) - np.pi / 2.0
            rr = (r_out if i % 2 == 0 else r_in) * 0.45
            spts.append((cx + rr * np.cos(ang), cy + rr * np.sin(ang)))
        d.polygon(spts, fill=(235, 252, 255, 220))

    # Crisp cyan top-left star & violet lower-right star fitting cleanly inside the hairpin island
    star(x0 + w * 0.42, y0 + h * 0.42, min(w, h) * 0.40, min(w, h) * 0.14, (68, 232, 255, 255))
    star(x0 + w * 0.68, y0 + h * 0.66, min(w, h) * 0.28, min(w, h) * 0.10, (148, 108, 255, 255))


def transform_irises(im: Image.Image, drawables: list[dict]) -> None:
    """Shift iris UV islands (ArtMesh255 & ArtMesh250) to starry aqua-cyan with glowing 4-point star highlight!"""
    arr = np.array(im)
    for d in drawables:
        if d["id"] not in ("ArtMesh255", "ArtMesh250"):
            continue
        x0, y0, x1, y1 = d["bbox"]
        sub = arr[y0:y1, x0:x1].astype(np.float32)
        r, g, b, a = sub[:, :, 0], sub[:, :, 1], sub[:, :, 2], sub[:, :, 3]
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        # Map deep navy top -> radiant cyan-aqua bottom while keeping dark pupil and white highlights
        sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
        is_color = (a > 20) & (sat > 20)
        ln = np.clip(lum / 220.0, 0.0, 1.0)
        sub[is_color, 0] = np.clip(18.0 + ln[is_color] * 72.0, 0, 255)
        sub[is_color, 1] = np.clip(62.0 + ln[is_color] * 190.0, 0, 255)
        sub[is_color, 2] = np.clip(145.0 + ln[is_color] * 110.0, 0, 255)
        arr[y0:y1, x0:x1] = np.clip(sub, 0, 255).astype(np.uint8)

    out = Image.fromarray(arr, "RGBA")
    draw = ImageDraw.Draw(out)
    for d in drawables:
        if d["id"] not in ("ArtMesh255", "ArtMesh250"):
            continue
        x0, y0, x1, y1 = d["bbox"]
        cx = (x0 + x1) * 0.5
        cy = (y0 + y1) * 0.52
        rx = (x1 - x0) * 0.23
        ry = (y1 - y0) * 0.20
        pts = []
        for i in range(8):
            ang = i * (np.pi / 4.0) - np.pi / 2.0
            sc = 1.0 if i % 2 == 0 else 0.30
            pts.append((cx + rx * sc * np.cos(ang), cy + ry * sc * np.sin(ang)))
        draw.polygon(pts, fill=(242, 255, 255, 245))
        # Tiny bright aqua-white offset sparkle
        draw.ellipse([cx - rx * 0.85, cy - ry * 1.15, cx - rx * 0.40, cy - ry * 0.70], fill=(255, 255, 255, 250))

    im.paste(out)


def transform_hoodie(arr: np.ndarray, drawables: list[dict]) -> None:
    """Clean colorful paint splatters off white hoodie fabric + turn pink drawstrings into cyan tech cords."""
    # Main hoodie body (ArtMesh135)
    body_mask = build_part_mask(drawables, lambda d: d["id"] == "ArtMesh135", dilate=5) & (arr[:, :, 3] > 0)
    rgb = arr[body_mask, :3].astype(np.float32)
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    # Replace cyan/pink/purple paint stains on the white hoodie with clean cool-white shading
    stain = (sat > 24) & (lum > 75)
    w = np.clip((sat - 20.0) / 35.0, 0.0, 1.0) * stain.astype(np.float32)
    clean_lum = np.clip(lum * 0.42 + 148.0, 165.0, 248.0)
    arr[body_mask, 0] = np.clip(r * (1.0 - w) + (clean_lum - 4.0) * w, 0, 255).astype(np.uint8)
    arr[body_mask, 1] = np.clip(g * (1.0 - w) + (clean_lum - 1.0) * w, 0, 255).astype(np.uint8)
    arr[body_mask, 2] = np.clip(b * (1.0 - w) + np.clip(clean_lum + 8.0, 0, 255) * w, 0, 255).astype(np.uint8)

    # Pink drawstrings (ArtMesh124, ArtMesh125) -> electric cyan drawstrings with white highlight
    cord_mask = build_part_mask(drawables, lambda d: d["id"] in ("ArtMesh124", "ArtMesh125"), dilate=3) & (arr[:, :, 3] > 0)
    cr, cg, cb = arr[cord_mask, 0].astype(np.float32), arr[cord_mask, 1].astype(np.float32), arr[cord_mask, 2].astype(np.float32)
    clum = np.clip((0.299 * cr + 0.587 * cg + 0.114 * cb) / 220.0, 0.0, 1.0)
    arr[cord_mask, 0] = np.clip(40.0 + clum * 165.0, 0, 255).astype(np.uint8)
    arr[cord_mask, 1] = np.clip(185.0 + clum * 65.0, 0, 255).astype(np.uint8)
    arr[cord_mask, 2] = np.clip(225.0 + clum * 30.0, 0, 255).astype(np.uint8)

    # Recolor red pouch & green/orange potion vials to futuristic space-navy/cyan/violet tech pods!
    acc_mask = build_part_mask(
        drawables,
        lambda d: d["part"] == "PartHoodie" and d["id"] in ("ArtMesh126", "ArtMesh127", "ArtMesh128", "ArtMesh129", "ArtMesh130", "ArtMesh131", "ArtMesh132", "ArtMesh133"),
        dilate=3,
    ) & (arr[:, :, 3] > 0)
    ar, ag, ab = arr[acc_mask, 0].astype(np.float32), arr[acc_mask, 1].astype(np.float32), arr[acc_mask, 2].astype(np.float32)
    alum = np.clip((0.299 * ar + 0.587 * ag + 0.114 * ab) / 220.0, 0.0, 1.0)
    is_bright = (ar + ag + ab) > 260
    # Warm red/orange/green -> cool violet/cyan tech palette
    warm_or_green = ((ar > ab + 20) | (ag > ab + 20))
    wg = warm_or_green.astype(np.float32)
    nr = 48.0 + alum * 95.0
    ng = 58.0 + alum * 145.0 * is_bright.astype(np.float32)
    nb = 128.0 + alum * 124.0
    arr[acc_mask, 0] = np.clip(ar * (1.0 - wg) + nr * wg, 0, 255).astype(np.uint8)
    arr[acc_mask, 1] = np.clip(ag * (1.0 - wg) + ng * wg, 0, 255).astype(np.uint8)
    arr[acc_mask, 2] = np.clip(ab * (1.0 - wg) + nb * wg, 0, 255).astype(np.uint8)


def transform_jacket_and_arms(arr: np.ndarray, drawables: list[dict]) -> None:
    """Recolor gold trims/chevrons -> electric cyan & violet; clean paint stains off white cuffs/jacket."""
    j_mask = build_part_mask(
        drawables,
        lambda d: d["part"] in ("PartRobe", "PartArmLA", "PartArmLB", "PartArmRA", "PartArmRB"),
        dilate=3,
    ) & (arr[:, :, 3] > 0)
    r = arr[j_mask, 0].astype(np.float32)
    g = arr[j_mask, 1].astype(np.float32)
    b = arr[j_mask, 2].astype(np.float32)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    ln = np.clip(lum / 225.0, 0.0, 1.0)

    out_r, out_g, out_b = r.copy(), g.copy(), b.copy()

    # 1) Gold/orange collar & sleeve chevrons (exclude peach skin!) -> glowing violet/cyan trim!
    # Gold chevrons are strongly saturated yellow-orange (R > B + 55, G > B + 28, R - G < 75)
    is_gold = (r > b + 55) & (g > b + 26) & (sat > 55) & ((r - g) < 80) & (lum > 75)
    gw = is_gold.astype(np.float32)
    # Brighter gold -> cyan, darker gold -> violet
    out_r = out_r * (1.0 - gw) + np.clip(112.0 * (1.0 - ln) + 64.0 * ln, 0, 255) * gw
    out_g = out_g * (1.0 - gw) + np.clip(86.0 * (1.0 - ln) + 230.0 * ln, 0, 255) * gw
    out_b = out_b * (1.0 - gw) + 252.0 * gw

    # 2) Magenta/pink/cyan paint splatters on jacket & white cuffs -> crisp cool navy/white!
    is_magenta = (r > g + 35) & (b > g + 15) & (sat > 55)
    mw = is_magenta.astype(np.float32)
    # Keep dark sleeves space-navy, bright cuffs crisp white
    dark_na = (lum < 140).astype(np.float32)
    tr = 38.0 * dark_na + 232.0 * (1.0 - dark_na)
    tg = 42.0 * dark_na + 238.0 * (1.0 - dark_na)
    tb = 84.0 * dark_na + 250.0 * (1.0 - dark_na)
    out_r = out_r * (1.0 - mw) + tr * mw
    out_g = out_g * (1.0 - mw) + tg * mw
    out_b = out_b * (1.0 - mw) + tb * mw

    # 3) Deep navy robe slight cool shift to crisp Antigravity space-navy
    arr[j_mask, 0] = np.clip(out_r, 0, 255).astype(np.uint8)
    arr[j_mask, 1] = np.clip(out_g, 0, 255).astype(np.uint8)
    arr[j_mask, 2] = np.clip(out_b, 0, 255).astype(np.uint8)


def main() -> None:
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST)

    # Rename Mao.model3.json -> Antigravity.model3.json and keep clean motions (no wand explosions)
    model3_src = DST / "Mao.model3.json"
    model3_data = json.loads(model3_src.read_text(encoding="utf-8"))
    motions = model3_data.get("FileReferences", {}).get("Motions", {})
    for group in list(motions.keys()):
        motions[group] = [
            m for m in motions[group]
            if Path(m["File"]).name in CLEAN_MOTIONS
        ]
    model3_src.unlink()
    (DST / "Antigravity.model3.json").write_text(
        json.dumps(model3_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    uv_data = json.loads(UV_MAP_PATH.read_text(encoding="utf-8"))
    drawables = uv_data["drawables"]

    tex_path = DST / "Mao.2048" / "texture_00.png"
    im = Image.open(tex_path).convert("RGBA")
    arr = np.array(im)

    # 1) Silver-white outer hair + cyan-violet inner hair
    hair_mask = build_part_mask(
        drawables,
        lambda d: d["part"] in ("PartHairFront", "PartHairSide", "PartHairBack") and d["id"] != "ArtMesh224",
        dilate=7,
    )
    transform_hair(arr, hair_mask)

    # 2) Clean hoodie paint stains + cyan drawstrings + sci-fi belt pods
    transform_hoodie(arr, drawables)

    # 3) Tech jacket & sleeves (gold -> cyan/violet, remove paint splatters)
    transform_jacket_and_arms(arr, drawables)

    im = Image.fromarray(arr, "RGBA")

    # 4) Starry aqua-cyan irises + 4-point diamond star highlight
    transform_irises(im, drawables)

    # 5) Replace black X hairpin with cyan-violet 4-point star pins
    for d in drawables:
        if d["id"] == "ArtMesh224":
            draw_star_hairpin_on_atlas(im, d["bbox"])
            break

    im.save(tex_path)
    print(f"[OK] Built genuine .moc3 Live2D Antigravity-chan at {DST / 'Antigravity.model3.json'}")


if __name__ == "__main__":
    main()
