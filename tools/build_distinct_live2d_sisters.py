"""
Build 3 COMPLETELY DISTINCT community-canonical .moc3 Live2D sister models:
  - models/antigravity-live2d/  (from Mao.moc3)   -> Gemini/Antigravity cosmic blue-violet gradient bob + Gemini star pins + floating neon halo
  - models/codex-live2d/        (from Rice.moc3)  -> GPT White Dragon Maiden: long pristine white hair + white dragon horns + emerald eyes + white/charcoal/emerald dress & book
  - models/claude-live2d/       (from Hiyori.moc3)-> Claude Literary Ojou-sama: long waving terracotta-orange hair + 12-ray starburst flower + scholarly black/white cardigan & terracotta ribbon

Also paints crisp cel-shaded head-tracked ornaments:
  - assets/meshy_live2d/horns_codex.png   (220x110 RGBA paired curved white dragon horns + OpenAI emerald blossom)
  - assets/meshy_live2d/flower_claude.png (96x96 RGBA 12-ray terracotta radial starburst flower)
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = Path(r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e\scratch")
HALO_DIR = ROOT / "assets" / "meshy_live2d"

CLEAN_MAO_MOTIONS = {"mtn_01.motion3.json", "sample_01.motion3.json", "mtn_02.motion3.json", "mtn_03.motion3.json", "mtn_04.motion3.json"}
CLEAN_RICE_MOTIONS = {"idle.motion3.json", "mtn_01.motion3.json"}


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


def make_codex_horns(out_path: Path) -> None:
    """Crisp anime cel-shaded paired curved white-ivory dragon horns + OpenAI emerald-mint blossom pin."""
    W, H = 220, 110
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, "RGBA")

    def draw_horn(side: int) -> None:
        # Solid smooth curved white-ivory dragon horn (no concave crossing artifacts!)
        cx = W / 2.0
        bx = cx + side * 40
        outer = [
            (bx - side * 14, 94),
            (bx + side * 10, 68),
            (bx + side * 34, 42),
            (bx + side * 52, 16),
            (bx + side * 44, 46),
            (bx + side * 26, 74),
            (bx + side * 14, 94),
        ]
        draw.polygon(outer, fill=(248, 252, 252, 255))
        draw.line(outer + [outer[0]], fill=(36, 52, 58, 255), width=4, joint="curve")
        # Crisp emerald-mint dragon ridge bands
        for p0, p1 in (
            ((bx - side * 4, 80), (bx + side * 16, 82)),
            ((bx + side * 10, 62), (bx + side * 28, 64)),
            ((bx + side * 24, 44), (bx + side * 40, 46)),
        ):
            draw.line([p0, p1], fill=(16, 185, 129, 220), width=3)

    draw_horn(-1)
    draw_horn(1)

    # OpenAI-inspired 6-petal emerald-mint blossom ornament on left horn base
    bx, by = W / 2.0 - 44, 80
    for k in range(6):
        ang = k * (np.pi / 3.0)
        px = bx + np.cos(ang) * 10
        py = by + np.sin(ang) * 10
        draw.ellipse((px - 7, py - 7, px + 7, py + 7), fill=(52, 245, 197, 255), outline=(14, 62, 52, 255), width=2)
    draw.ellipse((bx - 6, by - 6, bx + 6, by + 6), fill=(240, 255, 250, 255), outline=(16, 185, 129, 255), width=2)

    HALO_DIR.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    print(f"[OK] Wrote {out_path}")


def make_claude_flower(out_path: Path) -> None:
    """Crisp Anthropic 12-ray radial starburst flower hair ornament."""
    S = 96
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, "RGBA")
    cx, cy = S / 2.0, S / 2.0

    # 12 warm terracotta-coral radial rays with crisp rounded tips
    for k in range(12):
        ang = k * (2 * np.pi / 12.0)
        r_len = 36 if k % 2 == 0 else 28
        x1 = cx + np.cos(ang) * r_len
        y1 = cy + np.sin(ang) * r_len
        draw.line([(cx, cy), (x1, y1)], fill=(68, 30, 20, 255), width=11)
    for k in range(12):
        ang = k * (2 * np.pi / 12.0)
        r_len = 34 if k % 2 == 0 else 26
        x1 = cx + np.cos(ang) * r_len
        y1 = cy + np.sin(ang) * r_len
        col = (224, 122, 95, 255) if k % 2 == 0 else (242, 166, 90, 255)
        draw.line([(cx, cy), (x1, y1)], fill=col, width=7)
        draw.ellipse((x1 - 3.5, y1 - 3.5, x1 + 3.5, y1 + 3.5), fill=col)

    draw.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=(255, 240, 214, 255), outline=(92, 42, 26, 255), width=2)
    draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=(217, 119, 87, 255))

    HALO_DIR.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    print(f"[OK] Wrote {out_path}")


def build_antigravity_mao() -> None:
    """Antigravity-chan (Gemini-lineage cosmic blue-violet gradient bob + Gemini star pins)."""
    src = ROOT / "models" / "mao-live2d"
    dst = ROOT / "models" / "antigravity-live2d"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)

    m3_src = dst / "Mao.model3.json"
    m3 = json.loads(m3_src.read_text(encoding="utf-8"))
    for grp in list(m3.get("FileReferences", {}).get("Motions", {}).keys()):
        m3["FileReferences"]["Motions"][grp] = [
            m for m in m3["FileReferences"]["Motions"][grp] if Path(m["File"]).name in CLEAN_MAO_MOTIONS
        ]
    m3_src.unlink()
    (dst / "Antigravity.model3.json").write_text(json.dumps(m3, ensure_ascii=False, indent=2), encoding="utf-8")

    uv_data = json.loads((SCRATCH / "mao_uv_map.json").read_text(encoding="utf-8"))
    drawables = uv_data["drawables"]
    tex_path = dst / "Mao.2048" / "texture_00.png"
    im = Image.open(tex_path).convert("RGBA")
    arr = np.array(im)

    # Outer hair -> Star-silver crown blending into cosmic blue-to-violet gradient!
    hair_mask = build_part_mask(
        drawables,
        lambda d: d["part"] in ("PartHairFront", "PartHairSide", "PartHairBack") and d["id"] != "ArtMesh224",
        dilate=7,
    ) & (arr[:, :, 3] > 0)
    rgb = arr[hair_mask, :3].astype(np.float32)
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    ln = np.clip((lum - 35.0) / 215.0, 0.0, 1.0)
    is_blue_inner = ((b > r + 14) & (sat > 24)).astype(np.float32)
    is_warm_outer = ((r > b + 6) & (lum > 45)).astype(np.float32)

    # Cosmic star-silver -> iridescent blue-violet on outer strands
    w = np.clip((r - b) / 28.0, 0.0, 1.0) * is_warm_outer
    sil_r = 96.0 + ln * 150.0
    sil_g = 112.0 + ln * 136.0
    sil_b = 186.0 + ln * 69.0
    out_r = r * (1 - w) + sil_r * w
    out_g = g * (1 - w) + sil_g * w
    out_b = b * (1 - w) + sil_b * w

    # Electric cyan -> violet inner streaks
    cy_r = 142.0 * (1 - ln) + 64.0 * ln
    cy_g = 86.0 * (1 - ln) + 236.0 * ln
    cy_b = 255.0
    out_r = out_r * (1 - is_blue_inner) + cy_r * is_blue_inner
    out_g = out_g * (1 - is_blue_inner) + cy_g * is_blue_inner
    out_b = out_b * (1 - is_blue_inner) + cy_b * is_blue_inner
    arr[hair_mask, 0] = np.clip(out_r, 0, 255).astype(np.uint8)
    arr[hair_mask, 1] = np.clip(out_g, 0, 255).astype(np.uint8)
    arr[hair_mask, 2] = np.clip(out_b, 0, 255).astype(np.uint8)

    # Clean hoodie paint splatters + cyan drawstrings
    body_mask = build_part_mask(drawables, lambda d: d["id"] == "ArtMesh135", dilate=5) & (arr[:, :, 3] > 0)
    br, bg, bb = arr[body_mask, 0].astype(np.float32), arr[body_mask, 1].astype(np.float32), arr[body_mask, 2].astype(np.float32)
    bsat = np.maximum(np.maximum(br, bg), bb) - np.minimum(np.minimum(br, bg), bb)
    blum = 0.299 * br + 0.587 * bg + 0.114 * bb
    ws = np.clip((bsat - 20.0) / 35.0, 0.0, 1.0) * ((bsat > 24) & (blum > 75)).astype(np.float32)
    cl = np.clip(blum * 0.42 + 148.0, 165.0, 248.0)
    arr[body_mask, 0] = np.clip(br * (1 - ws) + (cl - 4) * ws, 0, 255).astype(np.uint8)
    arr[body_mask, 1] = np.clip(bg * (1 - ws) + (cl - 1) * ws, 0, 255).astype(np.uint8)
    arr[body_mask, 2] = np.clip(bb * (1 - ws) + np.clip(cl + 8, 0, 255) * ws, 0, 255).astype(np.uint8)

    cord_mask = build_part_mask(drawables, lambda d: d["id"] in ("ArtMesh124", "ArtMesh125"), dilate=3) & (arr[:, :, 3] > 0)
    cr, cg, cb = arr[cord_mask, 0].astype(np.float32), arr[cord_mask, 1].astype(np.float32), arr[cord_mask, 2].astype(np.float32)
    clum = np.clip((0.299 * cr + 0.587 * cg + 0.114 * cb) / 220.0, 0.0, 1.0)
    arr[cord_mask, 0] = np.clip(40 + clum * 165, 0, 255).astype(np.uint8)
    arr[cord_mask, 1] = np.clip(185 + clum * 65, 0, 255).astype(np.uint8)
    arr[cord_mask, 2] = np.clip(225 + clum * 30, 0, 255).astype(np.uint8)

    # Jacket trims: gold -> violet/cyan, magenta stains -> navy/white (keep peach hands!)
    j_mask = build_part_mask(drawables, lambda d: d["part"] in ("PartRobe", "PartArmLA", "PartArmLB", "PartArmRA", "PartArmRB"), dilate=3) & (arr[:, :, 3] > 0)
    jr, jg, jb = arr[j_mask, 0].astype(np.float32), arr[j_mask, 1].astype(np.float32), arr[j_mask, 2].astype(np.float32)
    jlum = 0.299 * jr + 0.587 * jg + 0.114 * jb
    jsat = np.maximum(np.maximum(jr, jg), jb) - np.minimum(np.minimum(jr, jg), jb)
    jln = np.clip(jlum / 225.0, 0.0, 1.0)
    is_gold = ((jr > jb + 55) & (jg > jb + 26) & (jsat > 55) & ((jr - jg) < 80) & (jlum > 75)).astype(np.float32)
    is_mag = ((jr > jg + 35) & (jb > jg + 15) & (jsat > 55)).astype(np.float32)
    ojr = jr * (1 - is_gold) + (116 * (1 - jln) + 64 * jln) * is_gold
    ojg = jg * (1 - is_gold) + (82 * (1 - jln) + 230 * jln) * is_gold
    ojb = jb * (1 - is_gold) + 252 * is_gold
    dk = (jlum < 140).astype(np.float32)
    ojr = ojr * (1 - is_mag) + (38 * dk + 232 * (1 - dk)) * is_mag
    ojg = ojg * (1 - is_mag) + (42 * dk + 238 * (1 - dk)) * is_mag
    ojb = ojb * (1 - is_mag) + (84 * dk + 250 * (1 - dk)) * is_mag
    arr[j_mask, 0] = np.clip(ojr, 0, 255).astype(np.uint8)
    arr[j_mask, 1] = np.clip(ojg, 0, 255).astype(np.uint8)
    arr[j_mask, 2] = np.clip(ojb, 0, 255).astype(np.uint8)

    im = Image.fromarray(arr, "RGBA")
    arr2 = np.array(im)
    # Starry cosmic aqua-violet irises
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
        sub[ic, 0] = np.clip(28 + sln[ic] * 78, 0, 255)
        sub[ic, 1] = np.clip(58 + sln[ic] * 190, 0, 255)
        sub[ic, 2] = np.clip(165 + sln[ic] * 90, 0, 255)
        arr2[y0:y1, x0:x1] = np.clip(sub, 0, 255).astype(np.uint8)

    im = Image.fromarray(arr2, "RGBA")
    draw = ImageDraw.Draw(im)
    for d in drawables:
        if d["id"] in ("ArtMesh255", "ArtMesh250"):
            x0, y0, x1, y1 = d["bbox"]
            cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.52
            rx, ry = (x1 - x0) * 0.24, (y1 - y0) * 0.22
            pts = [(cx + rx * (1 if i % 2 == 0 else 0.28) * np.cos(i * np.pi / 4 - np.pi / 2),
                    cy + ry * (1 if i % 2 == 0 else 0.28) * np.sin(i * np.pi / 4 - np.pi / 2)) for i in range(8)]
            draw.polygon(pts, fill=(245, 255, 255, 250))
        elif d["id"] == "ArtMesh224":
            x0, y0, x1, y1 = d["bbox"]
            w_, h_ = x1 - x0, y1 - y0
            draw.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], fill=(0, 0, 0, 0))
            for ox, oy, rad, col in ((0.40, 0.40, 0.44, (68, 232, 255, 255)), (0.68, 0.66, 0.30, (158, 108, 255, 255))):
                cx, cy, rr = x0 + w_ * ox, y0 + h_ * oy, min(w_, h_) * rad
                pts = [(cx + rr * (1 if i % 2 == 0 else 0.30) * np.cos(i * np.pi / 4 - np.pi / 2),
                        cy + rr * (1 if i % 2 == 0 else 0.30) * np.sin(i * np.pi / 4 - np.pi / 2)) for i in range(8)]
                draw.polygon(pts, fill=col, outline=(34, 28, 68, 255))

    im.save(tex_path)
    print(f"[OK] Built distinct {dst / 'Antigravity.model3.json'} (Mao.moc3 cosmic blue-violet)")


def build_codex_rice() -> None:
    """Codex-chan (GPT White Dragon Maiden from Rice.moc3: long white hair + charcoal/emerald dress & book)."""
    src = ROOT / "models" / "rice-live2d"
    dst = ROOT / "models" / "codex-live2d"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)

    m3_src = dst / "Rice.model3.json"
    m3 = json.loads(m3_src.read_text(encoding="utf-8"))
    motions = m3.get("FileReferences", {}).get("Motions", {})
    for grp in list(motions.keys()):
        kept = [m for m in motions[grp] if Path(m["File"]).name in CLEAN_RICE_MOTIONS]
        if kept:
            motions[grp] = kept
    m3_src.unlink()
    (dst / "Codex.model3.json").write_text(json.dumps(m3, ensure_ascii=False, indent=2), encoding="utf-8")

    # Recolor dusty slate-blue capelet/sleeves/book cover -> OpenAI matte charcoal-black (#1d232a)
    # and gold trims -> glowing OpenAI emerald-mint (#10b981 / #34f5c5), keeping skin & white hair pristine!
    tex_path = dst / "Rice.2048" / "texture_00.png"
    im = Image.open(tex_path).convert("RGBA")
    arr = np.array(im)

    # Fallback safe cloth mask on Rice texture_00: ONLY her slate-blue capelet/sleeves/book (NEVER neck, hands, face, legs, or white hair!)
    h_r, w_r, _ = arr.shape
    cloth_mask = np.zeros((h_r, w_r), dtype=bool)
    cloth_mask[1020:, 820:] = arr[1020:, 820:, 3] > 0
    # Exclude bottom-center skin hands island (Rice hands sit around x=1000..1460, y=1380..2048)
    cloth_mask[1380:, 990:1470] = False
    # Exclude neck/chest skin near x=660..880, y=940..1240
    cloth_mask[920:1240, 620:900] = False

    r = arr[cloth_mask, 0].astype(np.float32)
    g = arr[cloth_mask, 1].astype(np.float32)
    b = arr[cloth_mask, 2].astype(np.float32)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)

    # Dusty slate-blue fabric (strictly b > r + 14 & b > g + 6 so skin never matches!) -> sleek matte charcoal-black
    is_slate_blue = (b > r + 14) & (b > g + 6) & (sat > 18)
    sb = is_slate_blue.astype(np.float32)
    ln = np.clip(lum / 200.0, 0.2, 1.0)
    out_r = r * (1 - sb) + (18 + ln * 38) * sb
    out_g = g * (1 - sb) + (24 + ln * 44) * sb
    out_b = b * (1 - sb) + (29 + ln * 46) * sb

    # Gold/yellow capelet ribbon trims (strictly saturated yellow-gold, NEVER warm peach skin!)
    is_gold = (r > b + 75) & (g > b + 58) & (sat > 72) & (np.abs(r - g) < 38)
    gd = is_gold.astype(np.float32)
    out_r = out_r * (1 - gd) + (20 + ln * 44) * gd
    out_g = out_g * (1 - gd) + (182 + ln * 70) * gd
    out_b = out_b * (1 - gd) + (142 + ln * 64) * gd

    arr[cloth_mask, 0] = np.clip(out_r, 0, 255).astype(np.uint8)
    arr[cloth_mask, 1] = np.clip(out_g, 0, 255).astype(np.uint8)
    arr[cloth_mask, 2] = np.clip(out_b, 0, 255).astype(np.uint8)
    Image.fromarray(arr, "RGBA").save(tex_path)
    print(f"[OK] Built distinct {dst / 'Codex.model3.json'} (Rice.moc3 White Dragon Maiden)")


def build_claude_hiyori() -> None:
    """Claude-chan (Terracotta Literary Ojou-sama from Hiyori.moc3: long terracotta hair + charcoal/white cardigan)."""
    src = ROOT / "models" / "hiyori-live2d"
    dst = ROOT / "models" / "claude-live2d"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)

    m3_src = dst / "Hiyori.model3.json"
    m3 = json.loads(m3_src.read_text(encoding="utf-8"))
    m3_src.unlink()
    (dst / "Claude.model3.json").write_text(json.dumps(m3, ensure_ascii=False, indent=2), encoding="utf-8")

    uv_path = SCRATCH / "hiyori_uv_map.json"
    drawables = json.loads(uv_path.read_text(encoding="utf-8"))["drawables"] if uv_path.exists() else []

    # --- texture_00.png: Hair -> Terracotta-Orange, Eyes -> Golden-Amber, Hair ribbons -> Charcoal ---
    t0_path = dst / "Hiyori.2048" / "texture_00.png"
    im0 = Image.open(t0_path).convert("RGBA")
    arr0 = np.array(im0)

    if drawables:
        hair_mask = build_part_mask(
            drawables,
            lambda d: d.get("tex", 0) == 0 and any(k in d["part"] for k in ("Hair", "Brow", "Skinning", "Part2", "Part3", "Part4")),
            dilate=5,
        ) & (arr0[:, :, 3] > 0)
        # Strictly exclude face/neck/ear/mouth/eye skin islands!
        skin_excl = build_part_mask(
            drawables,
            lambda d: d.get("tex", 0) == 0 and d["part"] in ("PartFace", "PartEar", "PartNeck", "PartMouth", "PartCheek", "PartNose"),
            dilate=3,
        )
        hair_mask = hair_mask & (~skin_excl)
    else:
        hair_mask = np.zeros(arr0.shape[:2], dtype=bool)
        hair_mask[:, 620:] = arr0[:, 620:, 3] > 0

    hr, hg, hb = arr0[hair_mask, 0].astype(np.float32), arr0[hair_mask, 1].astype(np.float32), arr0[hair_mask, 2].astype(np.float32)
    hlum = 0.299 * hr + 0.587 * hg + 0.114 * hb
    hsat = np.maximum(np.maximum(hr, hg), hb) - np.minimum(np.minimum(hr, hg), hb)
    # Exclude bright pure-red hair ribbons (we'll turn those charcoal below!)
    is_ribbon = (hr > hg + 45) & (hr > hb + 40) & (hsat > 65)
    is_hair_px = ~is_ribbon
    ln = np.clip((hlum - 32.0) / 185.0, 0.0, 1.0)
    # Rich warm smooth Anthropic terracotta-orange (#a84f30 shadow -> #df7e59 base -> #f6b696 highlight)
    tr = 158.0 + ln * 92.0
    tg = 78.0 + ln * 108.0
    tb = 48.0 + ln * 86.0
    m_h = (is_hair_px & (hlum > 24.0)).astype(np.float32)
    # Soften dark shadow hair strokes instead of crushing to pitch black!
    is_mid = (hlum < 95.0) & is_hair_px
    arr0[hair_mask, 0] = np.clip(hr * (1 - m_h) + tr * m_h, 0, 255).astype(np.uint8)
    arr0[hair_mask, 1] = np.clip(hg * (1 - m_h) + tg * m_h, 0, 255).astype(np.uint8)
    arr0[hair_mask, 2] = np.clip(hb * (1 - m_h) + tb * m_h, 0, 255).astype(np.uint8)

    # Red hair/neck ribbons anywhere on texture_00 -> refined charcoal-black (#1e1f26)
    all_vis = arr0[:, :, 3] > 20
    ar0, ag0, ab0 = arr0[:, :, 0].astype(np.float32), arr0[:, :, 1].astype(np.float32), arr0[:, :, 2].astype(np.float32)
    rib_global = all_vis & (ar0 > ag0 + 52) & (ar0 > ab0 + 48) & (ag0 < 120)
    # Avoid touching mouth interior (mouth sits at x < 160, y ~ 980..1150)
    rib_global[940:1200, :220] = False
    if rib_global.any():
        rlum = np.clip((0.299 * ar0 + 0.587 * ag0 + 0.114 * ab0) / 190.0, 0.2, 1.0)
        arr0[rib_global, 0] = np.clip(24 + rlum[rib_global] * 28, 0, 255).astype(np.uint8)
        arr0[rib_global, 1] = np.clip(25 + rlum[rib_global] * 28, 0, 255).astype(np.uint8)
        arr0[rib_global, 2] = np.clip(32 + rlum[rib_global] * 34, 0, 255).astype(np.uint8)

    # Only apply clean smooth terracotta tint to ALL non-ribbon hair pixels on texture_00 (excluding skin left column x < 610)
    # (Prevents black patches from hard thresholding Hiyori's brown-grey midtones!)
    arr0_all = arr0.copy()
    if not drawables:
        h_box = np.zeros(arr0.shape[:2], dtype=bool)
        h_box[:, 615:] = arr0[:, 615:, 3] > 20
        # Also catch Hiyori's ahoge at top center (y < 140, x=500..620)
        h_box[:150, 500:620] = arr0[:150, 500:620, 3] > 20
        r0 = arr0_all[h_box, 0].astype(np.float32)
        g0 = arr0_all[h_box, 1].astype(np.float32)
        b0 = arr0_all[h_box, 2].astype(np.float32)
        l0 = 0.299 * r0 + 0.587 * g0 + 0.114 * b0
        ln0 = np.clip(l0 / 215.0, 0.0, 1.0)
        # Smoothly warm every hair strand from brown-grey to Anthropic terracotta-orange (keep dark outlines crisp!)
        arr0[h_box, 0] = np.clip(np.maximum(r0, 72 + ln0 * 180), 0, 255).astype(np.uint8)
        arr0[h_box, 1] = np.clip(38 + ln0 * 142, 0, 255).astype(np.uint8)
        arr0[h_box, 2] = np.clip(26 + ln0 * 104, 0, 255).astype(np.uint8)

    # Irises (exact region around Hiyori's two irises on texture_00: x=80..480, y=800..1040)
    iris_box = np.zeros(arr0.shape[:2], dtype=bool)
    iris_box[800:1040, 80:480] = True
    iris_m = iris_box & all_vis & ((ab0 > ar0 + 8) | (hlum_g := (0.299 * ar0 + 0.587 * ag0 + 0.114 * ab0) < 120))
    # Only recolor saturated blueish/grey iris pixels (keep white highlights & black lashes crisp)
    iris_sat = np.maximum(np.maximum(ar0, ag0), ab0) - np.minimum(np.minimum(ar0, ag0), ab0)
    iris_target = iris_box & all_vis & (ab0 > ar0 + 10) & (iris_sat > 14) & (hlum_g > 38)
    if iris_target.any():
        iln = np.clip(hlum_g[iris_target] / 180.0, 0.0, 1.0)
        arr0[iris_target, 0] = np.clip(145 + iln * 108, 0, 255).astype(np.uint8)
        arr0[iris_target, 1] = np.clip(74 + iln * 126, 0, 255).astype(np.uint8)
        arr0[iris_target, 2] = np.clip(34 + iln * 62, 0, 255).astype(np.uint8)

    Image.fromarray(arr0, "RGBA").save(t0_path)

    # --- texture_01.png: Cream cardigan -> scholarly Charcoal-Black (#22232c), blue collar ribbon -> Terracotta ---
    t1_path = dst / "Hiyori.2048" / "texture_01.png"
    im1 = Image.open(t1_path).convert("RGBA")
    arr1 = np.array(im1)
    h1, w1, _ = arr1.shape
    a1 = arr1[:, :, 3] > 20
    r1, g1, b1 = arr1[:, :, 0].astype(np.float32), arr1[:, :, 1].astype(np.float32), arr1[:, :, 2].astype(np.float32)
    l1 = 0.299 * r1 + 0.587 * g1 + 0.114 * b1
    s1 = np.maximum(np.maximum(r1, g1), b1) - np.minimum(np.minimum(r1, g1), b1)

    # Cardigan body (left column x=0..640, y=0..1180) + cream sleeves (right region x=1180..2048, y=0..2048)
    # Exclude white inner blouse triangle in upper center of cardigan (low saturation bright cool white)
    card_zone = np.zeros((h1, w1), dtype=bool)
    card_zone[:1190, :640] = True
    card_zone[420:, 1320:] = True
    card_zone[:720, 1200:] = True
    is_cream_knit = card_zone & a1 & (r1 > b1 + 14) & (l1 > 120)
    # Preserve gold buttons inside cardigan? Keep tiny bright yellow dots or just shift gracefully to dark brass/charcoal!
    if is_cream_knit.any():
        kn = np.clip((l1[is_cream_knit] - 120.0) / 120.0, 0.0, 1.0)
        arr1[is_cream_knit, 0] = np.clip(28 + kn * 44, 0, 255).astype(np.uint8)
        arr1[is_cream_knit, 1] = np.clip(29 + kn * 44, 0, 255).astype(np.uint8)
        arr1[is_cream_knit, 2] = np.clip(36 + kn * 50, 0, 255).astype(np.uint8)

    # Blue chest/collar ribbons (lower left x=0..960, y=1400..2048) -> Anthropic terracotta-orange (#d97757)
    rib_zone = np.zeros((h1, w1), dtype=bool)
    rib_zone[1400:, :960] = True
    is_blue_rib = rib_zone & a1 & (b1 > r1 + 22) & (s1 > 28)
    if is_blue_rib.any():
        rn = np.clip(l1[is_blue_rib] / 210.0, 0.25, 1.0)
        arr1[is_blue_rib, 0] = np.clip(185 + rn * 65, 0, 255).astype(np.uint8)
        arr1[is_blue_rib, 1] = np.clip(88 + rn * 62, 0, 255).astype(np.uint8)
        arr1[is_blue_rib, 2] = np.clip(58 + rn * 40, 0, 255).astype(np.uint8)

    Image.fromarray(arr1, "RGBA").save(t1_path)
    print(f"[OK] Built distinct {dst / 'Claude.model3.json'} (Hiyori.moc3 Terracotta Literary Ojou-sama)")


def main() -> None:
    make_codex_horns(HALO_DIR / "horns_codex.png")
    make_claude_flower(HALO_DIR / "flower_claude.png")
    build_antigravity_mao()
    build_codex_rice()
    build_claude_hiyori()


if __name__ == "__main__":
    main()
