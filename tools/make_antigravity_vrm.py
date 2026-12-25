"""
Build custom CC0-based 3D VRM "Antigravity-chan" from models/vita-vrm/model.vrm.

Re-grades embedded PNG textures (keeping skin untouched) and appends the new
PNGs to the end of the GLB BIN chunk (4-byte aligned) so 100% of original VRM0
humanoid bones, finger rigging, MToon shaders, blendshapes, and 18 SpringBone
physics chains stay bit-for-bit intact.

Usage:
  .venv\\Scripts\\python.exe tools/make_antigravity_vrm.py
"""
from __future__ import annotations

import io
import json
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SRC_VRM = ROOT / "models" / "vita-vrm" / "model.vrm"
DST_DIR = ROOT / "models" / "antigravity-vrm"
DST_VRM = DST_DIR / "model.vrm"


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()


def _pad4(data: bytes, fill: bytes = b"\x00") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + fill * (4 - rem)


def _draw_star4(draw: ImageDraw.ImageDraw, cx: float, cy: float, r_outer: float, r_inner: float, fill: tuple[int, int, int, int]) -> None:
    pts = []
    for k in range(8):
        angle = k * (np.pi / 4.0) - (np.pi / 2.0)
        r = r_outer if k % 2 == 0 else r_inner
        pts.append((cx + np.cos(angle) * r, cy + np.sin(angle) * r))
    draw.polygon(pts, fill=fill)


def _regrade_iris_half(half_rgba: np.ndarray) -> np.ndarray:
    """Map an iris half to deep-navy -> cobalt -> glowing aqua-cyan -> ice-white."""
    out = half_rgba.copy()
    rgb = half_rgba[..., :3].astype(np.float32)
    alpha = half_rgba[..., 3]
    lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0

    # Smooth piecewise gradient stops (t, R, G, B)
    stops = [
        (0.00, 16.0, 28.0, 78.0),
        (0.28, 20.0, 72.0, 178.0),
        (0.55, 24.0, 138.0, 242.0),
        (0.78, 56.0, 238.0, 255.0),
        (1.00, 198.0, 255.0, 255.0),
    ]
    ts = np.array([s[0] for s in stops], dtype=np.float32)
    rs = np.array([s[1] for s in stops], dtype=np.float32)
    gs = np.array([s[2] for s in stops], dtype=np.float32)
    bs = np.array([s[3] for s in stops], dtype=np.float32)

    lum_c = np.clip(lum, 0.0, 1.0)
    r = np.interp(lum_c, ts, rs)
    g = np.interp(lum_c, ts, gs)
    b = np.interp(lum_c, ts, bs)

    mask = alpha > 5
    out[..., 0][mask] = np.clip(r[mask], 0, 255).astype(np.uint8)
    out[..., 1][mask] = np.clip(g[mask], 0, 255).astype(np.uint8)
    out[..., 2][mask] = np.clip(b[mask], 0, 255).astype(np.uint8)
    return out


def regrade_iris(img: Image.Image) -> Image.Image:
    """Symmetrical starry aqua-cyan irises with 4-point diamond star highlights."""
    arr = np.array(img.convert("RGBA"))
    h, w, _ = arr.shape
    half_w = w // 2

    # Build symmetrical base from left half (x < half_w) mirrored to right half
    left_src = arr[:, :half_w, :]
    right_src = arr[:, half_w:, :]
    # Pick whichever half has more non-empty iris coverage as the base template
    if int((left_src[..., 3] > 20).sum()) >= int((right_src[..., 3] > 20).sum()):
        base_l = _regrade_iris_half(left_src)
        base_r = np.ascontiguousarray(base_l[:, ::-1, :])
    else:
        base_r = _regrade_iris_half(right_src)
        base_l = np.ascontiguousarray(base_r[:, ::-1, :])

    # Keep right half alpha mask only if it had pixels so UV framing stays exact
    merged = np.concatenate([base_l, base_r], axis=1)
    res = Image.fromarray(merged, mode="RGBA")
    draw = ImageDraw.Draw(res, "RGBA")

    # Add crisp 4-point diamond star highlights in each half's iris bbox
    for x0, x1 in ((0, half_w), (half_w, w)):
        sub = merged[:, x0:x1, 3]
        ys, xs = np.where(sub > 80)
        if len(xs) < 20:
            continue
        bx0, bx1 = int(xs.min()) + x0, int(xs.max()) + x0
        by0, by1 = int(ys.min()), int(ys.max())
        bw = max(1, bx1 - bx0)
        bh = max(1, by1 - by0)
        cx = (bx0 + bx1) / 2.0
        cy = (by0 + by1) / 2.0

        # Primary lower-inner white-cyan 4-point star
        inward = 1.0 if x0 == 0 else -1.0
        sx = cx + inward * bw * 0.14
        sy = cy + bh * 0.18
        r_big = max(12.0, min(bw, bh) * 0.16)
        _draw_star4(draw, sx, sy, r_big * 1.25, r_big * 0.38, (130, 248, 255, 190))
        _draw_star4(draw, sx, sy, r_big, r_big * 0.28, (255, 255, 255, 255))

        # Secondary tiny upper-outer sparkle
        sx2 = cx - inward * bw * 0.18
        sy2 = cy - bh * 0.19
        r_sm = max(7.0, min(bw, bh) * 0.08)
        _draw_star4(draw, sx2, sy2, r_sm, r_sm * 0.30, (240, 253, 255, 240))

    return res


def regrade_eye_highlight(img: Image.Image) -> Image.Image:
    """Shift warm yellow eye highlights to crisp cool ice-white."""
    arr = np.array(img.convert("RGBA"))
    rgb = arr[..., :3].astype(np.float32)
    alpha = arr[..., 3]
    lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0
    m = alpha > 5
    arr[..., 0][m] = np.clip(lum[m] * 246.0, 0, 255).astype(np.uint8)
    arr[..., 1][m] = np.clip(lum[m] * 253.0, 0, 255).astype(np.uint8)
    arr[..., 2][m] = np.clip(lum[m] * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def regrade_outfit(img: Image.Image) -> Image.Image:
    """Re-grade Vita dress/top to crisp white / electric violet / neon cyan / navy."""
    arr = np.array(img.convert("RGBA"))
    rgb = arr[..., :3].astype(np.float32)
    alpha = arr[..., 3]
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    sat = maxc - minc
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    out_r, out_g, out_b = r.copy(), g.copy(), b.copy()

    # 1. Low-saturation bright pixels -> crisp techwear white (#f5f7ff)
    m_white = (lum > 185) & (sat < 42)
    t_w = np.clip((lum - 185.0) / 70.0, 0.0, 1.0)
    out_r[m_white] = (232 + 17 * t_w)[m_white]
    out_g[m_white] = (236 + 15 * t_w)[m_white]
    out_b[m_white] = (252 + 3 * t_w)[m_white]

    # 2. Saturated teal/cyan/greenish pixels -> violet midtones + neon cyan highlights
    m_teal = (sat >= 35) & ((g > r + 4) | (b > r + 4))
    t_hi = np.clip((lum - 148.0) / 48.0, 0.0, 1.0)
    shade = np.clip(lum / 205.0, 0.42, 1.12)
    # Violet (#7c5cff) -> Neon Cyan (#32ecff)
    vr, vg, vb = 124.0 * shade, 92.0 * shade, 255.0 * np.clip(shade * 1.06, 0.52, 1.0)
    cr, cg, cb = 50.0, 236.0, 255.0
    tr = vr * (1.0 - t_hi) + cr * t_hi
    tg = vg * (1.0 - t_hi) + cg * t_hi
    tb = vb * (1.0 - t_hi) + cb * t_hi
    out_r[m_teal] = tr[m_teal]
    out_g[m_teal] = tg[m_teal]
    out_b[m_teal] = tb[m_teal]

    # 3. Dark neutral pixels -> deep space-navy (#1c2240)
    m_dark = (lum < 125) & (sat < 45)
    t_d = np.clip(lum / 125.0, 0.25, 1.0)
    out_r[m_dark] = (28.0 * t_d + 10.0)[m_dark]
    out_g[m_dark] = (34.0 * t_d + 12.0)[m_dark]
    out_b[m_dark] = (64.0 * t_d + 24.0)[m_dark]

    out = arr.copy()
    vis = alpha > 0
    out[..., 0][vis] = np.clip(out_r[vis], 0, 255).astype(np.uint8)
    out[..., 1][vis] = np.clip(out_g[vis], 0, 255).astype(np.uint8)
    out[..., 2][vis] = np.clip(out_b[vis], 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def regrade_hair_back(img: Image.Image) -> Image.Image:
    """Brighten back hair slightly to cool platinum-silver."""
    arr = np.array(img.convert("RGBA"))
    rgb = arr[..., :3].astype(np.float32)
    alpha = arr[..., 3]
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    b_lum = np.clip(lum * 1.18 + 18.0, 0.0, 255.0)
    m = alpha > 0
    arr[..., 0][m] = np.clip(b_lum[m] * 0.97, 0, 255).astype(np.uint8)
    arr[..., 1][m] = np.clip(b_lum[m] * 0.985, 0, 255).astype(np.uint8)
    arr[..., 2][m] = np.clip(b_lum[m] * 1.03, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def regrade_hair_inner_gradient(img: Image.Image) -> Image.Image:
    """Luminous violet (#8b5cf6) upper -> neon cyan (#34ebff) lower gradient."""
    arr = np.array(img.convert("RGBA"))
    h, w, _ = arr.shape
    rgb = arr[..., :3].astype(np.float32)
    alpha = arr[..., 3]
    lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0
    # Modulate gradient lightly with source texture detail so strand shading stays crisp
    detail = np.clip(lum * 0.85 + 0.35, 0.42, 1.18)

    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    gr = 139.0 * (1.0 - y) + 52.0 * y
    gg = 92.0 * (1.0 - y) + 235.0 * y
    gb = 246.0 * (1.0 - y) + 255.0 * y

    m = alpha > 0
    arr[..., 0][m] = np.clip((gr * detail)[m], 0, 255).astype(np.uint8)
    arr[..., 1][m] = np.clip((gg * detail)[m], 0, 255).astype(np.uint8)
    arr[..., 2][m] = np.clip((gb * detail)[m], 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def build() -> None:
    raw = SRC_VRM.read_bytes()
    magic, version, length = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67 and version == 2, f"Unexpected GLB header: {hex(magic)} v{version}"

    json_len, json_type = struct.unpack_from("<II", raw, 12)
    assert json_type == 0x4E4F534A, "Missing JSON chunk"
    gltf = json.loads(raw[20 : 20 + json_len].decode("utf-8"))

    bin_hdr_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", raw, bin_hdr_off)
    assert bin_type == 0x004E4942, "Missing BIN chunk"
    orig_bin = raw[bin_hdr_off + 8 : bin_hdr_off + 8 + bin_len]

    bvs = gltf["bufferViews"]
    imgs = gltf["images"]

    def read_img(idx: int) -> Image.Image:
        bv = bvs[imgs[idx]["bufferView"]]
        start = bv.get("byteOffset", 0)
        end = start + bv["byteLength"]
        return Image.open(io.BytesIO(orig_bin[start:end])).convert("RGBA")

    replacements = {
        9: regrade_iris(read_img(9)),
        10: regrade_eye_highlight(read_img(10)),
        17: regrade_outfit(read_img(17)),
        19: regrade_hair_back(read_img(19)),
        25: regrade_hair_inner_gradient(read_img(25)),
        26: regrade_hair_inner_gradient(read_img(26)),
    }

    # Append modified PNG bytes to the END of BIN chunk (4-byte aligned)
    # so zero original mesh/morph/bone accessor offsets can be disturbed.
    new_bin = bytearray(_pad4(orig_bin, b"\x00"))
    for idx, im in replacements.items():
        png = _png_bytes(im)
        offset = len(new_bin)
        new_bin.extend(_pad4(png, b"\x00"))
        bv_idx = imgs[idx]["bufferView"]
        bvs[bv_idx]["byteOffset"] = offset
        bvs[bv_idx]["byteLength"] = len(png)
        print(f"  patched image[{idx}] ({imgs[idx].get('name')}): {im.size}, {len(png):,} bytes @ {offset}")

    gltf["buffers"][0]["byteLength"] = len(new_bin)

    # Update VRM0 MToon material colors & metadata
    vrm_ext = gltf.get("extensions", {}).get("VRM", {})
    mps = vrm_ext.get("materialProperties", [])
    if len(mps) > 14:
        mps[10].setdefault("vectorProperties", {})["_ShadeColor"] = [0.76, 0.78, 0.95, 1.0]
        mps[12].setdefault("vectorProperties", {})["_Color"] = [0.97, 0.98, 1.0, 1.0]
        mps[12]["vectorProperties"]["_ShadeColor"] = [0.80, 0.83, 0.96, 1.0]
        mps[13].setdefault("vectorProperties", {})["_Color"] = [0.97, 0.98, 1.0, 1.0]
        mps[13]["vectorProperties"]["_ShadeColor"] = [0.80, 0.83, 0.96, 1.0]
        mps[14].setdefault("vectorProperties", {})["_Color"] = [0.88, 0.86, 1.0, 1.0]
        mps[14]["vectorProperties"]["_ShadeColor"] = [0.35, 0.78, 0.98, 1.0]
    if "meta" in vrm_ext:
        vrm_ext["meta"]["title"] = "Antigravity-chan ( Vita CC0 Custom )"

    json_bytes = _pad4(json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), b" ")
    bin_bytes = _pad4(bytes(new_bin), b"\x00")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)

    DST_DIR.mkdir(parents=True, exist_ok=True)
    with DST_VRM.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total_len))
        f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        f.write(struct.pack("<II", len(bin_bytes), 0x004E4942))
        f.write(bin_bytes)

    print(f"Wrote {DST_VRM} ({total_len:,} bytes; src was {len(raw):,} bytes)")


if __name__ == "__main__":
    build()
