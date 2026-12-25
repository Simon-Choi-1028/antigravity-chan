"""
Generate unified seamless 320x200 transparent RGBA bust showcase `thumb.png` files
for all 7 2D rigs (`antigravity-a/b`, `codex-a/b`, `claude-a/b`, `hisui-tenya`)
and normalize the 3 Fubuki Live2D thumbnails (`fubuki-live2d`, `fubuki-glasses-live2d`,
`fubuki-kurokami-live2d`) to transparent RGBA with ZERO inner dark square border seam!
(The 3 `toon3d` models get genuine cel-shaded 3D WebGL snapshots during QA/startup.)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

MODELS = Path(__file__).resolve().parent.parent / "models"
OUT_W, OUT_H = 320, 200

TWO_D_IDS = [
    "antigravity-a",
    "antigravity-b",
    "codex-a",
    "codex-b",
    "claude-a",
    "claude-b",
    "hisui-tenya",
]
FUBUKI_IDS = [
    "fubuki-live2d",
    "fubuki-glasses-live2d",
    "fubuki-kurokami-live2d",
]


def _composite_2d_bust(cid: str) -> Image.Image:
    p_dir = MODELS / cid / "parts"
    rig = json.loads((MODELS / cid / "rig.json").read_text(encoding="utf-8"))
    w = int(rig.get("width", 720))
    h = int(rig.get("height", 1080))
    full = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for fn in (
        "tail.png", "hagoromo.png", "back_hair.png", "leg_l.png", "leg_r.png",
        "torso.png", "arm_r.png", "forearm_r.png",
        "eye_whites.png", "iris_l.png", "iris_r.png", "head_face.png",
        "side_hair_l.png", "side_hair_r.png", "crown_acc.png",
        "arm_l.png", "forearm_l.png", "halo_own.png",
    ):
        fp = p_dir / fn
        if fp.exists():
            full.alpha_composite(Image.open(fp).convert("RGBA"))

    # Find exact top of head/halo/horns and frame face + shoulders generously inside 320x200!
    arr = np.array(full)
    ys, xs = np.where(arr[..., 3] > 32)
    y_top = max(0, int(ys.min()) - 6)
    eye_y = float(rig.get("face", {}).get("eyeL", [0.46, 0.17])[1]) * h
    y_bot = min(h, int(max(eye_y + 168, y_top + 310)))
    x_mid = w // 2
    crop_h = y_bot - y_top
    crop_w = int(round(crop_h * (OUT_W / OUT_H)))
    x0 = max(0, x_mid - crop_w // 2)
    x1 = min(w, x0 + crop_w)
    if (x1 - x0) < crop_w:
        x0 = max(0, x1 - crop_w)

    cropped = full.crop((x0, y_top, x1, y_bot))
    sc = min((OUT_W - 12) / cropped.width, (OUT_H - 4) / cropped.height)
    nw = max(1, int(round(cropped.width * sc)))
    nh = max(1, int(round(cropped.height * sc)))
    res = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (OUT_W, OUT_H), (0, 0, 0, 0))
    out.alpha_composite(res, ((OUT_W - nw) // 2, OUT_H - nh))
    return out


def _clean_fubuki_thumb(cid: str) -> Image.Image:
    src = MODELS / cid / "thumb.png"
    im = Image.open(src).convert("RGBA")
    arr = np.array(im)
    a = arr[..., 3]
    # If already transparent, keep alpha; else flood-remove corner-matched flat dark backdrop
    if (a < 32).mean() < 0.05:
        rgb = arr[..., :3].astype(np.float32)
        bg = np.median(np.concatenate([rgb[0, :12], rgb[0, -12:]], axis=0), axis=0)
        dist = np.linalg.norm(rgb - bg[None, None, :], axis=2)
        bg_cand = dist < 14.0
        lbl, _ = ndimage.label(bg_cand)
        border = set(np.unique(lbl[0, :])) | set(np.unique(lbl[:, 0])) | set(np.unique(lbl[:, -1]))
        border.discard(0)
        outer = np.isin(lbl, list(border))
        new_a = np.where(outer, 0, 255).astype(np.uint8)
        arr[..., 3] = new_a
        im = Image.fromarray(arr, "RGBA")

    arr2 = np.array(im)
    ys, xs = np.where(arr2[..., 3] > 32)
    if len(ys) > 0:
        im = im.crop((max(0, int(xs.min()) - 4), max(0, int(ys.min()) - 4), min(im.width, int(xs.max()) + 5), min(im.height, int(ys.max()) + 5)))
    sc = min((OUT_W - 12) / im.width, (OUT_H - 4) / im.height)
    nw = max(1, int(round(im.width * sc)))
    nh = max(1, int(round(im.height * sc)))
    res = im.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (OUT_W, OUT_H), (0, 0, 0, 0))
    out.alpha_composite(res, ((OUT_W - nw) // 2, OUT_H - nh))
    return out


def main() -> None:
    for cid in TWO_D_IDS:
        out = _composite_2d_bust(cid)
        dst = MODELS / cid / "thumb.png"
        out.save(dst)
        print(f"[OK] 2D bust thumb -> {dst} ({out.size})")
    for cid in FUBUKI_IDS:
        out = _clean_fubuki_thumb(cid)
        dst = MODELS / cid / "thumb.png"
        out.save(dst)
        print(f"[OK] Live2D bust thumb -> {dst} ({out.size})")


if __name__ == "__main__":
    main()
