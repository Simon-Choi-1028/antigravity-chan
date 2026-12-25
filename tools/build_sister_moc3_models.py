"""
Build genuine Live2D Cubism 4 sister models from `Mao.moc3` using exact UV masks:
  - models/codex-live2d/Codex.model3.json  (Obsidian charcoal + OpenAI Emerald-Mint)
  - models/claude-live2d/Claude.model3.json (Warm milk-tea cream + Anthropic Terracotta/Amber)
  - assets/meshy_live2d/halo_codex.png
  - assets/meshy_live2d/halo_claude.png

Preserves 100% of original Live2D linework, shading, 8 expressions, 16 physics chains,
blinking, gaze tracking, lip-sync, and natural peach skin tones on hands!
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "models" / "mao-live2d"
HALO_DIR = ROOT / "assets" / "meshy_live2d"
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
                draw.polygon([tuple(pts[idxs[k]]), tuple(pts[idxs[k + 1]]), tuple(pts[idxs[k + 2]])], fill=255)
        elif len(pts) >= 3:
            draw.polygon([tuple(p) for p in pts], fill=255)
    if dilate > 0:
        mask = mask.filter(ImageFilter.MaxFilter(dilate if dilate % 2 == 1 else dilate + 1))
    return np.array(mask) > 128


def make_neon_halo(out_path: Path, outer_rgb: tuple[int, int, int], inner_rgb: tuple[int, int, int]) -> None:
    W, H = 320, 80
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    dg.ellipse((24, 18, W - 24, H - 18), outline=(*outer_rgb, 150), width=14)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=6))

    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ring)
    dr.ellipse((24, 18, W - 24, H - 18), outline=(*outer_rgb, 255), width=6)
    dr.ellipse((30, 21, W - 30, H - 21), outline=(*inner_rgb, 240), width=3)
    dr.ellipse((28, 20, W - 28, H - 20), outline=(255, 255, 255, 210), width=1)

    glow.alpha_composite(ring)
    HALO_DIR.mkdir(parents=True, exist_ok=True)
    glow.save(out_path)
    print(f"[OK] Wrote {out_path}")


def draw_starburst(draw: ImageDraw.ImageDraw, cx: float, cy: float, r_out: float, r_in: float, rays: int, fill, outline) -> None:
    pts = []
    for i in range(rays * 2):
        ang = i * (np.pi / rays) - np.pi / 2.0
        rr = r_out if i % 2 == 0 else r_in
        pts.append((cx + rr * np.cos(ang), cy + rr * np.sin(ang)))
    draw.polygon(pts, fill=fill, outline=outline)


def build_sister(name: str, model3_name: str, drawables: list[dict], palette: str) -> None:
    dst = ROOT / "models" / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(SRC, dst)

    m3_src = dst / "Mao.model3.json"
    m3_data = json.loads(m3_src.read_text(encoding="utf-8"))
    motions = m3_data.get("FileReferences", {}).get("Motions", {})
    for grp in list(motions.keys()):
        motions[grp] = [m for m in motions[grp] if Path(m["File"]).name in CLEAN_MOTIONS]
    m3_src.unlink()
    (dst / model3_name).write_text(json.dumps(m3_data, ensure_ascii=False, indent=2), encoding="utf-8")

    tex_path = dst / "Mao.2048" / "texture_00.png"
    im = Image.open(tex_path).convert("RGBA")
    arr = np.array(im)

    # 1. Hair (outer + inner)
    hair_mask = build_part_mask(
        drawables,
        lambda d: d["part"] in ("PartHairFront", "PartHairSide", "PartHairBack") and d["id"] != "ArtMesh224",
        dilate=7,
    ) & (arr[:, :, 3] > 0)
    hr, hg, hb = arr[hair_mask, 0].astype(np.float32), arr[hair_mask, 1].astype(np.float32), arr[hair_mask, 2].astype(np.float32)
    lum = 0.299 * hr + 0.587 * hg + 0.114 * hb
    sat = np.maximum(np.maximum(hr, hg), hb) - np.minimum(np.minimum(hr, hg), hb)
    ln = np.clip((lum - 30.0) / 215.0, 0.0, 1.0)
    is_blue_inner = ((hb > hr + 14) & (sat > 24)).astype(np.float32)
    is_warm_outer = (((hr > hb + 6) & (lum > 35))).astype(np.float32)

    or_, og_, ob_ = hr.copy(), hg.copy(), hb.copy()
    if palette == "codex":
        # Obsidian-charcoal outer bob (#202634..#58647c) + OpenAI Emerald-Mint inner (#10b981..#48ffd0)
        w = np.clip((hr - hb) / 24.0, 0.0, 1.0) * is_warm_outer
        or_ = or_ * (1 - w) + (28 + ln * 68) * w
        og_ = og_ * (1 - w) + (34 + ln * 78) * w
        ob_ = ob_ * (1 - w) + (48 + ln * 92) * w
        or_ = or_ * (1 - is_blue_inner) + (14 + ln * 58) * is_blue_inner
        og_ = og_ * (1 - is_blue_inner) + (152 + ln * 100) * is_blue_inner
        ob_ = ob_ * (1 - is_blue_inner) + (120 + ln * 88) * is_blue_inner
    else:
        # Warm Milk-Tea Cream outer (#d8beaa..#fbf0e6) + Anthropic Terracotta-Amber inner (#d97757..#fbbf24)
        w = np.clip((hr - hb) / 26.0, 0.0, 1.0) * is_warm_outer
        or_ = or_ * (1 - w) + (165 + ln * 88) * w
        og_ = og_ * (1 - w) + (132 + ln * 104) * w
        ob_ = ob_ * (1 - w) + (108 + ln * 112) * w
        or_ = or_ * (1 - is_blue_inner) + (205 + ln * 46) * is_blue_inner
        og_ = og_ * (1 - is_blue_inner) + (98 + ln * 88) * is_blue_inner
        ob_ = ob_ * (1 - is_blue_inner) + (68 + ln * 12) * is_blue_inner

    arr[hair_mask, 0] = np.clip(or_, 0, 255).astype(np.uint8)
    arr[hair_mask, 1] = np.clip(og_, 0, 255).astype(np.uint8)
    arr[hair_mask, 2] = np.clip(ob_, 0, 255).astype(np.uint8)

    # 2. Hoodie body & drawstrings
    body_mask = build_part_mask(drawables, lambda d: d["id"] == "ArtMesh135", dilate=5) & (arr[:, :, 3] > 0)
    br, bg, bb = arr[body_mask, 0].astype(np.float32), arr[body_mask, 1].astype(np.float32), arr[body_mask, 2].astype(np.float32)
    bsat = np.maximum(np.maximum(br, bg), bb) - np.minimum(np.minimum(br, bg), bb)
    blum = 0.299 * br + 0.587 * bg + 0.114 * bb
    w_st = np.clip((bsat - 20.0) / 35.0, 0.0, 1.0) * ((bsat > 24) & (blum > 75)).astype(np.float32)
    clean_l = np.clip(blum * 0.42 + 148.0, 160.0, 248.0)
    if palette == "codex":
        arr[body_mask, 0] = np.clip(br * (1 - w_st) + (clean_l - 8) * w_st, 0, 255).astype(np.uint8)
        arr[body_mask, 1] = np.clip(bg * (1 - w_st) + (clean_l - 2) * w_st, 0, 255).astype(np.uint8)
        arr[body_mask, 2] = np.clip(bb * (1 - w_st) + (clean_l + 2) * w_st, 0, 255).astype(np.uint8)
    else:
        arr[body_mask, 0] = np.clip(br * (1 - w_st) + np.clip(clean_l + 6, 0, 255) * w_st, 0, 255).astype(np.uint8)
        arr[body_mask, 1] = np.clip(bg * (1 - w_st) + (clean_l - 4) * w_st, 0, 255).astype(np.uint8)
        arr[body_mask, 2] = np.clip(bb * (1 - w_st) + (clean_l - 16) * w_st, 0, 255).astype(np.uint8)

    cord_mask = build_part_mask(drawables, lambda d: d["id"] in ("ArtMesh124", "ArtMesh125"), dilate=3) & (arr[:, :, 3] > 0)
    cr, cg, cb = arr[cord_mask, 0].astype(np.float32), arr[cord_mask, 1].astype(np.float32), arr[cord_mask, 2].astype(np.float32)
    cl = np.clip((0.299 * cr + 0.587 * cg + 0.114 * cb) / 220.0, 0.0, 1.0)
    if palette == "codex":
        arr[cord_mask, 0] = np.clip(18 + cl * 60, 0, 255).astype(np.uint8)
        arr[cord_mask, 1] = np.clip(175 + cl * 76, 0, 255).astype(np.uint8)
        arr[cord_mask, 2] = np.clip(140 + cl * 78, 0, 255).astype(np.uint8)
    else:
        arr[cord_mask, 0] = np.clip(198 + cl * 52, 0, 255).astype(np.uint8)
        arr[cord_mask, 1] = np.clip(98 + cl * 74, 0, 255).astype(np.uint8)
        arr[cord_mask, 2] = np.clip(62 + cl * 44, 0, 255).astype(np.uint8)

    # 3. Jacket trims (keep peach hands untouched!)
    j_mask = build_part_mask(
        drawables,
        lambda d: d["part"] in ("PartRobe", "PartArmLA", "PartArmLB", "PartArmRA", "PartArmRB"),
        dilate=3,
    ) & (arr[:, :, 3] > 0)
    jr, jg, jb = arr[j_mask, 0].astype(np.float32), arr[j_mask, 1].astype(np.float32), arr[j_mask, 2].astype(np.float32)
    jlum = 0.299 * jr + 0.587 * jg + 0.114 * jb
    jsat = np.maximum(np.maximum(jr, jg), jb) - np.minimum(np.minimum(jr, jg), jb)
    jln = np.clip(jlum / 225.0, 0.0, 1.0)
    is_gold = ((jr > jb + 55) & (jg > jb + 26) & (jsat > 55) & ((jr - jg) < 80) & (jlum > 75)).astype(np.float32)
    is_mag = ((jr > jg + 35) & (jb > jg + 15) & (jsat > 55)).astype(np.float32)

    ojr, ojg, ojb = jr.copy(), jg.copy(), jb.copy()
    if palette == "codex":
        ojr = ojr * (1 - is_gold) + (18 + jln * 54) * is_gold
        ojg = ojg * (1 - is_gold) + (175 + jln * 74) * is_gold
        ojb = ojb * (1 - is_gold) + (142 + jln * 70) * is_gold
        dark_na = (jlum < 140).astype(np.float32)
        ojr = ojr * (1 - is_mag) + (32 * dark_na + 225 * (1 - dark_na)) * is_mag
        ojg = ojg * (1 - is_mag) + (40 * dark_na + 236 * (1 - dark_na)) * is_mag
        ojb = ojb * (1 - is_mag) + (44 * dark_na + 232 * (1 - dark_na)) * is_mag
    else:
        ojr = ojr * (1 - is_gold) + (208 + jln * 42) * is_gold
        ojg = ojg * (1 - is_gold) + (108 + jln * 80) * is_gold
        ojb = ojb * (1 - is_gold) + (68 + jln * 32) * is_gold
        dark_na = (jlum < 140).astype(np.float32)
        ojr = ojr * (1 - is_mag) + (52 * dark_na + 246 * (1 - dark_na)) * is_mag
        ojg = ojg * (1 - is_mag) + (38 * dark_na + 232 * (1 - dark_na)) * is_mag
        ojb = ojb * (1 - is_mag) + (34 * dark_na + 218 * (1 - dark_na)) * is_mag

    arr[j_mask, 0] = np.clip(ojr, 0, 255).astype(np.uint8)
    arr[j_mask, 1] = np.clip(ojg, 0, 255).astype(np.uint8)
    arr[j_mask, 2] = np.clip(ojb, 0, 255).astype(np.uint8)

    im = Image.fromarray(arr, "RGBA")

    # 4. Irises (ArtMesh255 & ArtMesh250)
    arr2 = np.array(im)
    for d in drawables:
        if d["id"] not in ("ArtMesh255", "ArtMesh250"):
            continue
        x0, y0, x1, y1 = d["bbox"]
        sub = arr2[y0:y1, x0:x1].astype(np.float32)
        sr, sg, sb, sa = sub[..., 0], sub[..., 1], sub[..., 2], sub[..., 3]
        slum = 0.299 * sr + 0.587 * sg + 0.114 * sb
        ssat = np.maximum(np.maximum(sr, sg), sb) - np.minimum(np.minimum(sr, sg), sb)
        ic = (sa > 20) & (ssat > 20)
        sln = np.clip(slum / 220.0, 0.0, 1.0)
        if palette == "codex":
            sub[ic, 0] = np.clip(10 + sln[ic] * 55, 0, 255)
            sub[ic, 1] = np.clip(92 + sln[ic] * 158, 0, 255)
            sub[ic, 2] = np.clip(78 + sln[ic] * 135, 0, 255)
        else:
            sub[ic, 0] = np.clip(122 + sln[ic] * 130, 0, 255)
            sub[ic, 1] = np.clip(58 + sln[ic] * 135, 0, 255)
            sub[ic, 2] = np.clip(32 + sln[ic] * 65, 0, 255)
        arr2[y0:y1, x0:x1] = np.clip(sub, 0, 255).astype(np.uint8)

    im = Image.fromarray(arr2, "RGBA")
    draw = ImageDraw.Draw(im)
    for d in drawables:
        if d["id"] not in ("ArtMesh255", "ArtMesh250"):
            continue
        x0, y0, x1, y1 = d["bbox"]
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.52
        rr = min(x1 - x0, y1 - y0) * 0.22
        if palette == "codex":
            draw_starburst(draw, cx, cy, rr, rr * 0.30, 4, (240, 255, 250, 245), None)
        else:
            draw_starburst(draw, cx, cy, rr, rr * 0.34, 8, (255, 250, 235, 245), None)

    # 5. Hairpin (ArtMesh224)
    for d in drawables:
        if d["id"] != "ArtMesh224":
            continue
        x0, y0, x1, y1 = d["bbox"]
        w, h = x1 - x0, y1 - y0
        if w >= 10 and h >= 10:
            draw.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], fill=(0, 0, 0, 0))
            if palette == "codex":
                draw_starburst(draw, x0 + w * 0.42, y0 + h * 0.42, min(w, h) * 0.40, min(w, h) * 0.14, 4, (52, 245, 197, 255), (16, 42, 36, 255))
                draw_starburst(draw, x0 + w * 0.68, y0 + h * 0.66, min(w, h) * 0.28, min(w, h) * 0.10, 4, (16, 185, 129, 255), (16, 42, 36, 255))
            else:
                draw_starburst(draw, x0 + w * 0.45, y0 + h * 0.45, min(w, h) * 0.40, min(w, h) * 0.15, 8, (217, 119, 87, 255), (68, 34, 24, 255))
                draw_starburst(draw, x0 + w * 0.72, y0 + h * 0.68, min(w, h) * 0.26, min(w, h) * 0.10, 8, (245, 158, 11, 255), (68, 34, 24, 255))
        break

    im.save(tex_path)
    print(f"[OK] Built {dst / model3_name}")


def main() -> None:
    uv_data = json.loads(UV_MAP_PATH.read_text(encoding="utf-8"))
    drawables = uv_data["drawables"]
    build_sister("codex-live2d", "Codex.model3.json", drawables, "codex")
    build_sister("claude-live2d", "Claude.model3.json", drawables, "claude")
    make_neon_halo(HALO_DIR / "halo_codex.png", (52, 245, 197), (13, 148, 136))
    make_neon_halo(HALO_DIR / "halo_claude.png", (224, 122, 95), (251, 191, 36))


if __name__ == "__main__":
    main()
