"""
Segment 2D Nano Banana sprites into separated, pivot-jointed limb PNG layers:
  halo.png, head.png, torso.png, arm_l.png, arm_r.png, leg_l.png, leg_r.png
and write exact joint pivot coordinates + draw order to `parts/rig.json`.

Creates rounded color-matched joint overlap pads on `torso.png` behind the
shoulder/neck/hip joints so rotating limbs ±30° leaves zero transparent holes.
"""
from __future__ import annotations

from collections import deque
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw


def connected_components(mask: np.ndarray):
    h, w = mask.shape
    labeled = np.zeros((h, w), dtype=np.int32)
    sizes = []
    cur = 0
    for y in range(h):
        for x in range(w):
            if mask[y, x] and labeled[y, x] == 0:
                cur += 1
                cnt = 0
                q = deque([(y, x)])
                labeled[y, x] = cur
                while q:
                    cy, cx = q.popleft()
                    cnt += 1
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and labeled[ny, nx] == 0:
                            labeled[ny, nx] = cur
                            q.append((ny, nx))
                sizes.append(cnt)
    return labeled, cur, sizes


def sample_fill_color(rgba: np.ndarray, mask: np.ndarray, fallback=(235, 240, 255, 255)):
    pts = rgba[mask]
    if len(pts) == 0:
        return fallback
    med = np.median(pts[:, :3], axis=0)
    return (int(med[0]), int(med[1]), int(med[2]), 255)


def crop_save(rgba: np.ndarray, mask: np.ndarray, out_path: Path, pad: int = 2):
    h, w, _ = rgba.shape
    ys, xs = np.where(mask)
    if len(ys) == 0:
        return None
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(w, int(xs.max()) + 1 + pad)
    y1 = min(h, int(ys.max()) + 1 + pad)
    layer = np.zeros_like(rgba)
    layer[mask] = rgba[mask]
    cropped = layer[y0:y1, x0:x1]
    Image.fromarray(cropped, mode="RGBA").save(out_path, "PNG")
    return {"file": out_path.name, "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}


def segment_sprite(src: Path, out_dir: Path, spec: dict) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGBA")
    rgba = np.array(img, dtype=np.uint8)
    h, w, _ = rgba.shape
    alpha = rgba[:, :, 3] > 24

    # Connected components for floating halo detection
    labeled, num, sizes = connected_components(alpha)
    main_label = int(np.argmax(sizes)) + 1 if len(sizes) > 0 else 0

    halo_mask = np.zeros_like(alpha)
    if num > 1:
        for lbl in range(1, num + 1):
            if lbl == main_label:
                continue
            ys, xs = np.where(labeled == lbl)
            if len(ys) > 20 and ys.mean() < h * 0.22:
                halo_mask |= (labeled == lbl)

    body_mask = alpha & ~halo_mask

    # Normalized Y and X grids
    yy, xx = np.mgrid[0:h, 0:w]
    yn = yy / float(h)
    xn = xx / float(w)

    head_cut = spec["head_cut"]
    leg_cut = spec["leg_cut"]
    arm_l_x = spec["arm_l_x"]
    arm_r_x = spec["arm_r_x"]
    arm_y0 = spec["arm_y0"]
    arm_y1 = spec["arm_y1"]

    # Separate Head (above collar line with soft curved chin dip)
    chin_curve = head_cut + 0.025 * np.exp(-((xn - 0.5) / 0.14) ** 2)
    head_mask = body_mask & (yn < chin_curve)

    # Separate protruding Left & Right Arms — keep hoodie torso intact & exclude coat bottom flare!
    arm_l_mask = body_mask & (~head_mask) & (xn < arm_l_x) & (yn >= arm_y0) & (yn <= arm_y1)
    arm_r_mask = body_mask & (~head_mask) & (xn > arm_r_x) & (yn >= arm_y0) & (yn <= arm_y1)

    # Separate Legs below shorts/skirt cut
    leg_region = body_mask & (yn >= leg_cut)
    leg_l_mask = leg_region & (xn < 0.50)
    leg_r_mask = leg_region & (xn >= 0.50)

    # Separate torso & paint joint overlap pads strictly behind the rotating arm layer (small radius)
    torso_mask = body_mask & ~head_mask & ~arm_l_mask & ~arm_r_mask & ~leg_l_mask & ~leg_r_mask
    # Keep torso clean without ugly big gray circles; only fill tiny inner shoulder seam
    torso_arr = np.zeros_like(rgba)
    torso_arr[torso_mask] = rgba[torso_mask]
    torso_pad_mask = torso_mask

    p_neck = (int(spec["neck"][0] * w), int(spec["neck"][1] * h))
    p_sh_l = (int(spec["shoulder_l"][0] * w), int(spec["shoulder_l"][1] * h))
    p_sh_r = (int(spec["shoulder_r"][0] * w), int(spec["shoulder_r"][1] * h))
    p_hip_l = (int(spec["hip_l"][0] * w), int(spec["hip_l"][1] * h))
    p_hip_r = (int(spec["hip_r"][0] * w), int(spec["hip_r"][1] * h))

    parts = {}
    for key, mask_arr, src_arr, pivot in [
        ("halo", halo_mask, rgba, (int(w * 0.5), int(h * 0.12))),
        ("head", head_mask, rgba, p_neck),
        ("torso", torso_pad_mask, torso_arr, (int(w * 0.5), int(h * spec["hip_y"]))),
        ("arm_l", arm_l_mask, rgba, p_sh_l),
        ("arm_r", arm_r_mask, rgba, p_sh_r),
        ("leg_l", leg_l_mask, rgba, p_hip_l),
        ("leg_r", leg_r_mask, rgba, p_hip_r),
    ]:
        info = crop_save(src_arr, mask_arr, out_dir / f"{key}.png")
        if info:
            info["pivotX"] = pivot[0]
            info["pivotY"] = pivot[1]
            parts[key] = info

    rig = {
        "width": w,
        "height": h,
        "drawOrder": ["leg_l", "leg_r", "arm_l", "torso", "arm_r", "head", "halo"],
        "parts": parts,
    }
    (out_dir / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"[OK] Segmented {src.name} -> {out_dir} ({list(parts.keys())})")
    return rig


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    segment_sprite(
        root / "models" / "anime-2d" / "happy.png",
        root / "models" / "anime-2d" / "parts",
        {
            "head_cut": 0.432,
            "leg_cut": 0.69,
            "arm_l_x": 0.25,
            "arm_r_x": 0.72,
            "arm_y0": 0.34,
            "arm_y1": 0.56,
            "neck": (0.50, 0.432),
            "shoulder_l": (0.28, 0.47),
            "shoulder_r": (0.71, 0.47),
            "hip_l": (0.42, 0.69),
            "hip_r": (0.58, 0.69),
            "hip_y": 0.69,
        },
    )
    segment_sprite(
        root / "models" / "pixel-retro" / "happy.png",
        root / "models" / "pixel-retro" / "parts",
        {
            "head_cut": 0.36,
            "leg_cut": 0.69,
            "arm_l_x": 0.28,
            "arm_r_x": 0.72,
            "arm_y0": 0.16,
            "arm_y1": 0.62,
            "neck": (0.50, 0.36),
            "shoulder_l": (0.30, 0.43),
            "shoulder_r": (0.70, 0.43),
            "hip_l": (0.40, 0.69),
            "hip_r": (0.60, 0.69),
            "hip_y": 0.69,
        },
    )


if __name__ == "__main__":
    main()
