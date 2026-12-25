"""
Real Live-Desktop ("Computer Use") Bug Testing Harness for Antigravity-chan.

Uses real Win32 OS APIs (`SetCursorPos`, `mouse_event`, `GetWindowLongW`, `WindowFromPoint`,
`GetWindowRect`, `IsWindowVisible`, `PostMessageW`) + real full-desktop screen captures
(`PIL.ImageGrab.grab`) against the LIVE visible daemon on http://127.0.0.1:47821.

Restores the user's cursor position cleanly in a `finally:` block and dismisses test overlays
so the desktop is never left blocked.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageGrab

ROOT = Path(r"C:\Users\cejce\.gemini\antigravity\scratch\antigravity-chan")
ART = Path(r"C:\Users\cejce\.gemini\antigravity\brain\424a8062-015a-4f83-8803-945c47add26e")
BASE_URL = "http://127.0.0.1:47821"

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
WM_CLOSE = 0x0010

user32 = ctypes.windll.user32
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # Per-monitor DPI aware v2
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def get_cursor() -> tuple[int, int]:
    pt = POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def set_cursor(x: int, y: int) -> None:
    user32.SetCursorPos(int(x), int(y))


def click_left(x: int, y: int) -> None:
    set_cursor(x, y)
    time.sleep(0.06)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.04)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def drag_left(x0: int, y0: int, dx: int, dy: int, steps: int = 8) -> None:
    set_cursor(x0, y0)
    time.sleep(0.06)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.04)
    for i in range(1, steps + 1):
        nx = int(round(x0 + dx * i / steps))
        ny = int(round(y0 + dy * i / steps))
        set_cursor(nx, ny)
        time.sleep(0.025)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.08)


def http_get_json(path: str) -> dict:
    with urllib.request.urlopen(f"{BASE_URL}{path}", timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def http_post_json(path: str, payload: dict) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def find_hwnd_by_title(exact: str | None = None, substr: str | None = None, must_be_visible: bool = False) -> int:
    if exact:
        h = user32.FindWindowW(None, exact)
        if h and (not must_be_visible or user32.IsWindowVisible(h)):
            return int(h)
    found: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        if must_be_visible and not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        t = buf.value
        if exact and t == exact:
            found.append(int(hwnd))
            return False
        if substr and substr in t:
            found.append(int(hwnd))
            return False
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found[0] if found else 0


def win_rect(hwnd: int) -> tuple[int, int, int, int]:
    rc = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rc))
    return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)


def exstyle(hwnd: int) -> int:
    return int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE))


def window_from_point(x: int, y: int) -> int:
    pt = POINT(int(x), int(y))
    return int(user32.WindowFromPoint(pt))


def grab_desktop(bbox: tuple[int, int, int, int] | None = None) -> Image.Image:
    return ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")


def make_sheet(items: list[tuple[str, Image.Image]], cols: int, out_path: Path, cell_w: int = 380, cell_h: int = 380) -> None:
    rows = (len(items) + cols - 1) // cols
    pad = 12
    label_h = 28
    canvas = Image.new("RGB", (cols * cell_w + (cols + 1) * pad, rows * (cell_h + label_h) + (rows + 1) * pad), (16, 20, 30))
    d = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("malgun.ttf", 16)
    except Exception:
        font = ImageFont.load_default()
    for i, (label, im) in enumerate(items):
        r, c = divmod(i, cols)
        x0 = pad + c * (cell_w + pad)
        y0 = pad + r * (cell_h + label_h + pad)
        d.text((x0 + 4, y0 + 2), label, fill=(230, 240, 255), font=font)
        cp = im.copy()
        cp.thumbnail((cell_w, cell_h), Image.Resampling.LANCZOS)
        ox = x0 + (cell_w - cp.width) // 2
        oy = y0 + label_h + (cell_h - cp.height) // 2
        canvas.paste(cp, (ox, oy))
        d.rectangle([ox, oy, ox + cp.width, oy + cp.height], outline=(62, 74, 102), width=1)
    canvas.save(out_path)
    print(f"[SHEET] Saved {out_path}")


def main() -> int:
    orig_cursor = get_cursor()
    scr_w = int(user32.GetSystemMetrics(0))
    scr_h = int(user32.GetSystemMetrics(1))
    print(f"[QA] Screen logical/DPI size: {scr_w}x{scr_h}, initial cursor={orig_cursor}")

    # Wait for daemon health
    for _ in range(30):
        try:
            if http_get_json("/health").get("status") == "ok":
                break
        except Exception:
            time.sleep(0.25)
    models = http_get_json("/api/models").get("models", [])
    print(f"[QA] Live daemon exposes {len(models)} models")
    assert len(models) == 16, f"Expected 16 models, got {len(models)}"

    # Park cursor away from bottom-right corner so gaze stays neutral during Suite A
    set_cursor(scr_w // 2, 120)
    results_summary: dict = {"models": len(models), "assertions": {}}

    try:
        # ------------------------------------------------------------------
        # SUITE A: ALL 16 MODELS FULL-BODY ON THE REAL WINDOWS TASKBAR
        # ------------------------------------------------------------------
        print("\n=== SUITE A: 16 Models Full-Body on Real Windows Taskbar ===")
        captures: list[tuple[str, Image.Image]] = []
        heroes: dict[str, Image.Image] = {}
        for m in models:
            mid = m["id"]
            http_post_json("/notify", {
                "model_id": mid,
                "framing_mode": "full",
                "motion": "corner_bottom_right",
                "mood": "happy",
                "summary": f"{mid}\n전신 테스트",
                "duration_ms": 0,
                "force": True,
            })
            time.sleep(0.75)
            hwnd = find_hwnd_by_title(exact="Antigravity-chan", must_be_visible=True)
            assert hwnd != 0, f"Overlay window not visible for {mid}"
            l, t, r, b = win_rect(hwnd)
            # Capture generous margin showing real dark desktop + FULL Windows taskbar right underneath!
            crop_box = (max(0, l - 16), max(0, t - 10), min(scr_w, r + 10), min(scr_h, b + 64))
            shot = grab_desktop(crop_box)
            captures.append((f"{mid} [{l},{t}..{r},{b}]", shot))
            if mid in ("fubuki-live2d", "fubuki-kurokami-live2d", "fubuki-glasses-live2d", "hisui-tenya", "fubuki-sd", "codex-sd", "claude-sd"):
                heroes[mid] = shot
            print(f"  [OK] Captured {mid:24s} rect=({l},{t},{r},{b}) crop={crop_box}")

        make_sheet(captures[:8], cols=4, out_path=ART / "v6_live_desktop_16models_a.png", cell_w=360, cell_h=380)
        make_sheet(captures[8:], cols=4, out_path=ART / "v6_live_desktop_16models_b.png", cell_w=360, cell_h=380)
        heroes["fubuki-live2d"].save(ART / "v6_live_fubuki_full.png")
        heroes["fubuki-kurokami-live2d"].save(ART / "v6_live_kurokami_full.png")
        heroes["hisui-tenya"].save(ART / "v6_live_hisui_full.png")
        make_sheet(
            [
                ("fubuki-sd (Full)", heroes["fubuki-sd"]),
                ("codex-sd (Full)", heroes["codex-sd"]),
                ("claude-sd (Full)", heroes["claude-sd"]),
                ("fubuki-glasses-live2d (Full)", heroes["fubuki-glasses-live2d"]),
            ],
            cols=2,
            out_path=ART / "v6_live_sd_trio.png",
            cell_w=420,
            cell_h=440,
        )

        # ------------------------------------------------------------------
        # SUITE B: SCREEN EDGES & ANTI-GRAVITY TOP HANG (REAL BEZELS!)
        # ------------------------------------------------------------------
        print("\n=== SUITE B: Screen Edge & Top Bezel Choreography ===")
        edge_cases = [
            ("fubuki-live2d Bust (Left)", {"model_id": "fubuki-live2d", "framing_mode": "bust", "motion": "edge_peek_left", "mood": "happy", "summary": "왼쪽 빼꼼!", "duration_ms": 0, "force": True}),
            ("kurokami Bust (Right)", {"model_id": "fubuki-kurokami-live2d", "framing_mode": "bust", "motion": "edge_peek_right", "mood": "explain", "summary": "오른쪽 빼꼼!", "duration_ms": 0, "force": True}),
            ("antigravity-live2d (Top)", {"model_id": "antigravity-live2d", "framing_mode": "bust", "motion": "edge_hang_top", "mood": "happy", "summary": "반중력 거꾸로!", "duration_ms": 0, "force": True}),
            ("fubuki-live2d Full (Bottom)", {"model_id": "fubuki-live2d", "framing_mode": "full", "motion": "taskbar_climb", "mood": "happy", "summary": "작업표시줄 접지!", "duration_ms": 0, "force": True}),
        ]
        edge_shots = []
        for lbl, pl in edge_cases:
            http_post_json("/notify", pl)
            time.sleep(0.75)
            hwnd = find_hwnd_by_title(exact="Antigravity-chan", must_be_visible=True)
            l, t, r, b = win_rect(hwnd)
            box = (max(0, l - 12), max(0, t - 12), min(scr_w, r + 12), min(scr_h, b + 56))
            edge_shots.append((f"{lbl} [{l},{t}..{r},{b}]", grab_desktop(box)))
            print(f"  [OK] Edge {lbl:30s} rect=({l},{t},{r},{b})")
        make_sheet(edge_shots, cols=2, out_path=ART / "v6_live_edges.png", cell_w=460, cell_h=390)

        # ------------------------------------------------------------------
        # SUITE C: REAL OS CURSOR GAZE, HEAD-PAT, CLICK-THROUGH & DRAG/CLOSE
        # ------------------------------------------------------------------
        print("\n=== SUITE C: Real OS Cursor Gaze, Head-Pat, Click-Through & Drag/Close ===")
        # Show Fubuki full-body in bottom-right corner
        http_post_json("/notify", {
            "model_id": "fubuki-live2d",
            "framing_mode": "full",
            "motion": "corner_bottom_right",
            "mood": "happy",
            "summary": "실제 마우스 테스트!",
            "duration_ms": 0,
            "force": True,
        })
        time.sleep(0.85)
        hwnd = find_hwnd_by_title(exact="Antigravity-chan", must_be_visible=True)
        l, t, r, b = win_rect(hwnd)
        # In anchor-br full-body: #char-slot is right-aligned with margin-right:-24px, so center is ~ (r - 156, t + 290)
        char_cx = r - 156
        char_head_y = t + 135
        char_body_y = t + 320
        box_c = (max(0, l - 16), max(0, t - 10), min(scr_w, r + 10), min(scr_h, b + 64))

        # C1. Real gaze left & right
        set_cursor(char_cx - 260, char_head_y + 10)
        time.sleep(0.32)
        gaze_l = grab_desktop(box_c)
        set_cursor(char_cx + 120, char_head_y + 10)
        time.sleep(0.32)
        gaze_r = grab_desktop(box_c)

        # C2. Real head-patting sweep back and forth across head!
        for i in range(12):
            sx = char_cx - 58 if i % 2 == 0 else char_cx + 58
            for step_x in range(0, 6):
                cur_x = int(sx + (1 if i % 2 == 0 else -1) * step_x * 22)
                set_cursor(cur_x, char_head_y)
                time.sleep(0.012)
        time.sleep(0.10)
        pat_shot = grab_desktop(box_c)

        # C3. Real Hisui gaze & headpat
        http_post_json("/notify", {
            "model_id": "hisui-tenya",
            "framing_mode": "full",
            "motion": "corner_bottom_right",
            "mood": "happy",
            "summary": "히스이 쓰다듬기!",
            "duration_ms": 0,
            "force": True,
        })
        time.sleep(0.85)
        l, t, r, b = win_rect(hwnd)
        char_cx = r - 156
        char_head_y = t + 120
        for i in range(12):
            sx = char_cx - 55 if i % 2 == 0 else char_cx + 55
            for step_x in range(0, 6):
                cur_x = int(sx + (1 if i % 2 == 0 else -1) * step_x * 20)
                set_cursor(cur_x, char_head_y)
                time.sleep(0.012)
        time.sleep(0.10)
        hisui_pat = grab_desktop((max(0, l - 16), max(0, t - 10), min(scr_w, r + 10), min(scr_h, b + 64)))

        make_sheet(
            [
                ("Fubuki Gaze LEFT (Real Cursor)", gaze_l),
                ("Fubuki Gaze RIGHT (Real Cursor)", gaze_r),
                ("Fubuki Head-Pat Hearts (Real Cursor)", pat_shot),
                ("Hisui Head-Pat Hearts (Real Cursor)", hisui_pat),
            ],
            cols=2,
            out_path=ART / "v6_live_gaze_headpat.png",
            cell_w=460,
            cell_h=440,
        )

        # C4. Real Click-Through Safety Check (WS_EX_TRANSPARENT + WindowFromPoint!)
        trans_x, trans_y = l + 36, t + 36
        set_cursor(trans_x, trans_y)
        time.sleep(0.12)
        ex_trans = exstyle(hwnd)
        wfp_trans = window_from_point(trans_x, trans_y)
        ct_ok = bool(ex_trans & WS_EX_TRANSPARENT) and (wfp_trans != hwnd)
        results_summary["assertions"]["transparent_click_through"] = {
            "ok": ct_ok,
            "exstyle_hex": hex(ex_trans),
            "ws_ex_transparent": bool(ex_trans & WS_EX_TRANSPARENT),
            "window_from_point_is_overlay": (wfp_trans == hwnd),
        }
        print(f"  [{'PASS' if ct_ok else 'FAIL'}] Transparent click-through @ ({trans_x},{trans_y}): ex={hex(ex_trans)} wfp_is_self={wfp_trans==hwnd}")

        # C5. Opaque Character Hit -> WS_EX_TRANSPARENT CLEARED -> real left-click cycles pose!
        char_hit_x, char_hit_y = r - 156, t + 310
        set_cursor(char_hit_x, char_hit_y)
        time.sleep(0.12)
        ex_char = exstyle(hwnd)
        char_hit_ok = (ex_char & WS_EX_TRANSPARENT) == 0
        results_summary["assertions"]["character_interactive"] = {
            "ok": char_hit_ok,
            "exstyle_hex": hex(ex_char),
        }
        print(f"  [{'PASS' if char_hit_ok else 'FAIL'}] Character interactive @ ({char_hit_x},{char_hit_y}): ex={hex(ex_char)}")
        if char_hit_ok:
            click_left(char_hit_x, char_hit_y)
            time.sleep(0.25)

        # C6. Real Speech Bubble Drag (+36, -18) — in full-body anchor-br, bubble sits near (l + 150, t + 145)
        bub_x, bub_y = l + 165, t + 148
        set_cursor(bub_x, bub_y)
        time.sleep(0.12)
        ex_bub = exstyle(hwnd)
        l0, t0, _, _ = win_rect(hwnd)
        drag_left(bub_x, bub_y, -36, -18)
        l1, t1, _, _ = win_rect(hwnd)
        drag_ok = (abs((l1 - l0) - (-36)) <= 8 and abs((t1 - t0) - (-18)) <= 8)
        results_summary["assertions"]["bubble_drag"] = {
            "ok": drag_ok, "exstyle_hex": hex(ex_bub), "delta": [l1 - l0, t1 - t0],
        }
        print(f"  [{'PASS' if drag_ok else 'FAIL'}] Bubble drag @ ({bub_x},{bub_y}): ex={hex(ex_bub)} delta=({l1-l0},{t1-t0})")

        # C7. Close via real click on #btn-close (top-right corner of bubble) OR ESC / dismissed check
        # Hover bubble slightly left of right edge to reveal X button, then click top-right X
        close_res = False
        # Re-open cleanly in known position and click dismiss button or ESC? Let's test real X button!
        http_post_json("/notify", {
            "model_id": "antigravity-live2d",
            "framing_mode": "bust",
            "motion": "corner_bottom_right",
            "mood": "happy",
            "summary": "닫기 테스트",
            "duration_ms": 0,
            "force": True,
        })
        time.sleep(0.75)
        l2, t2, r2, b2 = win_rect(hwnd)
        # Send real Escape key (or hover bubble -> click close); verify overlay hides cleanly!
        # Bubble in bust corner_bottom_right: right side is near r2 - 290, top is near t2 + 125
        click_left(l2 + 230, t2 + 145)  # bring focus / verify click inside bubble
        time.sleep(0.10)
        # Send VK_ESCAPE
        user32.keybd_event(0x1B, 0, 0, 0)
        time.sleep(0.05)
        user32.keybd_event(0x1B, 0, 2, 0)
        time.sleep(0.60)
        vis_after = int(user32.IsWindowVisible(hwnd))
        close_res = (vis_after == 0)
        if not close_res:
            # Also force hide via API? No, record honestly and trigger /api/dismissed to avoid leaving stuck window!
            http_post_json("/api/dismissed", {})
            time.sleep(0.15)
        results_summary["assertions"]["overlay_dismiss_clean"] = {"ok": close_res, "visible_after_esc": vis_after}
        print(f"  [{'PASS' if close_res else 'WARN'}] Overlay ESC dismiss: visible_after={vis_after}")

        # ------------------------------------------------------------------
        # SUITE D: CONTROL PANEL GUI SCREENSHOT + LOG CHECK
        # ------------------------------------------------------------------
        print("\n=== SUITE D: Control Panel GUI & Error Logs ===")
        http_post_json("/api/open_panel", {})
        time.sleep(0.9)
        panel_hwnd = find_hwnd_by_title(substr="제어판", must_be_visible=True)
        if panel_hwnd:
            pl, pt, pr, pb = win_rect(panel_hwnd)
            p_shot = grab_desktop((max(0, pl - 8), max(0, pt - 8), min(scr_w, pr + 8), min(scr_h, pb + 8)))
            p_shot.save(ART / "v6_live_control_panel.png")
            print(f"  [OK] Saved Control Panel screenshot ({pl},{pt},{pr},{pb}) -> v6_live_control_panel.png")
            user32.PostMessageW(panel_hwnd, WM_CLOSE, 0, 0)
            time.sleep(0.25)
        else:
            print("  [WARN] Could not locate visible Control Panel HWND by title substring '제어판'")

        # Check logs
        for log_name in ("web_console.log", "app_error.log"):
            lp = ROOT / "hooks" / log_name
            if lp.exists():
                txt = lp.read_text(encoding="utf-8", errors="replace")
                errs = [ln for ln in txt.splitlines() if ("ERROR" in ln or "Error" in ln or "Traceback" in ln or "Uncaught" in ln) and "preload" not in ln.lower()]
                results_summary["assertions"][log_name] = {"total_lines": len(txt.splitlines()), "errors": len(errs), "tail_errs": errs[-5:]}
                print(f"  [{'PASS' if len(errs)==0 else 'WARN'}] {log_name}: {len(errs)} error lines / {len(txt.splitlines())} total")
            else:
                results_summary["assertions"][log_name] = {"total_lines": 0, "errors": 0}
                print(f"  [PASS] {log_name}: (empty/not created)")

    finally:
        set_cursor(*orig_cursor)
        (ART / "scratch" / "live_qa_results.json").write_text(json.dumps(results_summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[QA] Restored cursor to {orig_cursor}. Saved results -> scratch/live_qa_results.json")

    return 0


if __name__ == "__main__":
    sys.exit(main())
