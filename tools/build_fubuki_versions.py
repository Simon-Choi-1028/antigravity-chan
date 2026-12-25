"""
Build Shirakami Fubuki Live2D Variants (zero paid credits, pure official Cubism 4 .moc3):
  1. models/fubuki-kurokami-live2d/  (Canon Kurokami Alter — per-ArtMesh UV triangle recolor!)
  2. models/fubuki-glasses-live2d/   (Crimson half-rim anime glasses sprite `glasses_fubuki.png`)

Per-ArtMesh exact UV recolor eliminates:
  - White skull-cap headband & left-cheek white sideburn strip on `ArtMeshFace`
  - Red-tinted specular catchlights on `ArtMeshIridesL/R` (pure white catchlight preserved!)
  - Flat/monotone fox ears (jet-black outer fur + dusky crimson-rose inner canal + charcoal fluff)
  - Stray red noise dots outside hair/ears (strict alpha > 70 gating on cyan->crimson shifts!)
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
FBK_SRC = ROOT / "models" / "fubuki-live2d"
KUR_DIR = ROOT / "models" / "fubuki-kurokami-live2d"
GLS_DIR = ROOT / "models" / "fubuki-glasses-live2d"
UV_CACHE = Path(
    r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e\scratch\fubuki_uv_polys.json"
)


def build_glasses_sprite(out_path: Path) -> Image.Image:
    """Crisp 3x-supersampled stylish crimson-red anime half-rim glasses (360x128)."""
    W, H = 360, 128
    S = 3
    im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")

    red_main = (214, 34, 52, 255)
    red_dark = (128, 18, 30, 255)
    lens_tint = (232, 248, 255, 62)

    for x0, x1 in ((28, 160), (200, 332)):
        box = [x0 * S, 24 * S, x1 * S, 102 * S]
        d.rounded_rectangle(box, radius=24 * S, fill=lens_tint, outline=red_dark, width=4 * S)
        d.polygon(
            [(x0 * S + 18 * S, 94 * S), (x0 * S + 44 * S, 94 * S), (x0 * S + 84 * S, 28 * S), (x0 * S + 58 * S, 28 * S)],
            fill=(255, 255, 255, 118),
        )
        d.polygon(
            [(x0 * S + 92 * S, 28 * S), (x0 * S + 104 * S, 28 * S), (x0 * S + 64 * S, 94 * S), (x0 * S + 52 * S, 94 * S)],
            fill=(255, 255, 255, 68),
        )
        d.rounded_rectangle(box, radius=24 * S, outline=red_main, width=3 * S)
        d.line([(x0 * S + 8 * S, 25 * S), (x1 * S - 8 * S, 25 * S)], fill=red_main, width=8 * S)
        if x0 < 100:
            d.line([(x0 * S - 10 * S, 32 * S), (x0 * S + 10 * S, 26 * S)], fill=red_main, width=5 * S)
        else:
            d.line([(x1 * S - 10 * S, 26 * S), (x1 * S + 10 * S, 32 * S)], fill=red_main, width=5 * S)

    d.arc([158 * S, 44 * S, 202 * S, 76 * S], start=190, end=350, fill=red_dark, width=6 * S)
    d.arc([158 * S, 42 * S, 202 * S, 74 * S], start=190, end=350, fill=red_main, width=4 * S)

    out = im.resize((W, H), Image.Resampling.LANCZOS)
    out.save(out_path)
    return out


def _rasterize_drawable_masks(uv_data: dict, alpha: np.ndarray, names: list[str]) -> np.ndarray:
    """Rasterize union of UV triangles for the given ArtMesh names, dilating 3px only into alpha<=12."""
    H, W = alpha.shape
    mask_im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask_im)
    drawables = uv_data["drawables"]
    for name in names:
        info = drawables.get(name)
        if not info:
            continue
        for tri in info["tris"]:
            d.polygon([(tri[0], tri[1]), (tri[2], tri[3]), (tri[4], tri[5])], fill=255)
    m = np.array(mask_im) > 127
    if m.any():
        dil = ndimage.binary_dilation(m, iterations=3)
        m = m | (dil & (alpha <= 12))
    return m


def _obsidian_hair_rgb(lum: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rich canon Kurokami jet-black / obsidian S-curve preserving anime strand highlights."""
    t = np.clip(lum / 255.0, 0.0, 1.0) ** 1.65
    nr = np.clip(15.0 + t * 38.0, 12.0, 62.0)
    ng = np.clip(14.0 + t * 36.0, 11.0, 58.0)
    nb = np.clip(19.0 + t * 44.0, 15.0, 70.0)
    return nr, ng, nb


def _crimson_rgb(lum: np.ndarray, strong: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Deep ruby-crimson sailor scarf/trim/accent shift."""
    t = np.clip(lum / 255.0, 0.0, 1.0)
    if strong:
        nr = np.clip(110.0 + t * 138.0, 92.0, 248.0)
        ng = np.clip(14.0 + (t ** 1.7) * 58.0, 10.0, 82.0)
        nb = np.clip(24.0 + (t ** 1.5) * 68.0, 18.0, 98.0)
    else:
        nr = np.clip(88.0 + t * 132.0, 72.0, 224.0)
        ng = np.clip(14.0 + (t ** 1.6) * 44.0, 10.0, 66.0)
        nb = np.clip(24.0 + (t ** 1.5) * 52.0, 16.0, 82.0)
    return nr, ng, nb


def build_kurokami_model(uv_data: dict) -> None:
    if KUR_DIR.exists():
        shutil.rmtree(KUR_DIR)
    (KUR_DIR / "Live 2D.4096").mkdir(parents=True, exist_ok=True)
    for fn in FBK_SRC.iterdir():
        if fn.is_file() and fn.name not in ("thumb.png", "lower_fubuki.png", "waist_fubuki.png", "tail_fubuki.png"):
            shutil.copy2(fn, KUR_DIR / fn.name)

    src_tex = FBK_SRC / "Live 2D.4096" / "texture_00.png"
    arr = np.array(Image.open(src_tex).convert("RGBA"))
    H, W = arr.shape[:2]
    r = arr[..., 0].astype(np.float32)
    g = arr[..., 1].astype(np.float32)
    b = arr[..., 2].astype(np.float32)
    a = arr[..., 3]
    vis = a > 12
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    yy = np.arange(H)[:, None]
    xx = np.arange(W)[None, :]

    nr, ng, nb = r.copy(), g.copy(), b.copy()

    # Groups left strictly untouched: sclera, mouth/teeth/tongue, neck, layers
    m_face = _rasterize_drawable_masks(uv_data, a, ["ArtMeshFace"])
    m_hair = _rasterize_drawable_masks(
        uv_data, a,
        ["ArtMeshBackHair", "ArtMeshFrontHair", "ArtMeshFrontHair2", "ArtMeshFrontHairL", "ArtMeshFrontHairR", "ArtMeshHeadwear"],
    )
    m_brows_lashes = _rasterize_drawable_masks(
        uv_data, a,
        ["ArtMeshEyebrowL", "ArtMeshEyebrowR", "ArtMeshEyelashL", "ArtMeshEyelashL2", "ArtMeshEyelashR", "ArtMeshEyelashR2", "ArtMeshEyeCloseL", "ArtMeshEyeCloseR"],
    )
    m_ears = _rasterize_drawable_masks(uv_data, a, ["ArtMeshEarsL", "ArtMeshEarsR"])
    m_irides = _rasterize_drawable_masks(uv_data, a, ["ArtMeshIridesL", "ArtMeshIridesR"])
    m_outfit = _rasterize_drawable_masks(
        uv_data, a,
        [
            "ArtMeshTopwear", "ArtMeshTopwear2", "ArtMeshTopwearL", "ArtMeshTopwearR",
            "ArtMeshHandwearL", "ArtMeshHandwearR",
            "ArtMeshNeckwear", "ArtMeshNeckwear2", "ArtMeshNeckwearL", "ArtMeshNeckwearR",
            "ArtMeshNeckwearL2", "ArtMeshNeckwearR2",
        ],
    )

    # 1. Hair, brows, eyelids, eyelashes & headwear -> glossy obsidian black (zero stray red specks!)
    hair_all = (m_hair | m_brows_lashes) & vis
    hr, hg, hb = _obsidian_hair_rgb(lum)
    # Keep dark lash/brow cores crisp charcoal instead of lifting pure black too high
    dark_core = hair_all & (lum < 48.0)
    nr = np.where(hair_all, np.where(dark_core, 12.0 + lum * 0.25, hr), nr)
    ng = np.where(hair_all, np.where(dark_core, 11.0 + lum * 0.24, hg), ng)
    nb = np.where(hair_all, np.where(dark_core, 16.0 + lum * 0.28, hb), nb)

    # Subtle burgundy sheen along top cyan highlight tint inside eyelash ArtMeshes
    lash_sheen = m_brows_lashes & (a > 90) & ((b - r) > 22.0) & (lum > 35.0)
    nr = np.where(lash_sheen, np.clip(64.0 + lum * 0.34, 0, 255), nr)
    ng = np.where(lash_sheen, np.clip(16.0 + lum * 0.10, 0, 255), ng)
    nb = np.where(lash_sheen, np.clip(22.0 + lum * 0.14, 0, 255), nb)

    # 2. ArtMeshFace -> keep peach skin & rosy blush 100% untouched; blend white skull-cap headband & left cheek stripe into obsidian hair!
    cap_raw = m_face & vis & (
        (yy < 185)
        | ((yy < 285) & ((r - b) < 11.8))
        | ((xx < 1335) & (yy > 240) & ((r - b) < 10.5))
    )
    cap_f = np.array(
        Image.fromarray((cap_raw.astype(np.uint8) * 255), "L").filter(ImageFilter.GaussianBlur(radius=2.2)),
        dtype=np.float32,
    ) / 255.0
    cap_blend = cap_f * (m_face & vis).astype(np.float32)
    nr = nr * (1.0 - cap_blend) + hr * cap_blend
    ng = ng * (1.0 - cap_blend) + hg * cap_blend
    nb = nb * (1.0 - cap_blend) + hb * cap_blend

    # 3. Fox Ears (`ArtMeshEarsL`, `ArtMeshEarsR`) -> jet-black outer fur + dusky crimson-rose inner canal + crisp charcoal tufts!
    ear_vis = m_ears & vis
    # Soft outer/inner separation using actual atlas luminance + hue warmth + UV geometry:
    # Inner canal sits on the lighter/cooler concave center vs bright white rim & crisp dark fluff tufts.
    is_ear_fluff_dark = ear_vis & (lum < 118.0)
    # Detect concave inner ear planes (slightly cool grey/white shaded interior triangles inside lower-inner ear bounds)
    in_ear_l_inner = (xx >= 3447) & (xx <= 3592) & (yy >= 72) & (yy <= 246)
    in_ear_r_inner = (xx >= 3258) & (xx <= 3440) & (yy >= 74) & (yy <= 284)
    is_ear_inner_shade = ear_vis & (~is_ear_fluff_dark) & (in_ear_l_inner | in_ear_r_inner) & (lum >= 145.0) & (lum <= 236.0)
    inner_f = np.array(
        Image.fromarray((is_ear_inner_shade.astype(np.uint8) * 255), "L").filter(ImageFilter.GaussianBlur(radius=4.5)),
        dtype=np.float32,
    ) / 255.0
    inner_blend = inner_f * (ear_vis & (~is_ear_fluff_dark)).astype(np.float32)
    # Jet-black outer fur
    er_out_r, er_out_g, er_out_b = _obsidian_hair_rgb(lum * 0.85)
    # Soft dusky rose-crimson inner ear canal (clean canon Kurokami Alter ear contrast)
    er_in_r = np.clip(84.0 + (lum - 140.0) * 0.44, 66.0, 128.0)
    er_in_g = np.clip(42.0 + (lum - 140.0) * 0.24, 32.0, 68.0)
    er_in_b = np.clip(50.0 + (lum - 140.0) * 0.28, 38.0, 78.0)
    er_r = er_out_r * (1.0 - inner_blend) + er_in_r * inner_blend
    er_g = er_out_g * (1.0 - inner_blend) + er_in_g * inner_blend
    er_b = er_out_b * (1.0 - inner_blend) + er_in_b * inner_blend
    # Keep dark fluff tufts sharp deep onyx-charcoal with slight contrast against black outer ear
    er_r = np.where(is_ear_fluff_dark, 10.0 + lum * 0.14, er_r)
    er_g = np.where(is_ear_fluff_dark, 10.0 + lum * 0.14, er_g)
    er_b = np.where(is_ear_fluff_dark, 14.0 + lum * 0.18, er_b)
    nr = np.where(ear_vis, er_r, nr)
    ng = np.where(ear_vis, er_g, ng)
    nb = np.where(ear_vis, er_b, nb)

    # 4. Eyes (`ArtMeshIridesL`, `ArtMeshIridesR`) -> ruby-crimson lower iris + deep wine pupil + 100% pure white specular catchlight!
    iris_vis = m_irides & vis
    is_catchlight = iris_vis & (lum > 218.0) & (sat < 35.0)
    iris_col = iris_vis & (~is_catchlight)
    t_i = np.clip(lum / 235.0, 0.0, 1.0)
    # Upper dark wine shade -> glowing ruby-crimson lower crescent!
    ir_r = np.clip(78.0 + (t_i ** 0.85) * 168.0, 62.0, 246.0)
    ir_g = np.clip(10.0 + (t_i ** 1.9) * 58.0, 8.0, 72.0)
    ir_b = np.clip(22.0 + (t_i ** 1.6) * 62.0, 14.0, 92.0)
    nr = np.where(iris_col, ir_r, nr)
    ng = np.where(iris_col, ir_g, ng)
    nb = np.where(iris_col, ir_b, nb)

    # 5. Outfit (`Topwear*`, `Handwear*`, `Neckwear*`) -> protect warm peach skin; crimson sailor collar/scarf; obsidian coat & cuffs!
    out_vis = m_outfit & vis
    is_skin = out_vis & (r > 180.0) & ((r - b) > 13.0) & ((r - g) >= 3.0)
    is_cyan_trim = out_vis & (~is_skin) & (a > 70) & ((b - r) > 10.0) & ((g - r) > 6.0)
    cr, cg, cb = _crimson_rgb(lum, strong=True)
    # Coat/cuffs/scarf white/grey -> deep matte obsidian charcoal
    is_light_cloth = out_vis & (~is_skin) & (~is_cyan_trim) & (lum > 76.0)
    nr = np.where(is_light_cloth, hr, nr)
    ng = np.where(is_light_cloth, hg, ng)
    nb = np.where(is_light_cloth, hb, nb)
    nr = np.where(is_cyan_trim, cr, nr)
    ng = np.where(is_cyan_trim, cg, ng)
    nb = np.where(is_cyan_trim, cb, nb)

    arr[..., 0] = np.clip(nr, 0, 255).astype(np.uint8)
    arr[..., 1] = np.clip(ng, 0, 255).astype(np.uint8)
    arr[..., 2] = np.clip(nb, 0, 255).astype(np.uint8)
    out_tex = KUR_DIR / "Live 2D.4096" / "texture_00.png"
    Image.fromarray(arr, "RGBA").save(out_tex)

    # Diagnostic UV crops for instant visual inspection
    dbg_dir = UV_CACHE.parent
    Image.fromarray(arr[0:580, 1245:1665], "RGBA").save(dbg_dir / "kur_uv_face.png")
    Image.fromarray(arr[0:296, 3172:3688], "RGBA").save(dbg_dir / "kur_uv_ears.png")
    Image.fromarray(arr[296:542, 2240:3448], "RGBA").save(dbg_dir / "kur_uv_eyes.png")
    Image.fromarray(arr[95:545, 600:1245], "RGBA").save(dbg_dir / "kur_uv_topwear2.png")
    print(f"[OK] Built canon per-ArtMesh Kurokami Live2D atlas at {out_tex}")


def render_live_thumbs() -> None:
    """Render live 360x360 WebGL thumbnails (downsampled to 220x220) for Kurokami & Glasses Fubuki."""
    import http.server
    import socketserver
    import threading
    from PySide6.QtCore import Qt, QTimer, QUrl
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWebEngineWidgets import QWebEngineView

    # Serve workspace directly on an ephemeral port so fresh textures/registry/live2d_ctrl.js are used!
    class QuietHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            p = self.path.split("?", 1)[0]
            import urllib.parse
            p = urllib.parse.unquote(p)
            if p in ("/", "/index.html"):
                fp = ROOT / "app" / "web" / "index.html"
            elif p.startswith("/vendor/"):
                fp = ROOT / "app" / "web" / p.lstrip("/")
            elif p in ("/live2d_ctrl.js", "/vrm3d.js", "/mmd3d.js", "/pixel_rig.js", "/gekkiga_rig.js", "/sd_rig.js"):
                fp = ROOT / "app" / "web" / p.lstrip("/")
            elif p.startswith("/models/"):
                fp = ROOT / p.lstrip("/")
            else:
                self.send_error(404)
                return
            if not fp.is_file():
                self.send_error(404)
                return
            ext = fp.suffix.lower()
            ctype = {
                ".html": "text/html; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".json": "application/json; charset=utf-8",
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".moc3": "application/octet-stream",
            }.get(ext, "application/octet-stream")
            data = fp.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), QuietHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    reg = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))
    targets = {m["id"]: m for m in reg["models"] if m["id"] in ("fubuki-kurokami-live2d", "fubuki-glasses-live2d")}
    out_map = {
        "fubuki-kurokami-live2d": KUR_DIR / "thumb.png",
        "fubuki-glasses-live2d": GLS_DIR / "thumb.png",
    }

    app = QApplication.instance() or QApplication(sys.argv)
    view = QWebEngineView()
    view.setFixedSize(360, 360)
    view.setStyleSheet("background: #141826;")
    page = view.page()
    page.setBackgroundColor(Qt.GlobalColor.transparent)
    # Minimal standalone canvas page to capture pure 360x360 Live2D WebGL render (no speech bubble!)
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"/>
<script src="/vendor/live2dcubismcore.min.js"></script>
<script src="/vendor/pixi.min.js"></script>
<script src="/vendor/cubism4.min.js"></script>
<style>html,body{{margin:0;padding:0;width:360px;height:360px;overflow:hidden;background:#141826;}}canvas{{width:360px;height:360px;display:block;}}</style>
</head><body><canvas id="c" width="360" height="360"></canvas>
<script type="module">
import {{ Live2DController }} from '/live2d_ctrl.js';
const ctrl = new Live2DController();
ctrl.attach(document.getElementById('c'));
window.__RENDER__ = async (spec) => {{
  await ctrl.loadAndPlay(spec, 'happy', 'idle', 'left', 'bottom', 'bust');
  ctrl.setPointer(0, 0);
  for (let i = 0; i < 8; i++) {{
    ctrl.currentModel.update(16);
    ctrl._updateHalo(ctrl.currentModel.internalModel.coreModel);
  }}
  ctrl.app.renderer.render(ctrl.app.stage);
  return document.getElementById('c').toDataURL('image/png');
}};
window.__READY__ = true;
</script></body></html>"""

    order = ["fubuki-kurokami-live2d", "fubuki-glasses-live2d"]
    state = {"i": 0, "busy": False}

    def save_data_url(mid: str, data_url: str) -> None:
        import base64
        import io
        if not data_url or not data_url.startswith("data:image/png;base64,"):
            print(f"[WARN] Bad thumbnail render for {mid}: {str(data_url)[:120]}")
            return
        raw = base64.b64decode(data_url.split(",", 1)[1])
        fg = Image.open(io.BytesIO(raw)).convert("RGBA")
        bg = Image.new("RGBA", (360, 360), (20, 24, 38, 255))
        bg.alpha_composite(fg)
        bg.resize((220, 220), Image.Resampling.LANCZOS).save(out_map[mid])
        print(f"[OK] Saved live WebGL thumb: {out_map[mid]}")

    def step() -> None:
        if state["i"] >= len(order):
            srv.shutdown()
            app.quit()
            return
        mid = order[state["i"]]
        spec_json = json.dumps(targets[mid], ensure_ascii=False)
        js = f"window.__THUMB__=''; window.__RENDER__({spec_json}).then(u => window.__THUMB__ = u).catch(e => window.__THUMB__ = 'ERR:' + e);"
        page.runJavaScript(js)
        tmr = QTimer(view)
        tmr.setInterval(200)

        def poll() -> None:
            def got(val: str) -> None:
                if not val:
                    return
                tmr.stop()
                if val.startswith("ERR:"):
                    print(f"[WARN] {mid} render error: {val}")
                else:
                    save_data_url(mid, val)
                state["i"] += 1
                QTimer.singleShot(80, step)
            page.runJavaScript("window.__THUMB__ || ''", got)

        tmr.timeout.connect(poll)
        tmr.start()
        view._poll_tmr = tmr

    def on_loaded(ok: bool) -> None:
        def wait_ready() -> None:
            page.runJavaScript("Boolean(window.__READY__)", lambda r: step() if r else QTimer.singleShot(100, wait_ready))
        wait_ready()

    view.loadFinished.connect(on_loaded)
    view.setHtml(html, QUrl(f"http://127.0.0.1:{port}/"))
    QTimer.singleShot(25000, lambda: (srv.shutdown(), app.quit()))
    app.exec()


def main() -> None:
    if not UV_CACHE.exists():
        raise FileNotFoundError(f"Missing UV triangle dump: {UV_CACHE}")
    uv_data = json.loads(UV_CACHE.read_text(encoding="utf-8"))
    GLS_DIR.mkdir(parents=True, exist_ok=True)
    build_glasses_sprite(GLS_DIR / "glasses_fubuki.png")
    build_kurokami_model(uv_data)
    if "--no-thumbs" not in sys.argv:
        render_live_thumbs()


if __name__ == "__main__":
    main()
