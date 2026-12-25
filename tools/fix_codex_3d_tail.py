"""
Fix `codex-3d` dragon tail skinning in `walk.glb` and `rig.glb`:
Below the skirt (`y < 0.78`), Meshy auto-weighted the isolated dragon-tail mesh component
(805 welded verts) to `mixamorig:LeftUpLeg` / `mixamorig:LeftLeg`, causing the tail to swing
between her shins during stride. This script cleanly reassigns that tail component (plus a
smooth 3-ring topological blend at the tail root `y in [0.76, 0.86], z < -0.04`) to
`mixamorig:Hips` so the tail trails naturally behind her skirt!
"""
from __future__ import annotations

import json
import struct
from collections import deque
from pathlib import Path

import numpy as np

MODELS = Path(__file__).resolve().parent.parent / "models" / "codex-3d"


def _read_acc_view(buf: bytearray, j: dict, acc_idx: int) -> tuple[np.ndarray, int, int, np.dtype, int]:
    acc = j["accessors"][acc_idx]
    bv = j["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cnt = int(acc["count"])
    ctype = {5126: np.float32, 5123: np.uint16, 5121: np.uint8, 5125: np.uint32}[acc["componentType"]]
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
    item_sz = np.dtype(ctype).itemsize * ncomp
    stride = int(bv.get("byteStride", item_sz))
    raw = np.frombuffer(buf, dtype=np.uint8, count=stride * cnt, offset=off)
    if stride == item_sz:
        return np.frombuffer(buf, dtype=ctype, count=cnt * ncomp, offset=off).reshape(cnt, ncomp), off, stride, np.dtype(ctype), ncomp
    arr = np.lib.stride_tricks.as_strided(raw, shape=(cnt, item_sz), strides=(stride, 1)).copy()
    return arr.view(ctype).reshape(cnt, ncomp), off, stride, np.dtype(ctype), ncomp


def fix_glb(path: Path) -> None:
    data = path.read_bytes()
    magic, ver, total_len = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF", f"Not a GLB: {path}"
    pos_ptr = 12
    j_len, j_type = struct.unpack_from("<II", data, pos_ptr)
    assert j_type == 0x4E4F534A
    j_bytes = data[pos_ptr + 8 : pos_ptr + 8 + j_len]
    j = json.loads(j_bytes.decode("utf-8"))
    pos_ptr += 8 + j_len
    b_len, b_type = struct.unpack_from("<II", data, pos_ptr)
    assert b_type == 0x004E4942
    bin_buf = bytearray(data[pos_ptr + 8 : pos_ptr + 8 + b_len])

    skin = j["skins"][0]
    joint_names = [j["nodes"][nid].get("name", str(nid)) for nid in skin["joints"]]
    hips_idx = joint_names.index("mixamorig:Hips")

    prim = j["meshes"][0]["primitives"][0]
    pos_arr, _, _, _, _ = _read_acc_view(bin_buf, j, prim["attributes"]["POSITION"])
    j_arr, j_off, j_stride, j_dt, j_nc = _read_acc_view(bin_buf, j, prim["attributes"]["JOINTS_0"])
    w_arr, w_off, w_stride, w_dt, w_nc = _read_acc_view(bin_buf, j, prim["attributes"]["WEIGHTS_0"])
    idx_arr, _, _, _, _ = _read_acc_view(bin_buf, j, prim["indices"])
    tris_orig = idx_arr.ravel().reshape(-1, 3)

    # Ensure writable copies
    j_new = np.array(j_arr, copy=True)
    w_new = np.array(w_arr, copy=True).astype(np.float32)

    # Weld coincident UV-split vertices to identify topological components & rings
    quant = np.round(pos_arr * 2000).astype(np.int32)
    _, inv = np.unique(quant, axis=0, return_inverse=True)
    n_u = int(inv.max()) + 1
    u_pos = np.zeros((n_u, 3), dtype=np.float32)
    u_pos[inv] = pos_arr
    tris_u = inv[tris_orig]

    adj_below = [[] for _ in range(n_u)]
    adj_full = [set() for _ in range(n_u)]
    below = u_pos[:, 1] < 0.78
    for a, b, c in tris_u:
        a, b, c = int(a), int(b), int(c)
        adj_full[a].update((b, c))
        adj_full[b].update((a, c))
        adj_full[c].update((a, b))
        if below[a] and below[b] and below[c]:
            adj_below[a].extend((b, c))
            adj_below[b].extend((a, c))
            adj_below[c].extend((a, b))

    # Find isolated dragon-tail component strictly below y < 0.78
    vis = np.zeros(n_u, dtype=bool)
    tail_u: set[int] = set()
    for u in range(n_u):
        if below[u] and not vis[u]:
            q = deque([u])
            vis[u] = True
            comp: list[int] = []
            while q:
                cur = q.popleft()
                comp.append(cur)
                for nb in adj_below[cur]:
                    if not vis[nb]:
                        vis[nb] = True
                        q.append(nb)
            if len(comp) >= 100:
                cp = u_pos[comp]
                min_y = float(cp[:, 1].min())
                mean_x = float(cp[:, 0].mean())
                mean_z = float(cp[:, 2].mean())
                if min_y > 0.10 and mean_x > 0.18 and mean_z < -0.05:
                    tail_u.update(comp)
                    print(f"[{path.name}] Found tail component: {len(comp)} welded verts (min_y={min_y:.3f}, mean_x={mean_x:.3f}, mean_z={mean_z:.3f})")

    if not tail_u:
        raise RuntimeError(f"Could not locate dragon tail component in {path}")

    # Assign 100% Hips to the entire dragon tail below skirt
    tail_blend: dict[int, float] = {u: 1.0 for u in tail_u}

    # Smooth 3-ring topological blend where tail root meets the back of the skirt (y in [0.76, 0.88], z < -0.04)
    frontier = set(tail_u)
    seen = set(tail_u)
    for ring_w in (0.85, 0.55, 0.25):
        nxt: set[int] = set()
        for u in frontier:
            for nb in adj_full[u]:
                if nb in seen:
                    continue
                py, pz = float(u_pos[nb, 1]), float(u_pos[nb, 2])
                if 0.75 <= py <= 0.88 and pz < -0.04:
                    seen.add(nb)
                    nxt.add(nb)
                    tail_blend[nb] = ring_w
        frontier = nxt
        print(f"[{path.name}] Root blend ring w={ring_w}: +{len(nxt)} welded verts")

    # Apply updated bone indices & weights back to original (unwelded) vertex buffer
    orig_changed = 0
    for vi in range(len(pos_arr)):
        blend = tail_blend.get(int(inv[vi]))
        if blend is None:
            continue
        orig_changed += 1
        if blend >= 0.999:
            j_new[vi] = [hips_idx, 0, 0, 0]
            w_new[vi] = [1.0, 0.0, 0.0, 0.0]
        else:
            # Mix existing weights with (blend) on mixamorig:Hips, keeping top 4 slots normalized
            acc_map: dict[int, float] = {hips_idx: blend}
            rem = 1.0 - blend
            for bi, bv in zip(j_new[vi], w_new[vi]):
                bv_f = float(bv)
                if bv_f > 1e-5:
                    acc_map[int(bi)] = acc_map.get(int(bi), 0.0) + bv_f * rem
            top4 = sorted(acc_map.items(), key=lambda kv: -kv[1])[:4]
            s = sum(v for _, v in top4) or 1.0
            while len(top4) < 4:
                top4.append((0, 0.0))
            j_new[vi] = [k for k, _ in top4]
            w_new[vi] = [v / s for _, v in top4]

    # Write bytes back into bin_buf respecting exact stride
    if j_stride == j_dt.itemsize * j_nc:
        bin_buf[j_off : j_off + j_new.size * j_dt.itemsize] = j_new.astype(j_dt).tobytes()
    else:
        for i in range(len(j_new)):
            bin_buf[j_off + i * j_stride : j_off + i * j_stride + j_dt.itemsize * j_nc] = j_new[i].astype(j_dt).tobytes()

    if w_stride == w_dt.itemsize * w_nc:
        bin_buf[w_off : w_off + w_new.size * w_dt.itemsize] = w_new.astype(w_dt).tobytes()
    else:
        for i in range(len(w_new)):
            bin_buf[w_off + i * w_stride : w_off + i * w_stride + w_dt.itemsize * w_nc] = w_new[i].astype(w_dt).tobytes()

    # Re-pack GLB with exact 4-byte chunk alignment (never drop padding)
    while len(j_bytes) % 4 != 0:
        j_bytes += b" "
    while len(bin_buf) % 4 != 0:
        bin_buf += b"\x00"
    new_total = 12 + 8 + len(j_bytes) + 8 + len(bin_buf)
    out = bytearray()
    out += struct.pack("<4sII", b"glTF", ver, new_total)
    out += struct.pack("<II", len(j_bytes), 0x4E4F534A)
    out += j_bytes
    out += struct.pack("<II", len(bin_buf), 0x004E4942)
    out += bin_buf
    path.write_bytes(out)
    print(f"[OK] Patched {path.name}: {orig_changed} verts reassigned to mixamorig:Hips (joint idx {hips_idx})")


def main() -> None:
    for fn in ("walk.glb", "rig.glb"):
        p = MODELS / fn
        if p.exists():
            fix_glb(p)


if __name__ == "__main__":
    main()
