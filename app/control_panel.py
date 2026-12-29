"""
Windows 11 Native Fluent UI Control Panel for Antigravity-chan (Notification Hub).

Designed to feel like a built-in Windows 11 utility (Settings / Clock aesthetic):
- Win32 DWM chrome integration (immersive dark mode, rounded corners, Mica backdrop hint)
- Live Windows Light/Dark theme & Accent color synchronization
- Vector QPainter line icons (no cluttered emoji UI chrome)
- Custom animated FluentToggleSwitch, FluentNavButton, and SettingCard widgets
- 220px left NavigationView sidebar + 6 stacked pages:
  0. 알림 및 집중 (DND, fullscreen auto-DND, quiet hours, categories, app/keyword filters)
  1. 알림 기록 (search, filter, replay, one-click app mute, clear)
  2. 타이머 · 집중 세션 (Pomodoro focus/break, quick countdown timer, scheduled alarms)
  3. 자동화 · 시스템 (battery/RAM/disk monitor, watched processes, CLI/webhook snippets, optional AI hooks)
  4. 마스코트 · 음성 (Fubuki Live2D cards, framing, voice settings, interaction, live preview)
  5. 앱 설정 · 정보 (theme switcher, autostart, auto-update, model folder, version/update button)
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from notification_hub import (
    SOURCE_DISPLAY_LABELS,
    list_running_process_names,
    parse_duration_spec,
)

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

if sys.platform == "win32":
    import winreg

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "AntigravityChan"
WIN_PERSONALIZE_PATH = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
WIN_DWM_PATH = r"Software\Microsoft\Windows\DWM"

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMWCP_ROUND = 2
DWMSBT_MAINWINDOW = 2

PAGE_KEYS: dict[str, int] = {
    "notifications": 0,
    "focus": 0,
    "history": 1,
    "timers": 2,
    "automation": 3,
    "system": 3,
    "mascot": 4,
    "settings": 5,
    "about": 5,
}


# ---------------------------------------------------------------------------
# Windows 11 Native Chrome & Theme Helpers
# ---------------------------------------------------------------------------

def apply_win11_window_chrome(hwnd: int, is_dark: bool) -> bool:
    """Apply native Windows 11 DWM immersive dark mode, rounded corners, and backdrop hint."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        dwmapi = ctypes.windll.dwmapi
        dwm_set = dwmapi.DwmSetWindowAttribute
        dwm_set.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwm_set.restype = ctypes.c_long
        nh = int(hwnd) & 0xFFFFFFFFFFFFFFFF
        if not nh:
            return False
        dark_val = ctypes.c_int(1 if is_dark else 0)
        dwm_set(nh, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        corner_val = ctypes.c_int(DWMWCP_ROUND)
        dwm_set(nh, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(corner_val), ctypes.sizeof(corner_val))
        backdrop_val = ctypes.c_int(DWMSBT_MAINWINDOW)
        dwm_set(nh, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop_val), ctypes.sizeof(backdrop_val))
        return True
    except Exception:
        return False


def detect_windows_light_theme() -> bool:
    """Return True if Windows AppsUseLightTheme is enabled, else False (dark default)."""
    if sys.platform != "win32":
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_PERSONALIZE_PATH, 0, winreg.KEY_READ) as k:
            val, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return bool(int(val))
    except Exception:
        return False


def detect_windows_accent_hex(is_dark: bool) -> str:
    """Read Windows DWM AccentColor (ABGR DWORD) or fall back to standard Windows 11 blue."""
    fallback = "#60CDFF" if is_dark else "#0067C0"
    if sys.platform != "win32":
        return fallback
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_DWM_PATH, 0, winreg.KEY_READ) as k:
            abgr, _ = winreg.QueryValueEx(k, "AccentColor")
            abgr_i = int(abgr) & 0xFFFFFFFF
            r = abgr_i & 0xFF
            g = (abgr_i >> 8) & 0xFF
            b = (abgr_i >> 16) & 0xFF
            # Avoid nearly black/white unreadable accent values
            lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
            if is_dark and lum < 75:
                return fallback
            if (not is_dark) and lum > 205:
                return fallback
            return f"#{r:02X}{g:02X}{b:02X}"
    except Exception:
        return fallback


def resolve_effective_theme(theme_mode: str | None) -> str:
    mode = str(theme_mode or "system").strip().lower()
    if mode in ("dark", "light"):
        return mode
    return "light" if detect_windows_light_theme() else "dark"


def _contrast_text_on(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return "#FFFFFF"
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
    return "#0F172A" if lum > 0.58 else "#FFFFFF"


def _palette(theme: str, accent_hex: str) -> dict[str, str]:
    if theme == "light":
        return {
            "bg": "#F3F3F3",
            "sidebar": "#EFEFEF",
            "card": "#FBFBFB",
            "card_hover": "#F5F5F5",
            "input": "#FFFFFF",
            "border": "#E2E2E2",
            "border_strong": "#C8C8C8",
            "text": "#1A1A1A",
            "text_sec": "#4A4A4A",
            "text_muted": "#6E6E6E",
            "nav_hover": "#E6E6E6",
            "nav_active": "#E2E2E2",
            "btn_bg": "#FFFFFF",
            "btn_hover": "#F5F5F5",
            "btn_pressed": "#EAEAEA",
            "badge_bg": "#EAEAEA",
            "accent": accent_hex,
            "accent_fg": _contrast_text_on(accent_hex),
            "danger": "#C42B1C",
            "warn_bg": "#FFF4CE",
            "warn_fg": "#7C5800",
            "scroll_thumb": "#BDBDBD",
            "thumb_bg": "#E8EBF0",
        }
    return {
        "bg": "#202020",
        "sidebar": "#1C1C1C",
        "card": "#2B2B2B",
        "card_hover": "#323232",
        "input": "#191919",
        "border": "#383838",
        "border_strong": "#4E4E4E",
        "text": "#FFFFFF",
        "text_sec": "#D0D0D0",
        "text_muted": "#9E9E9E",
        "nav_hover": "#2A2A2A",
        "nav_active": "#2D2D2D",
        "btn_bg": "#323232",
        "btn_hover": "#3D3D3D",
        "btn_pressed": "#282828",
        "badge_bg": "#3A3A3A",
        "accent": accent_hex,
        "accent_fg": _contrast_text_on(accent_hex),
        "danger": "#FF99A4",
        "warn_bg": "#433519",
        "warn_fg": "#FCE100",
        "scroll_thumb": "#555555",
        "thumb_bg": "#191919",
    }


def build_fluent_qss(theme: str, accent_hex: str) -> str:
    p = _palette(theme, accent_hex)
    return f"""
QMainWindow, QWidget#root {{
    background-color: {p['bg']};
    color: {p['text']};
    font-family: "Segoe UI Variable Text", "Segoe UI", "Malgun Gothic", sans-serif;
    font-size: 13px;
}}
QFrame#sidebar {{
    background-color: {p['sidebar']};
    border-right: 1px solid {p['border']};
}}
QWidget#content-area {{
    background-color: {p['bg']};
}}
QLabel#app-title {{
    font-size: 15px;
    font-weight: 600;
    color: {p['text']};
}}
QLabel#app-sub {{
    font-size: 11px;
    color: {p['text_muted']};
}}
QLabel#page-title {{
    font-size: 24px;
    font-weight: 600;
    color: {p['text']};
    padding-bottom: 2px;
}}
QLabel#section-header {{
    font-size: 13px;
    font-weight: 600;
    color: {p['text_sec']};
    margin-top: 8px;
    margin-bottom: 2px;
}}
QLabel#card-title {{
    font-size: 13px;
    font-weight: 600;
    color: {p['text']};
}}
QLabel#card-desc {{
    font-size: 11.5px;
    color: {p['text_muted']};
}}
QLabel#timer-display {{
    font-size: 40px;
    font-weight: 600;
    color: {p['text']};
    letter-spacing: 1px;
}}
QLabel#alarm-time {{
    font-size: 18px;
    font-weight: 600;
    color: {p['text']};
}}
QLabel#status-pill {{
    background-color: {p['badge_bg']};
    color: {p['text_sec']};
    border: 1px solid {p['border']};
    border-radius: 10px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#status-pill[dnd="true"] {{
    background-color: {p['warn_bg']};
    color: {p['warn_fg']};
    border-color: {p['warn_fg']};
}}
QLabel.badge {{
    background-color: {p['badge_bg']};
    color: {p['text_sec']};
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10.5px;
    font-weight: 600;
}}
QLabel.badge-accent {{
    background-color: {p['accent']};
    color: {p['accent_fg']};
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10.5px;
    font-weight: 600;
}}
QLabel.badge-warn {{
    background-color: {p['warn_bg']};
    color: {p['warn_fg']};
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10.5px;
    font-weight: 600;
}}
QFrame.setting-card, QFrame.panel-card {{
    background-color: {p['card']};
    border: 1px solid {p['border']};
    border-radius: 8px;
}}
QFrame.model-card {{
    background-color: {p['card']};
    border: 1px solid {p['border']};
    border-radius: 8px;
}}
QFrame.model-card:hover {{
    background-color: {p['card_hover']};
    border-color: {p['border_strong']};
}}
QFrame.model-card[selected="true"] {{
    border: 2px solid {p['accent']};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QWidget#scroll-body {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px 0px;
}}
QScrollBar::handle:vertical {{
    background: {p['scroll_thumb']};
    border-radius: 3px;
    min-height: 28px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}
QPushButton {{
    background-color: {p['btn_bg']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 12.5px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {p['btn_hover']};
    border-color: {p['border_strong']};
}}
QPushButton:pressed {{
    background-color: {p['btn_pressed']};
}}
QPushButton:disabled {{
    color: {p['text_muted']};
}}
QPushButton#accent-btn {{
    background-color: {p['accent']};
    color: {p['accent_fg']};
    border: 1px solid {p['accent']};
    font-weight: 600;
}}
QPushButton#accent-btn:hover {{
    border: 1px solid {p['text']};
}}
QPushButton#subtle-btn {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {p['text_sec']};
    padding: 5px 10px;
}}
QPushButton#subtle-btn:hover {{
    background-color: {p['nav_hover']};
    color: {p['text']};
}}
QPushButton#danger-btn {{
    color: {p['danger']};
}}
QPushButton.seg-btn {{
    padding: 5px 12px;
    border-radius: 6px;
}}
QPushButton.seg-btn[active="true"] {{
    background-color: {p['accent']};
    color: {p['accent_fg']};
    border-color: {p['accent']};
    font-weight: 600;
}}
QLineEdit, QComboBox, QSpinBox {{
    background-color: {p['input']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-bottom: 1.5px solid {p['border_strong']};
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12.5px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-bottom: 2px solid {p['accent']};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {p['card']};
    color: {p['text']};
    border: 1px solid {p['border_strong']};
    selection-background-color: {p['accent']};
    selection-color: {p['accent_fg']};
    outline: 0;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background-color: {p['border_strong']};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background-color: {p['accent']};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background-color: {p['accent']};
    border: 2px solid {p['card']};
}}
QFrame#sep-line {{
    background-color: {p['border']};
    max-height: 1px;
    min-height: 1px;
}}
"""


# ---------------------------------------------------------------------------
# Vector Fluent Line Icons (QPainter)
# ---------------------------------------------------------------------------

def draw_fluent_icon(name: str, color: str, size: int = 18) -> QIcon:
    """Render crisp antialiased Windows 11-style stroke icons."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    pt = QPainter(pix)
    pt.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color))
    pen.setWidthF(max(1.3, size * 0.085))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pt.setPen(pen)
    pt.setBrush(Qt.BrushStyle.NoBrush)

    s = float(size)
    u = s / 20.0

    def p(x: float, y: float) -> QPointF:
        return QPointF(x * u, y * u)

    if name == "bell":
        path = QPainterPath()
        path.moveTo(6 * u, 14 * u)
        path.lineTo(14 * u, 14 * u)
        path.lineTo(15.5 * u, 14 * u)
        path.lineTo(14.5 * u, 9 * u)
        path.arcTo(QRectF(5.5 * u, 3.5 * u, 9 * u, 9 * u), 0, 180)
        path.lineTo(4.5 * u, 14 * u)
        path.lineTo(6 * u, 14 * u)
        pt.drawPath(path)
        pt.drawArc(QRectF(8 * u, 13.5 * u, 4 * u, 3.5 * u), 180 * 16, 180 * 16)
    elif name == "history":
        pt.drawArc(QRectF(3.5 * u, 3.5 * u, 13 * u, 13 * u), 40 * 16, 290 * 16)
        pt.drawLine(p(3.5, 4.5), p(3.5, 8.2))
        pt.drawLine(p(3.5, 8.2), p(7.2, 8.2))
        pt.drawLine(p(10, 6.8), p(10, 10.2))
        pt.drawLine(p(10, 10.2), p(12.8, 11.8))
    elif name == "clock":
        pt.drawEllipse(QRectF(3 * u, 3 * u, 14 * u, 14 * u))
        pt.drawLine(p(10, 6), p(10, 10.2))
        pt.drawLine(p(10, 10.2), p(13.2, 12))
    elif name == "automation":
        pt.drawLine(p(4.5, 7), p(7.5, 10))
        pt.drawLine(p(7.5, 10), p(4.5, 13))
        pt.drawLine(p(9.5, 13.5), p(15, 13.5))
        pt.drawRoundedRect(QRectF(2.5 * u, 3.5 * u, 15 * u, 13 * u), 2 * u, 2 * u)
    elif name == "mascot":
        pt.drawEllipse(QRectF(4 * u, 5 * u, 12 * u, 11.5 * u))
        pt.drawLine(p(5.5, 6), p(4.5, 2.8))
        pt.drawLine(p(4.5, 2.8), p(8.2, 5))
        pt.drawLine(p(14.5, 6), p(15.5, 2.8))
        pt.drawLine(p(15.5, 2.8), p(11.8, 5))
        pt.drawPoint(p(8, 10.2))
        pt.drawPoint(p(12, 10.2))
        pt.drawArc(QRectF(8 * u, 11.2 * u, 4 * u, 2.5 * u), 200 * 16, 140 * 16)
    elif name == "settings":
        pt.drawEllipse(QRectF(7.2 * u, 7.2 * u, 5.6 * u, 5.6 * u))
        pt.drawEllipse(QRectF(4.2 * u, 4.2 * u, 11.6 * u, 11.6 * u))
        for ang_x, ang_y, ex, ey in (
            (10, 2.2, 10, 4.2), (10, 15.8, 10, 17.8),
            (2.2, 10, 4.2, 10), (15.8, 10, 17.8, 10),
        ):
            pt.drawLine(p(ang_x, ang_y), p(ex, ey))
    elif name == "moon":
        path = QPainterPath()
        path.moveTo(13.5 * u, 3.5 * u)
        path.arcTo(QRectF(3.5 * u, 3.5 * u, 13 * u, 13 * u), 65, 235)
        path.quadTo(9.0 * u, 11.0 * u, 13.5 * u, 3.5 * u)
        pt.drawPath(path)
    elif name == "play":
        path = QPainterPath()
        path.moveTo(6.5 * u, 4.5 * u)
        path.lineTo(15.5 * u, 10 * u)
        path.lineTo(6.5 * u, 15.5 * u)
        path.closeSubpath()
        pt.drawPath(path)
    elif name == "pause":
        pt.drawLine(p(7.5, 4.5), p(7.5, 15.5))
        pt.drawLine(p(12.5, 4.5), p(12.5, 15.5))
    elif name == "stop":
        pt.drawRoundedRect(QRectF(5 * u, 5 * u, 10 * u, 10 * u), 1.5 * u, 1.5 * u)
    elif name == "trash":
        pt.drawLine(p(4, 6), p(16, 6))
        pt.drawLine(p(7.8, 6), p(8.2, 3.5))
        pt.drawLine(p(8.2, 3.5), p(11.8, 3.5))
        pt.drawLine(p(11.8, 3.5), p(12.2, 6))
        pt.drawRoundedRect(QRectF(5.5 * u, 6 * u, 9 * u, 10.5 * u), 1.2 * u, 1.2 * u)
        pt.drawLine(p(8.4, 9), p(8.4, 13.5))
        pt.drawLine(p(11.6, 9), p(11.6, 13.5))
    elif name == "copy":
        pt.drawRoundedRect(QRectF(7 * u, 7 * u, 9.5 * u, 9.5 * u), 1.5 * u, 1.5 * u)
        pt.drawLine(p(4, 13), p(4, 4.5))
        pt.drawLine(p(4, 4.5), p(12.5, 4.5))
    elif name == "refresh":
        pt.drawArc(QRectF(3.5 * u, 3.5 * u, 13 * u, 13 * u), 30 * 16, 290 * 16)
        pt.drawLine(p(16.2, 4.2), p(16.2, 8))
        pt.drawLine(p(12.6, 8), p(16.2, 8))
    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3 * u, 5 * u)
        path.lineTo(8 * u, 5 * u)
        path.lineTo(9.8 * u, 7 * u)
        path.lineTo(17 * u, 7 * u)
        path.lineTo(17 * u, 15.5 * u)
        path.lineTo(3 * u, 15.5 * u)
        path.closeSubpath()
        pt.drawPath(path)
    elif name == "shield":
        path = QPainterPath()
        path.moveTo(10 * u, 2.8 * u)
        path.lineTo(16 * u, 5.2 * u)
        path.lineTo(15.2 * u, 11.4 * u)
        path.quadTo(13.2 * u, 15.4 * u, 10 * u, 17.2 * u)
        path.quadTo(6.8 * u, 15.4 * u, 4.8 * u, 11.4 * u)
        path.lineTo(4 * u, 5.2 * u)
        path.closeSubpath()
        pt.drawPath(path)
    elif name == "battery":
        pt.drawRoundedRect(QRectF(2.5 * u, 6 * u, 13.5 * u, 8 * u), 1.5 * u, 1.5 * u)
        pt.drawLine(p(17.5, 8.5), p(17.5, 11.5))
        pt.drawLine(p(5.2, 10), p(9.8, 10))
    elif name == "volume":
        path = QPainterPath()
        path.moveTo(3.5 * u, 8 * u)
        path.lineTo(6.5 * u, 8 * u)
        path.lineTo(10.5 * u, 4.8 * u)
        path.lineTo(10.5 * u, 15.2 * u)
        path.lineTo(6.5 * u, 12 * u)
        path.lineTo(3.5 * u, 12 * u)
        path.closeSubpath()
        pt.drawPath(path)
        pt.drawArc(QRectF(11.5 * u, 7.2 * u, 3.8 * u, 5.6 * u), -60 * 16, 120 * 16)
    elif name == "check":
        pt.drawLine(p(4.2, 10.5), p(8.2, 14.5))
        pt.drawLine(p(8.2, 14.5), p(16, 6))
    elif name == "zap":
        path = QPainterPath()
        path.moveTo(11 * u, 2.8 * u)
        path.lineTo(4.8 * u, 11 * u)
        path.lineTo(10 * u, 11 * u)
        path.lineTo(9 * u, 17.2 * u)
        path.lineTo(15.2 * u, 9 * u)
        path.lineTo(10 * u, 9 * u)
        path.closeSubpath()
        pt.drawPath(path)
    elif name == "plus":
        pt.drawLine(p(10, 4.5), p(10, 15.5))
        pt.drawLine(p(4.5, 10), p(15.5, 10))
    elif name == "monitor":
        pt.drawRoundedRect(QRectF(2.5 * u, 3.8 * u, 15 * u, 10 * u), 1.5 * u, 1.5 * u)
        pt.drawLine(p(10, 13.8), p(10, 16.5))
        pt.drawLine(p(6.8, 16.5), p(13.2, 16.5))
    elif name == "sparkle":
        star = QPainterPath()
        star.moveTo(9.2 * u, 3.2 * u)
        star.quadTo(9.6 * u, 9.2 * u, 15.2 * u, 9.8 * u)
        star.quadTo(9.6 * u, 10.4 * u, 9.2 * u, 16.4 * u)
        star.quadTo(8.8 * u, 10.4 * u, 3.2 * u, 9.8 * u)
        star.quadTo(8.8 * u, 9.2 * u, 9.2 * u, 3.2 * u)
        star.closeSubpath()
        pt.drawPath(star)
        pt.drawLine(p(15.2, 3.5), p(15.2, 6.3))
        pt.drawLine(p(13.8, 4.9), p(16.6, 4.9))
    else:
        pt.drawEllipse(QRectF(4 * u, 4 * u, 12 * u, 12 * u))

    pt.end()
    return QIcon(pix)


# ---------------------------------------------------------------------------
# Autostart & Thumbnail Helpers
# ---------------------------------------------------------------------------

def _is_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, RUN_REG_NAME)
            return True
    except Exception:
        return False


def _set_autostart(enabled: bool, command: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_REG_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(k, RUN_REG_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


def _find_thumb_path(model: dict[str, Any], root_dir: Path, custom_dir: Path | None) -> Path | None:
    def resolve_rel(rel: str) -> Path | None:
        r = rel.lstrip("/\\").replace("\\", "/")
        if r.startswith("custom_models/") and custom_dir is not None:
            p = custom_dir / r[len("custom_models/"):]
            if p.exists():
                return p
        p = root_dir / r
        return p if p.exists() else None

    mid = str(model.get("id", "")).strip()
    if mid:
        id_thumb = root_dir / "models" / mid / "thumb.png"
        if id_thumb.exists():
            return id_thumb
        if custom_dir is not None:
            custom_thumb = custom_dir / mid / "thumb.png"
            if custom_thumb.exists():
                return custom_thumb
    if model.get("model3"):
        m3 = resolve_rel(model["model3"])
        if m3:
            if (m3.parent / "thumb.png").exists():
                return m3.parent / "thumb.png"
            for p in sorted(m3.parent.rglob("texture_00.png")):
                return p
            for p in sorted(m3.parent.rglob("*.png")):
                return p
    return None


def _make_card_pixmap(
    model: dict[str, Any],
    root_dir: Path,
    custom_dir: Path | None,
    bg_hex: str,
    w: int = 210,
    h: int = 122,
) -> QPixmap:
    pix = QPixmap(w, h)
    pix.fill(QColor(bg_hex))
    src = _find_thumb_path(model, root_dir, custom_dir)
    if src is not None:
        img = QPixmap(str(src))
        if not img.isNull():
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            scaled = img.scaled(w - 4, h - 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap((w - scaled.width()) // 2, h - scaled.height(), scaled)
            painter.end()
            return pix
    painter = QPainter(pix)
    painter.setPen(QColor("#8E8E8E"))
    f = painter.font()
    f.setPointSize(16)
    f.setBold(True)
    painter.setFont(f)
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "Live2D")
    painter.end()
    return pix


def _format_mmss(total_sec: int) -> str:
    sec = max(0, int(total_sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


# ---------------------------------------------------------------------------
# Custom Fluent Controls
# ---------------------------------------------------------------------------

class FluentToggleSwitch(QAbstractButton):
    """Authentic Windows 11 44x22 animated pill toggle switch."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._knob_pos = 1.0 if checked else 0.0
        self._theme = "dark"
        self._accent = QColor("#60CDFF")
        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setCheckable(True)
        self.setFixedSize(44, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setChecked(bool(checked))
        self.toggled.connect(self._animate_to)

    def apply_palette(self, theme: str, accent_hex: str) -> None:
        self._theme = theme
        self._accent = QColor(accent_hex)
        self.update()

    def get_knob_pos(self) -> float:
        return self._knob_pos

    def set_knob_pos(self, val: float) -> None:
        self._knob_pos = float(val)
        self.update()

    knobPos = Property(float, get_knob_pos, set_knob_pos)

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(bool(checked))
        if hasattr(self, "_anim"):
            self._anim.stop()
        self._knob_pos = 1.0 if checked else 0.0
        self.update()

    def _animate_to(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._knob_pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(44, 22)

    def paintEvent(self, _event) -> None:  # noqa: N802
        pt = QPainter(self)
        pt.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        r = rect.height() / 2.0
        if self.isChecked():
            fill = QColor(self._accent)
            if not self.isEnabled():
                fill.setAlpha(120)
            pt.setPen(Qt.PenStyle.NoPen)
            pt.setBrush(fill)
            pt.drawRoundedRect(rect, r, r)
            knob_color = QColor(_contrast_text_on(self._accent.name()))
        else:
            border_c = QColor("#8D8D8D" if self._theme == "dark" else "#6A6A6A")
            bg_c = QColor("#202020" if self._theme == "dark" else "#FBFBFB")
            pt.setPen(QPen(border_c, 1.2))
            pt.setBrush(bg_c)
            pt.drawRoundedRect(rect, r, r)
            knob_color = border_c

        d = 12.0 if not self.isChecked() else 14.0
        travel = self.width() - 2.0 * 4.5 - d
        kx = 4.5 + travel * self._knob_pos
        ky = (self.height() - d) / 2.0
        pt.setPen(Qt.PenStyle.NoPen)
        pt.setBrush(knob_color)
        pt.drawEllipse(QRectF(kx, ky, d, d))
        pt.end()


class FluentNavButton(QPushButton):
    """Windows 11 NavigationView sidebar item with 3x16 left Accent pill."""

    def __init__(self, text: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._icon_name = icon_name
        self._active = False
        self._hovered = False
        self._theme = "dark"
        self._accent = "#60CDFF"
        self.setFixedHeight(38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.apply_palette("dark", "#60CDFF")

    def apply_palette(self, theme: str, accent_hex: str) -> None:
        self._theme = theme
        self._accent = accent_hex
        p = _palette(theme, accent_hex)
        icon_col = p["text"] if self._active else p["text_sec"]
        self.setIcon(draw_fluent_icon(self._icon_name, icon_col, 17))
        self.setIconSize(QSize(17, 17))
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        self.apply_palette(self._theme, self._accent)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        pt = QPainter(self)
        pt.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p = _palette(self._theme, self._accent)
        if self._active or self._hovered:
            bg = QColor(p["nav_active"] if self._active else p["nav_hover"])
            pt.setPen(Qt.PenStyle.NoPen)
            pt.setBrush(bg)
            pt.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 6, 6)
        if self._active:
            pt.setPen(Qt.PenStyle.NoPen)
            pt.setBrush(QColor(self._accent))
            pt.drawRoundedRect(QRectF(2, (self.height() - 16) / 2.0, 3.0, 16.0), 1.5, 1.5)

        pix = self.icon().pixmap(17, 17)
        pt.drawPixmap(14, (self.height() - 17) // 2, pix)

        f = pt.font()
        f.setPointSize(10)
        f.setWeight(f.Weight.DemiBold if self._active else f.Weight.Normal)
        pt.setFont(f)
        pt.setPen(QColor(p["text"] if self._active else p["text_sec"]))
        pt.drawText(
            QRectF(40, 0, self.width() - 46, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text(),
        )
        pt.end()


class SettingCard(QFrame):
    """Standard Windows 11 Settings horizontal row card."""

    def __init__(
        self,
        title: str,
        description: str = "",
        icon_name: str = "",
        trailing: QWidget | None = None,
    ) -> None:
        super().__init__()
        self.setProperty("class", "setting-card")
        self.setMinimumHeight(56)
        self._icon_name = icon_name
        self._icon_lbl: QLabel | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 11, 16, 11)
        lay.setSpacing(14)

        if icon_name:
            self._icon_lbl = QLabel()
            self._icon_lbl.setFixedSize(20, 20)
            self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(self._icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        lbl_t = QLabel(title)
        lbl_t.setObjectName("card-title")
        text_col.addWidget(lbl_t)
        if description:
            lbl_d = QLabel(description)
            lbl_d.setObjectName("card-desc")
            lbl_d.setWordWrap(True)
            text_col.addWidget(lbl_d)
        lay.addLayout(text_col, 1)

        if trailing is not None:
            lay.addWidget(trailing, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def refresh_icon(self, color: str) -> None:
        if self._icon_lbl is not None and self._icon_name:
            self._icon_lbl.setPixmap(draw_fluent_icon(self._icon_name, color, 18).pixmap(18, 18))


def _dispose_layout_widget(layout: Any, widget: QWidget | None) -> None:
    """Safely remove and schedule deletion of a widget without promoting it to a transient top-level HWND."""
    if widget is None:
        return
    try:
        anim = getattr(widget, "_anim", None)
        if anim is not None:
            anim.stop()
    except Exception:
        pass
    try:
        if layout is not None:
            layout.removeWidget(widget)
    except Exception:
        pass
    try:
        widget.hide()
        widget.deleteLater()
    except Exception:
        pass


class ModelCard(QFrame):
    clicked = Signal(str)

    def __init__(self, model: dict[str, Any], thumb: QPixmap, selected: bool, thumb_bg: str) -> None:
        super().__init__()
        self.model_id = model["id"]
        self.setProperty("class", "model-card")
        self.setProperty("selected", "true" if selected else "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(204)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)

        img_lbl = QLabel()
        img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_lbl.setPixmap(thumb)
        img_lbl.setStyleSheet(f"border-radius: 6px; background-color: {thumb_bg};")
        lay.addWidget(img_lbl)

        name_lbl = QLabel(model.get("name", self.model_id))
        name_lbl.setWordWrap(True)
        name_lbl.setObjectName("card-title")
        lay.addWidget(name_lbl)

        badges = QHBoxLayout()
        badges.setSpacing(4)
        self._badge_kind = QLabel("Live2D")
        self._badge_kind.setProperty("class", "badge-accent" if selected else "badge")
        badges.addWidget(self._badge_kind)
        if model.get("voiceProfile"):
            b_voice = QLabel("음성")
            b_voice.setProperty("class", "badge")
            badges.addWidget(b_voice)
        badges.addStretch(1)
        lay.addLayout(badges)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self._badge_kind.setProperty("class", "badge-accent" if selected else "badge")
        self._badge_kind.style().unpolish(self._badge_kind)
        self._badge_kind.style().polish(self._badge_kind)
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        is_left = event.button() == Qt.MouseButton.LeftButton
        super().mousePressEvent(event)
        if is_left:
            mid = self.model_id
            QTimer.singleShot(0, lambda: self.clicked.emit(mid))


class AccessoryCard(QFrame):
    """Compact Fluent accessory toggle card (58px tall, 40x40 PNG thumbnail)."""

    clicked = Signal(str)

    def __init__(self, accessory: dict[str, Any], thumb: QPixmap, selected: bool, thumb_bg: str) -> None:
        super().__init__()
        self.accessory_id = str(accessory["id"])
        self.setProperty("class", "model-card")
        self.setProperty("selected", "true" if selected else "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(58)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 10, 6)
        lay.setSpacing(10)

        img_lbl = QLabel()
        img_lbl.setFixedSize(44, 44)
        img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_lbl.setPixmap(thumb)
        img_lbl.setStyleSheet(f"border-radius: 6px; background-color: {thumb_bg};")
        lay.addWidget(img_lbl)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        lbl_name = QLabel(str(accessory.get("name") or self.accessory_id))
        lbl_name.setObjectName("card-title")
        lbl_desc = QLabel(str(accessory.get("desc") or ""))
        lbl_desc.setObjectName("card-desc")
        text_col.addWidget(lbl_name)
        text_col.addWidget(lbl_desc)
        lay.addLayout(text_col, 1)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        is_left = event.button() == Qt.MouseButton.LeftButton
        super().mousePressEvent(event)
        if is_left:
            aid = self.accessory_id
            QTimer.singleShot(0, lambda: self.clicked.emit(aid))


# ---------------------------------------------------------------------------
# Main Control Panel Window
# ---------------------------------------------------------------------------

class ControlPanelWindow(QMainWindow):
    def __init__(
        self,
        *,
        get_models: Callable[[], list[dict[str, Any]]],
        get_settings: Callable[[], dict[str, Any]],
        on_patch_settings: Callable[[dict[str, Any]], None],
        on_trigger: Callable[[dict[str, Any]], None],
        on_reload_models: Callable[[], None] | None = None,
        root_dir: Path,
        models_dir: Path,
        custom_models_dir: Path | None = None,
        motions: list[tuple[str, str]],
        source_items: list[tuple[str, str, str]],
        autostart_cmd: str,
        app_icon: QIcon | None = None,
        on_install_hooks: Callable[[], str] | None = None,
        app_version: str = "1.5.1",
        on_check_update: Callable[[bool], None] | None = None,
        on_preview_voice: Callable[[], None] | None = None,
        get_monitors: Callable[[], list[dict[str, Any]]] | None = None,
        get_accessory_catalog: Callable[[], dict[str, Any]] | None = None,
        history_store: Any = None,
        scheduler: Any = None,
    ) -> None:
        super().__init__()
        self._get_models = get_models
        self._get_settings = get_settings
        self._on_patch = on_patch_settings
        self._on_trigger = on_trigger
        self._on_reload = on_reload_models
        self._root_dir = root_dir
        self._models_dir = models_dir
        self._custom_models_dir = custom_models_dir or models_dir
        self._motions = motions
        self._source_items = source_items
        self._autostart_cmd = autostart_cmd
        self._on_install_hooks = on_install_hooks
        self._app_version = app_version
        self._on_check_update = on_check_update
        self._on_preview_voice = on_preview_voice
        self._get_monitors = get_monitors
        self._get_accessory_catalog = get_accessory_catalog
        self._history_store = history_store
        self._scheduler = scheduler

        self._building = False
        self._refresh_scheduled = False
        self._current_theme = "dark"
        self._current_accent = "#60CDFF"
        self._cards: list[ModelCard] = []
        self._acc_cards: list[AccessoryCard] = []
        self._preset_buttons: list[tuple[list[str], QPushButton]] = []
        self._last_model_grid_sig: tuple[Any, ...] | None = None
        self._last_acc_grid_sig: tuple[Any, ...] | None = None
        self._last_preset_sig: tuple[Any, ...] | None = None
        self._pending_volume_val: int | None = None
        self._pending_scale_val: int | None = None
        self._vol_debounce = QTimer(self)
        self._vol_debounce.setSingleShot(True)
        self._vol_debounce.setInterval(100)
        self._vol_debounce.timeout.connect(self._flush_volume_patch)
        self._scale_debounce = QTimer(self)
        self._scale_debounce.setSingleShot(True)
        self._scale_debounce.setInterval(100)
        self._scale_debounce.timeout.connect(self._flush_scale_patch)
        self._nav_buttons: list[FluentNavButton] = []
        self._setting_cards: list[SettingCard] = []
        self._switches: list[FluentToggleSwitch] = []
        self._src_switches: dict[str, FluentToggleSwitch] = {}
        self._latest_update_version: str | None = None

        self.setWindowTitle("알림 허브")
        self.resize(980, 680)
        self.setMinimumSize(860, 580)
        if app_icon is not None and not app_icon.isNull():
            self.setWindowIcon(app_icon)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        main_lay = QHBoxLayout(root)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # ---- Left Sidebar (220px) ----
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(12, 16, 12, 14)
        sb_lay.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        lbl_logo = QLabel()
        lbl_logo.setFixedSize(28, 28)
        if app_icon is not None and not app_icon.isNull():
            lbl_logo.setPixmap(app_icon.pixmap(28, 28))
        else:
            lbl_logo.setPixmap(draw_fluent_icon("bell", "#60CDFF", 24).pixmap(24, 24))
        brand_row.addWidget(lbl_logo)
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        lbl_app = QLabel("알림 허브")
        lbl_app.setObjectName("app-title")
        lbl_ver = QLabel(f"후부키 에디션 · v{app_version}")
        lbl_ver.setObjectName("app-sub")
        brand_col.addWidget(lbl_app)
        brand_col.addWidget(lbl_ver)
        brand_row.addLayout(brand_col, 1)
        sb_lay.addLayout(brand_row)

        sb_lay.addSpacing(8)
        self.lbl_dnd_pill = QLabel("알림 활성")
        self.lbl_dnd_pill.setObjectName("status-pill")
        self.lbl_dnd_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_lay.addWidget(self.lbl_dnd_pill)
        sb_lay.addSpacing(10)

        nav_specs = [
            ("알림 및 집중", "bell"),
            ("알림 기록", "history"),
            ("타이머 · 집중 세션", "clock"),
            ("자동화 · 시스템", "automation"),
            ("마스코트 · 음성", "mascot"),
            ("앱 설정 · 정보", "settings"),
        ]
        for idx, (lbl, icon_nm) in enumerate(nav_specs):
            btn = FluentNavButton(lbl, icon_nm)
            btn.clicked.connect(lambda _checked=False, i=idx: self.open_page(i))
            sb_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_lay.addStretch(1)
        sep = QFrame()
        sep.setObjectName("sep-line")
        sb_lay.addWidget(sep)
        sb_lay.addSpacing(6)

        self.lbl_today_count = QLabel("오늘 수신 알림 0건")
        self.lbl_today_count.setObjectName("card-desc")
        sb_lay.addWidget(self.lbl_today_count)

        sb_quick_row = QHBoxLayout()
        sb_quick_row.setSpacing(6)
        self.btn_sb_dnd = QPushButton("방해 금지")
        self.btn_sb_dnd.clicked.connect(self._toggle_sidebar_dnd)
        self.btn_sb_test = QPushButton("테스트")
        self.btn_sb_test.clicked.connect(lambda: self._emit_test(None, "happy"))
        sb_quick_row.addWidget(self.btn_sb_dnd)
        sb_quick_row.addWidget(self.btn_sb_test)
        sb_lay.addLayout(sb_quick_row)

        main_lay.addWidget(sidebar)

        # ---- Right Stacked Pages ----
        content_wrap = QWidget()
        content_wrap.setObjectName("content-area")
        c_lay = QVBoxLayout(content_wrap)
        c_lay.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        c_lay.addWidget(self.stack)
        main_lay.addWidget(content_wrap, 1)

        self.stack.addWidget(self._build_page_notifications())
        self.stack.addWidget(self._build_page_history())
        self.stack.addWidget(self._build_page_timers())
        self.stack.addWidget(self._build_page_automation())
        self.stack.addWidget(self._build_page_mascot())
        self.stack.addWidget(self._build_page_settings())

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._on_tick)

        self.apply_theme()
        self.open_page(0)
        self.refresh_all()

    # ---- Helper Builders ----

    def _make_page_shell(self, title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(28, 22, 20, 12)
        outer.setSpacing(10)

        lbl_t = QLabel(title)
        lbl_t.setObjectName("page-title")
        outer.addWidget(lbl_t)
        if subtitle:
            lbl_s = QLabel(subtitle)
            lbl_s.setObjectName("card-desc")
            outer.addWidget(lbl_s)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("scroll-body")
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 4, 10, 18)
        body_lay.setSpacing(8)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        return page, body_lay

    def _add_section_header(self, layout: QVBoxLayout, text: str) -> None:
        lbl = QLabel(text)
        lbl.setObjectName("section-header")
        layout.addWidget(lbl)

    def _new_switch(self, checked: bool = False) -> FluentToggleSwitch:
        sw = FluentToggleSwitch(checked)
        self._switches.append(sw)
        return sw

    def _new_setting_card(self, title: str, desc: str = "", icon_name: str = "", trailing: QWidget | None = None) -> SettingCard:
        card = SettingCard(title, desc, icon_name, trailing)
        self._setting_cards.append(card)
        return card

    # ---- Page 0: 알림 및 집중 ----

    def _build_page_notifications(self) -> QWidget:
        page, lay = self._make_page_shell("알림 및 집중", "수신할 알림 카테고리와 방해 금지 규칙을 설정합니다.")

        dnd_wrap = QWidget()
        dnd_row = QHBoxLayout(dnd_wrap)
        dnd_row.setContentsMargins(0, 0, 0, 0)
        dnd_row.setSpacing(10)
        self.cmb_dnd_dur = QComboBox()
        for mins, lbl in ((0, "해제할 때까지"), (30, "30분"), (60, "1시간"), (120, "2시간")):
            self.cmb_dnd_dur.addItem(lbl, mins)
        self.sw_dnd = self._new_switch(False)
        self.sw_dnd.toggled.connect(self._on_dnd_toggled)
        dnd_row.addWidget(self.cmb_dnd_dur)
        dnd_row.addWidget(self.sw_dnd)
        lay.addWidget(self._new_setting_card("방해 금지 모드", "켜져 있는 동안 팝업을 숨기고 알림 기록에만 저장합니다.", "moon", dnd_wrap))

        self.sw_dnd_fs = self._new_switch(True)
        self.sw_dnd_fs.toggled.connect(lambda c: None if self._building else self._on_patch({"dnd_fullscreen": bool(c)}))
        lay.addWidget(self._new_setting_card("전체 화면 자동 방해 금지", "게임·영상·발표 등 전체 화면 앱이 열려 있으면 알림을 숨깁니다.", "shield", self.sw_dnd_fs))

        quiet_wrap = QWidget()
        q_row = QHBoxLayout(quiet_wrap)
        q_row.setContentsMargins(0, 0, 0, 0)
        q_row.setSpacing(6)
        self.txt_q_start = QLineEdit("23:00")
        self.txt_q_start.setFixedWidth(64)
        self.txt_q_end = QLineEdit("08:00")
        self.txt_q_end.setFixedWidth(64)
        btn_q_apply = QPushButton("적용")
        btn_q_apply.clicked.connect(self._apply_quiet_hours)
        self.sw_quiet = self._new_switch(False)
        self.sw_quiet.toggled.connect(lambda c: None if self._building else self._on_patch({"quiet_hours_enabled": bool(c)}))
        q_row.addWidget(self.txt_q_start)
        q_row.addWidget(QLabel("~"))
        q_row.addWidget(self.txt_q_end)
        q_row.addWidget(btn_q_apply)
        q_row.addSpacing(4)
        q_row.addWidget(self.sw_quiet)
        lay.addWidget(self._new_setting_card("방해 금지 시간대", "매일 지정된 시간(야간 포함) 동안 알림을 조용히 보관합니다.", "clock", quiet_wrap))

        self._add_section_header(lay, "알림 카테고리")
        for key, label, _short in self._source_items:
            sw = self._new_switch(True)
            sw.toggled.connect(lambda c, k=key: None if self._building else self._on_patch({"sources": {k: bool(c)}}))
            self._src_switches[key] = sw
            parts = label.split("(", 1)
            title = parts[0].strip()
            desc = parts[1].rstrip(")").strip() if len(parts) > 1 else ""
            icon_nm = "clock" if key == "timers" else ("automation" if key == "cli_webhook" else ("battery" if key == "pc_monitor" else "bell"))
            lay.addWidget(self._new_setting_card(title, desc, icon_nm, sw))

        self._add_section_header(lay, "앱 · 키워드 필터")
        flt_card = QFrame()
        flt_card.setProperty("class", "panel-card")
        f_lay = QVBoxLayout(flt_card)
        f_lay.setContentsMargins(16, 14, 16, 14)
        f_lay.setSpacing(10)

        self.txt_muted_apps = QLineEdit()
        self.txt_muted_apps.setPlaceholderText("예: Steam, 광고, 업데이트 (쉼표로 구분)")
        self.txt_muted_kws = QLineEdit()
        self.txt_muted_kws.setPlaceholderText("예: 프로모션, 이벤트 (쉼표로 구분)")
        self.txt_prio_kws = QLineEdit()
        self.txt_prio_kws.setPlaceholderText("예: 긴급, 장애, 배터리 (방해 금지 중에도 표시)")

        for lbl_txt, ed in (
            ("차단할 앱 이름 (기록·팝업 모두 숨김)", self.txt_muted_apps),
            ("차단할 키워드 (기록·팝업 모두 숨김)", self.txt_muted_kws),
            ("긴급 통과 키워드 (방해 금지 무시하고 표시)", self.txt_prio_kws),
        ):
            r = QVBoxLayout()
            r.setSpacing(4)
            lb = QLabel(lbl_txt)
            lb.setObjectName("card-desc")
            r.addWidget(lb)
            r.addWidget(ed)
            f_lay.addLayout(r)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_apply_flt = QPushButton("필터 저장")
        btn_apply_flt.setObjectName("accent-btn")
        btn_apply_flt.clicked.connect(self._apply_filters)
        btn_row.addWidget(btn_apply_flt)
        f_lay.addLayout(btn_row)
        lay.addWidget(flt_card)
        lay.addStretch(1)
        return page

    # ---- Page 1: 알림 기록 ----

    def _build_page_history(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(28, 22, 20, 12)
        outer.setSpacing(10)

        lbl_t = QLabel("알림 기록")
        lbl_t.setObjectName("page-title")
        outer.addWidget(lbl_t)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.txt_hist_search = QLineEdit()
        self.txt_hist_search.setPlaceholderText("앱 이름이나 알림 내용 검색...")
        self.txt_hist_search.textChanged.connect(self.refresh_history)
        self.cmb_hist_src = QComboBox()
        self.cmb_hist_src.addItem("모든 카테고리", "all")
        for key, _lbl, short in self._source_items:
            self.cmb_hist_src.addItem(short, key)
        self.cmb_hist_src.currentIndexChanged.connect(self.refresh_history)
        btn_ref = QPushButton("새로고침")
        btn_ref.clicked.connect(self.refresh_history)
        btn_clr = QPushButton("기록 비우기")
        btn_clr.setObjectName("danger-btn")
        btn_clr.clicked.connect(self._clear_history)
        bar.addWidget(self.txt_hist_search, 1)
        bar.addWidget(self.cmb_hist_src)
        bar.addWidget(btn_ref)
        bar.addWidget(btn_clr)
        outer.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.hist_container = QWidget()
        self.hist_container.setObjectName("scroll-body")
        self.hist_lay = QVBoxLayout(self.hist_container)
        self.hist_lay.setContentsMargins(0, 4, 10, 18)
        self.hist_lay.setSpacing(6)
        scroll.setWidget(self.hist_container)
        outer.addWidget(scroll, 1)
        return page

    # ---- Page 2: 타이머 · 집중 세션 ----

    def _build_page_timers(self) -> QWidget:
        page, lay = self._make_page_shell("타이머 · 집중 세션", "뽀모도로 집중 타이머, 빠른 카운트다운, 예약 알람을 관리합니다.")

        # Pomodoro card
        pomo_card = QFrame()
        pomo_card.setProperty("class", "panel-card")
        pl = QVBoxLayout(pomo_card)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.setSpacing(10)

        pomo_top = QHBoxLayout()
        p_info = QVBoxLayout()
        p_info.setSpacing(2)
        p_title = QLabel("뽀모도로 집중 세션")
        p_title.setObjectName("card-title")
        self.lbl_pomo_phase = QLabel("대기 중 · 1회차")
        self.lbl_pomo_phase.setObjectName("card-desc")
        p_info.addWidget(p_title)
        p_info.addWidget(self.lbl_pomo_phase)
        pomo_top.addLayout(p_info, 1)

        self.lbl_pomo_clock = QLabel("25:00")
        self.lbl_pomo_clock.setObjectName("timer-display")
        pomo_top.addWidget(self.lbl_pomo_clock)
        pl.addLayout(pomo_top)

        pomo_ctrl = QHBoxLayout()
        pomo_ctrl.setSpacing(8)
        self.spn_pomo_focus = QSpinBox()
        self.spn_pomo_focus.setRange(1, 180)
        self.spn_pomo_focus.setValue(25)
        self.spn_pomo_focus.setSuffix("분 집중")
        self.spn_pomo_break = QSpinBox()
        self.spn_pomo_break.setRange(1, 60)
        self.spn_pomo_break.setValue(5)
        self.spn_pomo_break.setSuffix("분 휴식")
        self.sw_pomo_dnd = self._new_switch(True)
        lbl_pd = QLabel("집중 중 방해 금지")
        lbl_pd.setObjectName("card-desc")
        btn_pomo_start = QPushButton("시작")
        btn_pomo_start.setObjectName("accent-btn")
        btn_pomo_start.clicked.connect(self._start_pomo)
        self.btn_pomo_pause = QPushButton("일시정지")
        self.btn_pomo_pause.clicked.connect(self._pause_pomo)
        btn_pomo_stop = QPushButton("초기화")
        btn_pomo_stop.clicked.connect(self._stop_pomo)
        pomo_ctrl.addWidget(self.spn_pomo_focus)
        pomo_ctrl.addWidget(self.spn_pomo_break)
        pomo_ctrl.addWidget(lbl_pd)
        pomo_ctrl.addWidget(self.sw_pomo_dnd)
        pomo_ctrl.addStretch(1)
        pomo_ctrl.addWidget(btn_pomo_start)
        pomo_ctrl.addWidget(self.btn_pomo_pause)
        pomo_ctrl.addWidget(btn_pomo_stop)
        pl.addLayout(pomo_ctrl)
        lay.addWidget(pomo_card)

        # Quick Timer card
        t_card = QFrame()
        t_card.setProperty("class", "panel-card")
        tl = QVBoxLayout(t_card)
        tl.setContentsMargins(18, 16, 18, 16)
        tl.setSpacing(10)

        t_top = QHBoxLayout()
        t_info = QVBoxLayout()
        t_title = QLabel("빠른 타이머")
        t_title.setObjectName("card-title")
        self.lbl_timer_label = QLabel("프리셋을 누르거나 직접 시간을 입력하세요.")
        self.lbl_timer_label.setObjectName("card-desc")
        t_info.addWidget(t_title)
        t_info.addWidget(self.lbl_timer_label)
        t_top.addLayout(t_info, 1)
        self.lbl_timer_clock = QLabel("00:00")
        self.lbl_timer_clock.setObjectName("timer-display")
        t_top.addWidget(self.lbl_timer_clock)
        tl.addLayout(t_top)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        for sec, lbl in ((60, "1분"), (300, "5분"), (600, "10분"), (1800, "30분")):
            b = QPushButton(lbl)
            b.clicked.connect(lambda _c=False, s=sec, l=lbl: self._start_quick_timer(s, f"{l} 타이머"))
            preset_row.addWidget(b)
        self.txt_timer_spec = QLineEdit()
        self.txt_timer_spec.setPlaceholderText("예: 15m, 90s, 1:30")
        self.txt_timer_spec.setFixedWidth(120)
        self.txt_timer_lbl = QLineEdit()
        self.txt_timer_lbl.setPlaceholderText("라벨 (예: 라면)")
        btn_t_start = QPushButton("시작")
        btn_t_start.setObjectName("accent-btn")
        btn_t_start.clicked.connect(self._start_custom_timer)
        self.btn_t_pause = QPushButton("일시정지")
        self.btn_t_pause.clicked.connect(self._pause_timer)
        btn_t_cancel = QPushButton("취소")
        btn_t_cancel.clicked.connect(self._cancel_timer)
        preset_row.addWidget(self.txt_timer_spec)
        preset_row.addWidget(self.txt_timer_lbl, 1)
        preset_row.addWidget(btn_t_start)
        preset_row.addWidget(self.btn_t_pause)
        preset_row.addWidget(btn_t_cancel)
        tl.addLayout(preset_row)
        lay.addWidget(t_card)

        # Scheduled Alarms
        self._add_section_header(lay, "예약 알람 · 리마인더")
        al_add_card = QFrame()
        al_add_card.setProperty("class", "panel-card")
        al_add = QHBoxLayout(al_add_card)
        al_add.setContentsMargins(14, 12, 14, 12)
        al_add.setSpacing(8)
        self.txt_alarm_time = QLineEdit("09:00")
        self.txt_alarm_time.setFixedWidth(74)
        self.txt_alarm_label = QLineEdit()
        self.txt_alarm_label.setPlaceholderText("알람 내용 (예: 물 마시기, 데일리 스크럼)")
        self.cmb_alarm_repeat = QComboBox()
        for val, lbl in (("daily", "매일"), ("weekdays", "평일"), ("once", "한 번만")):
            self.cmb_alarm_repeat.addItem(lbl, val)
        btn_al_add = QPushButton("알람 추가")
        btn_al_add.setObjectName("accent-btn")
        btn_al_add.clicked.connect(self._add_alarm)
        al_add.addWidget(self.txt_alarm_time)
        al_add.addWidget(self.txt_alarm_label, 1)
        al_add.addWidget(self.cmb_alarm_repeat)
        al_add.addWidget(btn_al_add)
        lay.addWidget(al_add_card)

        self.alarms_lay = QVBoxLayout()
        self.alarms_lay.setSpacing(6)
        lay.addLayout(self.alarms_lay)
        lay.addStretch(1)
        return page

    # ---- Page 3: 자동화 · 시스템 ----

    def _build_page_automation(self) -> QWidget:
        page, lay = self._make_page_shell("자동화 · 시스템", "PC 상태 감시, 명령줄/웹훅 자동화, 선택적 AI 에이전트 연동을 설정합니다.")

        self._add_section_header(lay, "PC 상태 모니터")
        bat_wrap = QWidget()
        br = QHBoxLayout(bat_wrap)
        br.setContentsMargins(0, 0, 0, 0)
        br.setSpacing(8)
        self.spn_bat = QSpinBox()
        self.spn_bat.setRange(5, 90)
        self.spn_bat.setSuffix("% 이하")
        self.spn_bat.valueChanged.connect(lambda v: None if self._building else self._on_patch({"battery_threshold": int(v)}))
        self.sw_bat = self._new_switch(True)
        self.sw_bat.toggled.connect(lambda c: None if self._building else self._on_patch({"monitor_battery": bool(c)}))
        br.addWidget(self.spn_bat)
        br.addWidget(self.sw_bat)
        lay.addWidget(self._new_setting_card("배터리 부족 경고", "충전기가 분리된 상태에서 설정한 잔량 이하로 떨어지면 알려줍니다.", "battery", bat_wrap))

        res_wrap = QWidget()
        rr = QHBoxLayout(res_wrap)
        rr.setContentsMargins(0, 0, 0, 0)
        rr.setSpacing(8)
        self.spn_ram = QSpinBox()
        self.spn_ram.setRange(60, 99)
        self.spn_ram.setSuffix("% RAM")
        self.spn_ram.valueChanged.connect(lambda v: None if self._building else self._on_patch({"ram_threshold": int(v)}))
        self.spn_disk = QSpinBox()
        self.spn_disk.setRange(1, 100)
        self.spn_disk.setSuffix("GB 디스크")
        self.spn_disk.valueChanged.connect(lambda v: None if self._building else self._on_patch({"disk_threshold_gb": int(v)}))
        self.sw_res = self._new_switch(False)
        self.sw_res.toggled.connect(lambda c: None if self._building else self._on_patch({"monitor_resources": bool(c)}))
        rr.addWidget(self.spn_ram)
        rr.addWidget(self.spn_disk)
        rr.addWidget(self.sw_res)
        lay.addWidget(self._new_setting_card("메모리 · 저장공간 경고", "30분 간격으로 과부하 및 용량 부족 상태를 감지합니다.", "zap", res_wrap))

        proc_card = QFrame()
        proc_card.setProperty("class", "panel-card")
        proc_l = QVBoxLayout(proc_card)
        proc_l.setContentsMargins(16, 12, 16, 12)
        proc_l.setSpacing(8)
        pt = QLabel("프로세스 종료 감지")
        pt.setObjectName("card-title")
        pd = QLabel("렌더링·압축·빌드 등 지정한 프로세스가 종료되면 완료 알림을 보냅니다.")
        pd.setObjectName("card-desc")
        proc_l.addWidget(pt)
        proc_l.addWidget(pd)

        picker_row = QHBoxLayout()
        self.cmb_procs = QComboBox()
        btn_proc_ref = QPushButton("목록 갱신")
        btn_proc_ref.clicked.connect(self._refresh_process_combo)
        btn_proc_add = QPushButton("감시 추가")
        btn_proc_add.clicked.connect(self._add_selected_process)
        picker_row.addWidget(self.cmb_procs, 1)
        picker_row.addWidget(btn_proc_ref)
        picker_row.addWidget(btn_proc_add)
        proc_l.addLayout(picker_row)

        watched_row = QHBoxLayout()
        self.txt_watched_procs = QLineEdit()
        self.txt_watched_procs.setPlaceholderText("예: blender.exe, ffmpeg.exe (쉼표로 구분)")
        btn_proc_save = QPushButton("저장")
        btn_proc_save.setObjectName("accent-btn")
        btn_proc_save.clicked.connect(self._save_watched_procs)
        watched_row.addWidget(self.txt_watched_procs, 1)
        watched_row.addWidget(btn_proc_save)
        proc_l.addLayout(watched_row)
        lay.addWidget(proc_card)

        self._add_section_header(lay, "명령어 · 로컬 웹훅 연동")
        wh_card = QFrame()
        wh_card.setProperty("class", "panel-card")
        wl = QVBoxLayout(wh_card)
        wl.setContentsMargins(16, 14, 16, 14)
        wl.setSpacing(8)
        snippets = [
            ("명령 완료 감지", 'Antigravity-chan.exe --run --label "빌드" -- npm run build'),
            ("즉시 알림 전송", 'Antigravity-chan.exe --notify "작업이 끝났어요!" --app "스크립트"'),
            ("로컬 웹훅 API", 'curl -X POST http://127.0.0.1:47821/api/webhook -H "Content-Type: application/json" -d "{\\"app\\":\\"CI\\",\\"summary\\":\\"배포 완료\\"}"'),
        ]
        for s_lbl, cmd in snippets:
            row = QHBoxLayout()
            row.setSpacing(8)
            lb = QLabel(s_lbl)
            lb.setFixedWidth(92)
            lb.setObjectName("card-desc")
            ed = QLineEdit(cmd)
            ed.setReadOnly(True)
            btn_cp = QPushButton("복사")
            btn_cp.clicked.connect(lambda _c=False, t=cmd: self._copy_text(t))
            row.addWidget(lb)
            row.addWidget(ed, 1)
            row.addWidget(btn_cp)
            wl.addLayout(row)

        wh_test_row = QHBoxLayout()
        wh_test_row.addStretch(1)
        btn_wh_test = QPushButton("웹훅 테스트 알림 보내기")
        btn_wh_test.clicked.connect(
            lambda: self._on_trigger({
                "source": "cli_webhook",
                "source_label": "웹훅 테스트",
                "app_name": "웹훅 테스트",
                "mood": "happy",
                "summary": "로컬 웹훅 · CLI 알림 경로가 정상 작동합니다.",
                "force": True,
            })
        )
        wh_test_row.addWidget(btn_wh_test)
        wl.addLayout(wh_test_row)
        lay.addWidget(wh_card)

        self._add_section_header(lay, "AI 에이전트 연동 (선택 사항)")
        btn_hooks = QPushButton("훅 구성")
        btn_hooks.clicked.connect(self._handle_install_hooks)
        lay.addWidget(
            self._new_setting_card(
                "Antigravity · Claude Code · Codex 훅",
                "AI 코딩 도구의 작업 완료 및 승인 질문을 말풍선과 연동하는 선택형 부가 기능입니다.",
                "automation",
                btn_hooks,
            )
        )
        lay.addStretch(1)
        return page

    # ---- Page 4: 마스코트 · 음성 ----

    def _build_page_mascot(self) -> QWidget:
        page, lay = self._make_page_shell("마스코트 · 음성", "후부키 Live2D 스타일, 음성 출력, 등장 모션 및 상호작용을 설정합니다.")

        top_bar = QHBoxLayout()
        self.sw_random = self._new_switch(True)
        self.sw_random.toggled.connect(self._on_random_toggled)
        lbl_rand = QLabel("매번 자동 순환")
        lbl_rand.setObjectName("card-title")
        top_bar.addWidget(lbl_rand)
        top_bar.addWidget(self.sw_random)
        top_bar.addSpacing(16)
        self.btn_bust = QPushButton("상반신")
        self.btn_bust.setProperty("class", "seg-btn")
        self.btn_bust.clicked.connect(lambda: self._on_framing_clicked("bust"))
        self.btn_full = QPushButton("확대")
        self.btn_full.setProperty("class", "seg-btn")
        self.btn_full.clicked.connect(lambda: self._on_framing_clicked("full"))
        top_bar.addWidget(self.btn_bust)
        top_bar.addWidget(self.btn_full)
        top_bar.addStretch(1)
        lay.addLayout(top_bar)

        self.grid_widget = QWidget()
        self.grid = QGridLayout(self.grid_widget)
        self.grid.setContentsMargins(0, 4, 0, 4)
        self.grid.setSpacing(10)
        lay.addWidget(self.grid_widget)

        self._add_section_header(lay, "후부키 악세사리")
        acc_toolbar = QFrame()
        acc_toolbar.setProperty("class", "panel-card")
        acc_tv = QVBoxLayout(acc_toolbar)
        acc_tv.setContentsMargins(12, 10, 12, 10)
        acc_tv.setSpacing(8)
        acc_r1 = QHBoxLayout()
        acc_r1.setSpacing(8)
        self._acc_icon_lbl = QLabel()
        self._acc_icon_lbl.setFixedSize(20, 20)
        self._acc_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        acc_r1.addWidget(self._acc_icon_lbl)
        self.lbl_acc_summary = QLabel("착용 중인 악세사리 없음")
        self.lbl_acc_summary.setObjectName("card-title")
        acc_r1.addWidget(self.lbl_acc_summary, 1)
        self.btn_acc_clear = QPushButton("전부 해제")
        self.btn_acc_clear.clicked.connect(self._on_clear_accessories)
        self.btn_acc_preview = QPushButton("미리 보기")
        self.btn_acc_preview.setObjectName("accent-btn")
        self.btn_acc_preview.clicked.connect(lambda: self._preview_accessories(play_voice=True))
        acc_r1.addWidget(self.btn_acc_clear)
        acc_r1.addWidget(self.btn_acc_preview)
        acc_tv.addLayout(acc_r1)

        acc_r2 = QHBoxLayout()
        acc_r2.setSpacing(6)
        lbl_pr = QLabel("추천 세트")
        lbl_pr.setObjectName("card-desc")
        acc_r2.addWidget(lbl_pr)
        self._acc_preset_wrap = QWidget()
        self._acc_preset_lay = QHBoxLayout(self._acc_preset_wrap)
        self._acc_preset_lay.setContentsMargins(0, 0, 0, 0)
        self._acc_preset_lay.setSpacing(6)
        acc_r2.addWidget(self._acc_preset_wrap)
        acc_r2.addStretch(1)
        acc_tv.addLayout(acc_r2)
        lay.addWidget(acc_toolbar)

        self.acc_grid_widget = QWidget()
        self.acc_grid = QGridLayout(self.acc_grid_widget)
        self.acc_grid.setContentsMargins(0, 2, 0, 4)
        self.acc_grid.setSpacing(8)
        lay.addWidget(self.acc_grid_widget)

        self._add_section_header(lay, "음성 · 립싱크")
        voice_wrap = QWidget()
        vr = QHBoxLayout(voice_wrap)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.setSpacing(8)
        self.sld_volume = QSlider(Qt.Orientation.Horizontal)
        self.sld_volume.setRange(0, 100)
        self.sld_volume.setFixedWidth(120)
        self.sld_volume.valueChanged.connect(self._on_volume_changed)
        self.sld_volume.sliderReleased.connect(self._flush_volume_patch)
        self.lbl_volume = QLabel("75%")
        self.lbl_volume.setFixedWidth(36)
        btn_v_prev = QPushButton("미리 듣기")
        btn_v_prev.clicked.connect(lambda: self._on_preview_voice() if self._on_preview_voice else None)
        self.sw_voice = self._new_switch(True)
        self.sw_voice.toggled.connect(lambda c: None if self._building else self._on_patch({"voice_enabled": bool(c)}))
        vr.addWidget(self.sld_volume)
        vr.addWidget(self.lbl_volume)
        vr.addWidget(btn_v_prev)
        vr.addWidget(self.sw_voice)
        lay.addWidget(self._new_setting_card("후부키 음성 출력", "WebAudio 실시간 립싱크와 함께 상황에 맞는 음성을 재생합니다.", "volume", voice_wrap))

        self._add_section_header(lay, "동작 · 표시")
        scale_wrap = QWidget()
        sr = QHBoxLayout(scale_wrap)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(8)
        self.sld_scale = QSlider(Qt.Orientation.Horizontal)
        self.sld_scale.setRange(60, 150)
        self.sld_scale.setSingleStep(5)
        self.sld_scale.setPageStep(10)
        self.sld_scale.setFixedWidth(136)
        self.sld_scale.valueChanged.connect(self._on_scale_changed)
        self.sld_scale.sliderReleased.connect(self._flush_scale_patch)
        self.lbl_scale = QLabel("100%")
        self.lbl_scale.setFixedWidth(40)
        btn_scale_reset = QPushButton("100%")
        btn_scale_reset.setToolTip("기본 크기로 초기화")
        btn_scale_reset.clicked.connect(lambda: self.sld_scale.setValue(100))
        btn_scale_prev = QPushButton("미리 보기")
        btn_scale_prev.clicked.connect(self._preview_mascot_scale)
        sr.addWidget(self.sld_scale)
        sr.addWidget(self.lbl_scale)
        sr.addWidget(btn_scale_reset)
        sr.addWidget(btn_scale_prev)
        lay.addWidget(self._new_setting_card("마스코트 크기", "후부키 표시 크기를 60% ~ 150% 범위에서 조절합니다.", "mascot", scale_wrap))

        self.cmb_motion = QComboBox()
        self.cmb_motion.addItem("매번 랜덤 모션", "random")
        for key, lbl in self._motions:
            self.cmb_motion.addItem(lbl, key)
        self.cmb_motion.currentIndexChanged.connect(lambda _i: None if self._building else self._on_patch({"motion_mode": self.cmb_motion.currentData()}))
        lay.addWidget(self._new_setting_card("등장 모션", "알림 도착 시 캐릭터가 화면에 나타나는 연출 방식입니다.", "mascot", self.cmb_motion))

        self.cmb_monitor = QComboBox()
        self.cmb_monitor.setMinimumWidth(220)
        self.cmb_monitor.addItem("디스플레이 1 (주 디스플레이)", "display:1")
        self.cmb_monitor.addItem("모든 디스플레이", "all")
        self.cmb_monitor.currentIndexChanged.connect(lambda _i: None if self._building else self._on_patch({"monitor_mode": self.cmb_monitor.currentData()}))
        lay.addWidget(self._new_setting_card("표시할 디스플레이", "Windows 디스플레이 번호(1, 2, …)별로 팝업 모니터를 선택합니다.", "monitor", self.cmb_monitor))

        self.cmb_duration = QComboBox()
        for ms, lbl in ((8000, "8초"), (12000, "12초 (기본)"), (18000, "18초"), (0, "수동 닫기")):
            self.cmb_duration.addItem(lbl, ms)
        self.cmb_duration.currentIndexChanged.connect(lambda _i: None if self._building else self._on_patch({"duration_ms": self.cmb_duration.currentData()}))
        lay.addWidget(self._new_setting_card("말풍선 유지 시간", "마우스를 올리고 있는 동안에는 닫히지 않습니다.", "clock", self.cmb_duration))

        self.sw_tracking = self._new_switch(True)
        self.sw_tracking.toggled.connect(lambda c: None if self._building else self._on_patch({"mouse_tracking": bool(c)}))
        lay.addWidget(self._new_setting_card("마우스 시선 추적", "바탕화면 전역 커서 위치에 맞춰 눈과 고개가 따라갑니다.", "", self.sw_tracking))

        self.sw_patting = self._new_switch(True)
        self.sw_patting.toggled.connect(lambda c: None if self._building else self._on_patch({"head_patting": bool(c)}))
        lay.addWidget(self._new_setting_card("머리 쓰다듬기 반응", "캐릭터 머리 위를 문지르면 반응 모션과 효과가 표시됩니다.", "", self.sw_patting))

        self.sw_bubble_reply = self._new_switch(True)
        self.sw_bubble_reply.toggled.connect(lambda c: None if self._building else self._on_patch({"bubble_reply": bool(c)}))
        lay.addWidget(self._new_setting_card("말풍선 빠른 응답", "대화형 질문이 올 때 말풍선 안에서 바로 선택·답변합니다.", "", self.sw_bubble_reply))

        self.sw_click_through = self._new_switch(False)
        self.sw_click_through.toggled.connect(lambda c: None if self._building else self._on_patch({"click_through": bool(c)}))
        lay.addWidget(self._new_setting_card("완전 클릭 통과 모드", "게임이나 작업 시 캐릭터·말풍선을 포함한 모든 클릭을 통과시킵니다.", "", self.sw_click_through))

        self._add_section_header(lay, "미리 보기 테스트")
        test_card = QFrame()
        test_card.setProperty("class", "panel-card")
        t_lay = QHBoxLayout(test_card)
        t_lay.setContentsMargins(14, 12, 14, 12)
        t_lay.setSpacing(8)
        self.msg_input = QLineEdit("새 알림이 정상적으로 표시됩니다.")
        btn_t_happy = QPushButton("일반")
        btn_t_happy.setObjectName("accent-btn")
        btn_t_happy.clicked.connect(lambda: self._emit_test(None, "happy"))
        btn_t_exp = QPushButton("설명")
        btn_t_exp.clicked.connect(lambda: self._emit_test(None, "explain"))
        btn_t_err = QPushButton("오류")
        btn_t_err.clicked.connect(lambda: self._emit_test(None, "panic"))
        btn_t_q = QPushButton("빠른 응답")
        btn_t_q.clicked.connect(self._emit_question_test)
        t_lay.addWidget(self.msg_input, 1)
        t_lay.addWidget(btn_t_happy)
        t_lay.addWidget(btn_t_exp)
        t_lay.addWidget(btn_t_err)
        t_lay.addWidget(btn_t_q)
        lay.addWidget(test_card)
        lay.addStretch(1)
        return page

    # ---- Page 5: 앱 설정 · 정보 ----

    def _build_page_settings(self) -> QWidget:
        page, lay = self._make_page_shell("앱 설정 · 정보", "테마, 시작 프로그램, 자동 업데이트 설정을 관리합니다.")

        self.cmb_theme = QComboBox()
        self.cmb_theme.addItem("시스템 설정 따름", "system")
        self.cmb_theme.addItem("다크", "dark")
        self.cmb_theme.addItem("라이트", "light")
        self.cmb_theme.currentIndexChanged.connect(self._on_theme_changed)
        lay.addWidget(self._new_setting_card("앱 테마", "Windows 11 시스템 테마 및 강조 색과 자동으로 동기화됩니다.", "moon", self.cmb_theme))

        self.sw_autostart = self._new_switch(False)
        self.sw_autostart.toggled.connect(self._on_autostart_toggled)
        lay.addWidget(self._new_setting_card("Windows 시작 시 자동 실행", "로그인하면 시스템 트레이에 조용히 실행됩니다.", "zap", self.sw_autostart))

        self.sw_auto_update = self._new_switch(True)
        self.sw_auto_update.toggled.connect(lambda c: None if self._building else self._on_patch({"auto_update_check": bool(c)}))
        lay.addWidget(self._new_setting_card("자동 업데이트 확인", "실행 시 GitHub Releases에서 새 버전을 자동으로 확인합니다.", "refresh", self.sw_auto_update))

        self._add_section_header(lay, "정보")
        self.btn_update = QPushButton("업데이트 확인")
        self.btn_update.clicked.connect(self._handle_check_update)
        lay.addWidget(
            self._new_setting_card(
                f"알림 허브 · 후부키 에디션 v{self._app_version}",
                "범용 Windows 11 데스크톱 알림 허브 및 후부키 전용 Live2D (Antigravity-chan)",
                "check",
                self.btn_update,
            )
        )
        lay.addStretch(1)
        return page

    # ---- Navigation & Theme ----

    def open_page(self, index_or_key: int | str) -> None:
        if isinstance(index_or_key, str):
            idx = PAGE_KEYS.get(index_or_key.strip().lower(), 0)
        else:
            idx = max(0, min(self.stack.count() - 1, int(index_or_key)))
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self._nav_buttons):
            btn.set_active(i == idx)
        if idx == 1:
            self.refresh_history()
        elif idx == 2:
            self._refresh_timer_widgets()
        elif idx == 3 and self.cmb_procs.count() == 0:
            self._refresh_process_combo()

    def apply_theme(self) -> None:
        s = self._get_settings()
        theme = resolve_effective_theme(s.get("theme_mode", "system"))
        accent = detect_windows_accent_hex(is_dark=(theme == "dark"))
        self._current_theme = theme
        self._current_accent = accent
        p = _palette(theme, accent)
        self.setStyleSheet(build_fluent_qss(theme, accent))
        for btn in self._nav_buttons:
            btn.apply_palette(theme, accent)
        for sw in self._switches:
            sw.apply_palette(theme, accent)
        for sc in self._setting_cards:
            sc.refresh_icon(p["text_sec"])
        if hasattr(self, "_acc_icon_lbl"):
            self._acc_icon_lbl.setPixmap(draw_fluent_icon("sparkle", p["accent"], 18).pixmap(18, 18))
        try:
            apply_win11_window_chrome(int(self.winId()), is_dark=(theme == "dark"))
        except Exception:
            pass
        if self._latest_update_version:
            self.set_update_available(self._latest_update_version)

    def schedule_refresh(self) -> None:
        """Coalesce multiple refresh requests onto the next event-loop turn (prevents mid-event teardown)."""
        if self._refresh_scheduled:
            return
        self._refresh_scheduled = True

        def _run() -> None:
            self._refresh_scheduled = False
            self.refresh_all()

        QTimer.singleShot(0, _run)

    # ---- Data Refresh ----

    def refresh_all(self) -> None:
        self._building = True
        try:
            s = self._get_settings()
            eff_theme = resolve_effective_theme(s.get("theme_mode", "system"))
            if eff_theme != self._current_theme:
                self.apply_theme()
            p = _palette(self._current_theme, self._current_accent)

            # DND status pill
            dnd_on = bool(s.get("dnd_enabled", False))
            dnd_until = float(s.get("dnd_until_epoch") or 0.0)
            active_dnd = dnd_on and (dnd_until <= 0.0 or dnd_until > time.time())
            self.sw_dnd.setChecked(active_dnd)
            self.sw_dnd_fs.setChecked(bool(s.get("dnd_fullscreen", True)))
            self.sw_quiet.setChecked(bool(s.get("quiet_hours_enabled", False)))
            self.txt_q_start.setText(str(s.get("quiet_hours_start") or "23:00"))
            self.txt_q_end.setText(str(s.get("quiet_hours_end") or "08:00"))
            self.lbl_dnd_pill.setText("방해 금지 켜짐" if active_dnd else "알림 활성")
            self.lbl_dnd_pill.setProperty("dnd", "true" if active_dnd else "false")
            self.lbl_dnd_pill.style().unpolish(self.lbl_dnd_pill)
            self.lbl_dnd_pill.style().polish(self.lbl_dnd_pill)
            self.btn_sb_dnd.setText("해제" if active_dnd else "방해 금지")

            # Sources & Filters
            sources = s.get("sources") or {}
            for key, sw in self._src_switches.items():
                sw.setChecked(bool(sources.get(key, True)))
            self.txt_muted_apps.setText(", ".join(s.get("muted_apps") or []))
            self.txt_muted_kws.setText(", ".join(s.get("muted_keywords") or []))
            self.txt_prio_kws.setText(", ".join(s.get("priority_keywords") or []))

            # Automation / PC monitor
            self.sw_bat.setChecked(bool(s.get("monitor_battery", True)))
            self.spn_bat.setValue(max(5, min(90, int(s.get("battery_threshold", 20)))))
            self.sw_res.setChecked(bool(s.get("monitor_resources", False)))
            self.spn_ram.setValue(max(60, min(99, int(s.get("ram_threshold", 92)))))
            self.spn_disk.setValue(max(1, min(100, int(s.get("disk_threshold_gb", 5)))))
            self.txt_watched_procs.setText(", ".join(s.get("watched_processes") or []))

            # Mascot & Models
            model_mode = s.get("model_mode", "random")
            framing = s.get("framing_mode", "bust")
            self.sw_random.setChecked(model_mode == "random")
            self.btn_bust.setProperty("active", "true" if framing == "bust" else "false")
            self.btn_full.setProperty("active", "true" if framing == "full" else "false")
            for b in (self.btn_bust, self.btn_full):
                b.style().unpolish(b)
                b.style().polish(b)

            models = self._get_models()
            model_sig = (
                tuple(str(m.get("id") or "") for m in models),
                self._current_theme,
                self._current_accent,
            )
            if model_sig != self._last_model_grid_sig or len(self._cards) != len(models):
                for c in self._cards:
                    _dispose_layout_widget(self.grid, c)
                self._cards.clear()
                for idx, m in enumerate(models):
                    thumb = _make_card_pixmap(m, self._root_dir, self._custom_models_dir, p["thumb_bg"], w=186, h=110)
                    card = ModelCard(m, thumb, selected=(model_mode == m["id"]), thumb_bg=p["thumb_bg"])
                    card.clicked.connect(self._on_card_clicked)
                    self.grid.addWidget(card, idx // 3, idx % 3)
                    self._cards.append(card)
                self._last_model_grid_sig = model_sig
            else:
                for card in self._cards:
                    card.set_selected(model_mode == card.model_id)

            self.sw_voice.setChecked(bool(s.get("voice_enabled", True)))
            vol = max(0, min(100, int(s.get("voice_volume", 75))))
            if not self.sld_volume.isSliderDown():
                self.sld_volume.setValue(vol)
                self.lbl_volume.setText(f"{vol}%")

            # Fubuki Accessory Wardrobe
            self._acc_icon_lbl.setPixmap(draw_fluent_icon("sparkle", p["accent"], 18).pixmap(18, 18))
            cat = self._get_accessory_catalog() if self._get_accessory_catalog is not None else {}
            acc_items = list(cat.get("accessories") or [])
            acc_presets = list(cat.get("presets") or [])
            equipped = [str(x) for x in (s.get("accessories") or [])]
            equipped_set = set(equipped)
            acc_by_id = {str(a.get("id")): a for a in acc_items if a.get("id")}
            if equipped:
                names = [str(acc_by_id[a]["name"]) for a in equipped if a in acc_by_id]
                shown = ", ".join(names[:3]) + (f" 외 {len(names) - 3}개" if len(names) > 3 else "")
                self.lbl_acc_summary.setText(f"착용 중 {len(names)}개 · {shown}")
            else:
                self.lbl_acc_summary.setText("착용 중인 악세사리 없음")
            self.btn_acc_clear.setEnabled(bool(equipped))

            preset_sig = (
                tuple((str(pr.get("id") or pr.get("name") or ""), tuple(str(x) for x in (pr.get("items") or []))) for pr in acc_presets),
                self._current_theme,
                self._current_accent,
            )
            if preset_sig != self._last_preset_sig or len(self._preset_buttons) != len(acc_presets):
                while self._acc_preset_lay.count():
                    pit = self._acc_preset_lay.takeAt(0)
                    _dispose_layout_widget(self._acc_preset_lay, pit.widget())
                self._preset_buttons.clear()
                for pr in acc_presets:
                    p_items = [str(x) for x in (pr.get("items") or [])]
                    btn_p = QPushButton(str(pr.get("name") or pr.get("id") or "세트"))
                    btn_p.setProperty("class", "seg-btn")
                    btn_p.setProperty("active", "true" if (p_items and set(p_items) == equipped_set) else "false")
                    btn_p.clicked.connect(lambda _c=False, items=p_items: self._on_accessory_preset(items))
                    self._acc_preset_lay.addWidget(btn_p)
                    self._preset_buttons.append((p_items, btn_p))
                self._last_preset_sig = preset_sig
            else:
                for p_items, btn_p in self._preset_buttons:
                    is_act = "true" if (p_items and set(p_items) == equipped_set) else "false"
                    if btn_p.property("active") != is_act:
                        btn_p.setProperty("active", is_act)
                        btn_p.style().unpolish(btn_p)
                        btn_p.style().polish(btn_p)

            acc_sig = (
                tuple(str(a.get("id") or "") for a in acc_items),
                self._current_theme,
                self._current_accent,
            )
            if acc_sig != self._last_acc_grid_sig or len(self._acc_cards) != len(acc_items):
                for ac in self._acc_cards:
                    _dispose_layout_widget(self.acc_grid, ac)
                self._acc_cards.clear()
                for idx, acc in enumerate(acc_items):
                    aid = str(acc.get("id") or "")
                    rel = str(acc.get("url") or "").lstrip("/")
                    ap = self._root_dir / rel
                    pix = QPixmap(40, 40)
                    pix.fill(Qt.GlobalColor.transparent)
                    if ap.is_file():
                        raw_px = QPixmap(str(ap))
                        if not raw_px.isNull():
                            sc_px = raw_px.scaled(38, 38, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            painter = QPainter(pix)
                            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                            painter.drawPixmap((40 - sc_px.width()) // 2, (40 - sc_px.height()) // 2, sc_px)
                            painter.end()
                    acard = AccessoryCard(acc, pix, selected=(aid in equipped_set), thumb_bg=p["thumb_bg"])
                    acard.clicked.connect(self._on_accessory_clicked)
                    self.acc_grid.addWidget(acard, idx // 3, idx % 3)
                    self._acc_cards.append(acard)
                self._last_acc_grid_sig = acc_sig
            else:
                for acard in self._acc_cards:
                    acard.set_selected(acard.accessory_id in equipped_set)

            sc = max(60, min(150, int(s.get("mascot_scale", 100))))
            if not self.sld_scale.isSliderDown():
                self.sld_scale.setValue(sc)
                self.lbl_scale.setText(f"{sc}%")

            self.sw_tracking.setChecked(bool(s.get("mouse_tracking", True)))
            self.sw_patting.setChecked(bool(s.get("head_patting", True)))
            self.sw_bubble_reply.setChecked(bool(s.get("bubble_reply", True)))
            self.sw_click_through.setChecked(bool(s.get("click_through", False)))
            self.sw_autostart.setChecked(_is_autostart_enabled())
            self.sw_auto_update.setChecked(bool(s.get("auto_update_check", True)))

            def set_combo(cmb: QComboBox, val: Any) -> None:
                i = cmb.findData(val)
                cmb.setCurrentIndex(i if i >= 0 else 0)

            monitors = self._get_monitors() if self._get_monitors is not None else []
            self.cmb_monitor.clear()
            if monitors:
                for mon in monitors:
                    self.cmb_monitor.addItem(str(mon.get("label") or mon.get("id")), mon.get("id"))
            else:
                self.cmb_monitor.addItem("디스플레이 1 (주 디스플레이)", "display:1")
            self.cmb_monitor.addItem("모든 디스플레이", "all")

            raw_mon = str(s.get("monitor_mode") or "display:1").strip().lower()
            if raw_mon == "primary":
                prim = next((m for m in monitors if m.get("is_primary")), monitors[0] if monitors else None)
                raw_mon = str(prim["id"]) if prim else "display:1"
            elif raw_mon != "all" and self.cmb_monitor.findData(raw_mon) < 0:
                prim = next((m for m in monitors if m.get("is_primary")), monitors[0] if monitors else None)
                raw_mon = str(prim["id"]) if prim else "display:1"

            set_combo(self.cmb_motion, s.get("motion_mode", "random"))
            set_combo(self.cmb_monitor, raw_mon)
            set_combo(self.cmb_duration, s.get("duration_ms", 12000))
            set_combo(self.cmb_theme, s.get("theme_mode", "system"))

            today_cnt = self._history_store.today_count() if self._history_store is not None else 0
            self.lbl_today_count.setText(f"오늘 수신 알림 {today_cnt}건")
            self._rebuild_alarms_ui(s.get("alarms") or [])
        finally:
            self._building = False
        if self.stack.currentIndex() == 1:
            self.refresh_history()
        self._refresh_timer_widgets()

    def refresh_history(self) -> None:
        while self.hist_lay.count():
            item = self.hist_lay.takeAt(0)
            _dispose_layout_widget(self.hist_lay, item.widget())
        today_cnt = self._history_store.today_count() if self._history_store is not None else 0
        self.lbl_today_count.setText(f"오늘 수신 알림 {today_cnt}건")
        if self._history_store is None:
            empty = QLabel("알림 기록 저장소가 연결되지 않았습니다.")
            empty.setObjectName("card-desc")
            self.hist_lay.addWidget(empty)
            self.hist_lay.addStretch(1)
            return
        src = self.cmb_hist_src.currentData()
        q = self.txt_hist_search.text().strip()
        items = self._history_store.list_items(source=src, query=q, limit=120)
        if not items:
            card = QFrame()
            card.setProperty("class", "panel-card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 20, 16, 20)
            lb = QLabel("표시할 알림 기록이 없습니다.")
            lb.setObjectName("card-desc")
            lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cl.addWidget(lb)
            self.hist_lay.addWidget(card)
            self.hist_lay.addStretch(1)
            return
        reason_map = {"dnd": "방해 금지됨", "quiet_hours": "야간 무음", "fullscreen": "전체 화면 숨김"}
        for it in items:
            card = QFrame()
            card.setProperty("class", "panel-card")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(10)

            col = QVBoxLayout()
            col.setSpacing(3)
            meta_row = QHBoxLayout()
            meta_row.setSpacing(6)
            app_lbl = str(it.get("app_name") or it.get("source_label") or SOURCE_DISPLAY_LABELS.get(str(it.get("source")), "알림"))
            b_src = QLabel(app_lbl)
            b_src.setProperty("class", "badge-accent")
            meta_row.addWidget(b_src)
            if it.get("suppressed"):
                rs = reason_map.get(str(it.get("suppress_reason") or ""), "숨김")
                b_sup = QLabel(rs)
                b_sup.setProperty("class", "badge-warn")
                meta_row.addWidget(b_sup)
            lbl_tm = QLabel(f"{it.get('date', '')} {it.get('time', '')}")
            lbl_tm.setObjectName("card-desc")
            meta_row.addWidget(lbl_tm)
            meta_row.addStretch(1)
            col.addLayout(meta_row)

            msg_lbl = QLabel(str(it.get("summary") or ""))
            msg_lbl.setWordWrap(True)
            col.addWidget(msg_lbl)
            cl.addLayout(col, 1)

            btn_replay = QPushButton("다시 표시")
            btn_replay.clicked.connect(lambda _c=False, rec=it: self._replay_history_item(rec))
            btn_mute = QPushButton("앱 차단")
            btn_mute.clicked.connect(lambda _c=False, nm=app_lbl: self._mute_app_name(nm))
            cl.addWidget(btn_replay)
            cl.addWidget(btn_mute)
            self.hist_lay.addWidget(card)
        self.hist_lay.addStretch(1)

    def _rebuild_alarms_ui(self, alarms: list[dict[str, Any]]) -> None:
        while self.alarms_lay.count():
            item = self.alarms_lay.takeAt(0)
            _dispose_layout_widget(self.alarms_lay, item.widget())
        if not alarms:
            lb = QLabel("등록된 알람이 없습니다.")
            lb.setObjectName("card-desc")
            self.alarms_lay.addWidget(lb)
            return
        rep_names = {"daily": "매일", "weekdays": "평일", "once": "한 번만"}
        for al in alarms:
            if not isinstance(al, dict):
                continue
            aid = str(al.get("id") or "")
            card = QFrame()
            card.setProperty("class", "panel-card")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(10)
            lbl_tm = QLabel(str(al.get("time") or "09:00"))
            lbl_tm.setObjectName("alarm-time")
            cl.addWidget(lbl_tm)
            col = QVBoxLayout()
            col.setSpacing(1)
            lt = QLabel(str(al.get("label") or "알람"))
            lt.setObjectName("card-title")
            lr = QLabel(rep_names.get(str(al.get("repeat") or "daily"), "매일"))
            lr.setObjectName("card-desc")
            col.addWidget(lt)
            col.addWidget(lr)
            cl.addLayout(col, 1)
            sw = FluentToggleSwitch(bool(al.get("enabled", True)))
            sw.apply_palette(self._current_theme, self._current_accent)
            sw.toggled.connect(lambda c, i=aid: self._toggle_alarm(i, bool(c)))
            btn_del = QPushButton("삭제")
            btn_del.setObjectName("danger-btn")
            btn_del.clicked.connect(lambda _c=False, i=aid: self._delete_alarm(i))
            cl.addWidget(sw)
            cl.addWidget(btn_del)
            self.alarms_lay.addWidget(card)

    def _refresh_timer_widgets(self) -> None:
        if self._scheduler is None:
            return
        st = self._scheduler.get_state()
        pomo = st.get("pomodoro") or {}
        if pomo.get("active"):
            phase_kr = "집중 중" if pomo.get("phase") == "focus" else "휴식 중"
            if pomo.get("paused"):
                phase_kr += " (일시정지)"
            self.lbl_pomo_phase.setText(f"{phase_kr} · {pomo.get('cycle', 1)}회차")
            self.lbl_pomo_clock.setText(_format_mmss(int(pomo.get("remaining_sec") or 0)))
            self.btn_pomo_pause.setText("재개" if pomo.get("paused") else "일시정지")
        else:
            self.lbl_pomo_phase.setText("대기 중 · 1회차")
            self.lbl_pomo_clock.setText(_format_mmss(int(self.spn_pomo_focus.value()) * 60))
            self.btn_pomo_pause.setText("일시정지")

        tm = st.get("timer") or {}
        if tm.get("active"):
            suffix = " (일시정지)" if tm.get("paused") else ""
            self.lbl_timer_label.setText(f"{tm.get('label', '타이머')}{suffix}")
            self.lbl_timer_clock.setText(_format_mmss(int(tm.get("remaining_sec") or 0)))
            self.btn_t_pause.setText("재개" if tm.get("paused") else "일시정지")
        else:
            self.lbl_timer_label.setText("프리셋을 누르거나 직접 시간을 입력하세요.")
            self.lbl_timer_clock.setText("00:00")
            self.btn_t_pause.setText("일시정지")

    def _on_tick(self) -> None:
        if self.isVisible() and self.stack.currentIndex() == 2:
            self._refresh_timer_widgets()

    # ---- Actions ----

    def _split_csv(self, text: str) -> list[str]:
        out: list[str] = []
        for part in str(text or "").split(","):
            s = part.strip()
            if s and s not in out:
                out.append(s)
        return out

    def _toggle_sidebar_dnd(self) -> None:
        s = self._get_settings()
        active = bool(s.get("dnd_enabled", False)) and (float(s.get("dnd_until_epoch") or 0.0) <= 0.0 or float(s.get("dnd_until_epoch") or 0.0) > time.time())
        self._on_patch({"dnd_enabled": not active, "dnd_until_epoch": 0.0})
        self.schedule_refresh()

    def _on_dnd_toggled(self, checked: bool) -> None:
        if self._building:
            return
        if checked:
            mins = int(self.cmb_dnd_dur.currentData() or 0)
            until = (time.time() + mins * 60) if mins > 0 else 0.0
            self._on_patch({"dnd_enabled": True, "dnd_until_epoch": until})
        else:
            self._on_patch({"dnd_enabled": False, "dnd_until_epoch": 0.0})
        self.schedule_refresh()

    def _apply_quiet_hours(self) -> None:
        self._on_patch({
            "quiet_hours_start": self.txt_q_start.text().strip() or "23:00",
            "quiet_hours_end": self.txt_q_end.text().strip() or "08:00",
        })
        QMessageBox.information(self, "방해 금지 시간대", "시간대 설정을 저장했습니다.")

    def _apply_filters(self) -> None:
        self._on_patch({
            "muted_apps": self._split_csv(self.txt_muted_apps.text()),
            "muted_keywords": self._split_csv(self.txt_muted_kws.text()),
            "priority_keywords": self._split_csv(self.txt_prio_kws.text()),
        })
        QMessageBox.information(self, "알림 필터", "앱 및 키워드 필터를 저장했습니다.")

    def _clear_history(self) -> None:
        if self._history_store is None:
            return
        ans = QMessageBox.question(
            self,
            "알림 기록 비우기",
            "저장된 모든 알림 기록을 삭제할까요?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._history_store.clear()
            self.refresh_history()

    def _replay_history_item(self, rec: dict[str, Any]) -> None:
        self._on_trigger({
            "source": rec.get("source") or "manual",
            "source_label": rec.get("app_name") or rec.get("source_label") or "알림",
            "app_name": rec.get("app_name") or "알림",
            "mood": rec.get("mood") or "happy",
            "summary": rec.get("summary") or "",
            "force": True,
            "skip_history": True,
        })

    def _mute_app_name(self, app_name: str) -> None:
        nm = str(app_name or "").strip()
        if not nm:
            return
        cur = list(self._get_settings().get("muted_apps") or [])
        if nm not in cur:
            cur.append(nm)
            self._on_patch({"muted_apps": cur})
            self.schedule_refresh()
        QMessageBox.information(self, "앱 차단", f"'{nm}' 앱을 차단 목록에 추가했습니다.")

    def _start_pomo(self) -> None:
        if self._scheduler is None:
            return
        self._scheduler.start_pomodoro(
            int(self.spn_pomo_focus.value()),
            int(self.spn_pomo_break.value()),
            auto_dnd=bool(self.sw_pomo_dnd.isChecked()),
        )
        self._refresh_timer_widgets()
        self.schedule_refresh()

    def _pause_pomo(self) -> None:
        if self._scheduler is None:
            return
        self._scheduler.pause_pomodoro()
        self._refresh_timer_widgets()

    def _stop_pomo(self) -> None:
        if self._scheduler is None:
            return
        self._scheduler.stop_pomodoro()
        self._refresh_timer_widgets()
        self.schedule_refresh()

    def _start_quick_timer(self, seconds: int, label: str) -> None:
        if self._scheduler is None:
            return
        self._scheduler.start_timer(seconds, label)
        self._refresh_timer_widgets()

    def _start_custom_timer(self) -> None:
        if self._scheduler is None:
            return
        try:
            sec = parse_duration_spec(self.txt_timer_spec.text().strip() or "5m")
        except Exception as exc:
            QMessageBox.warning(self, "타이머 오류", f"시간 형식을 확인해 주세요 (예: 10m, 90s, 1:30).\n{exc}")
            return
        lbl = self.txt_timer_lbl.text().strip() or "타이머"
        self._scheduler.start_timer(sec, lbl)
        self._refresh_timer_widgets()

    def _pause_timer(self) -> None:
        if self._scheduler is None:
            return
        self._scheduler.pause_timer()
        self._refresh_timer_widgets()

    def _cancel_timer(self) -> None:
        if self._scheduler is None:
            return
        self._scheduler.cancel_timer()
        self._refresh_timer_widgets()

    def _add_alarm(self) -> None:
        t_txt = self.txt_alarm_time.text().strip()
        parts = t_txt.split(":")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            QMessageBox.warning(self, "알람 형식", "시간은 HH:MM 형식으로 입력해 주세요 (예: 09:00).")
            return
        h, m = int(parts[0]), int(parts[1])
        if not (0 <= h <= 23 and 0 <= m <= 59):
            QMessageBox.warning(self, "알람 형식", "00:00 ~ 23:59 사이의 시간을 입력해 주세요.")
            return
        alarms = [dict(a) for a in (self._get_settings().get("alarms") or []) if isinstance(a, dict)]
        alarms.append({
            "id": f"al_{uuid.uuid4().hex[:8]}",
            "time": f"{h:02d}:{m:02d}",
            "label": self.txt_alarm_label.text().strip() or "알람",
            "repeat": str(self.cmb_alarm_repeat.currentData() or "daily"),
            "enabled": True,
        })
        self.txt_alarm_label.clear()
        self._on_patch({"alarms": alarms})
        self.schedule_refresh()

    def _toggle_alarm(self, alarm_id: str, enabled: bool) -> None:
        alarms = [dict(a) for a in (self._get_settings().get("alarms") or []) if isinstance(a, dict)]
        for a in alarms:
            if a.get("id") == alarm_id:
                a["enabled"] = bool(enabled)
        self._on_patch({"alarms": alarms})

    def _delete_alarm(self, alarm_id: str) -> None:
        alarms = [dict(a) for a in (self._get_settings().get("alarms") or []) if isinstance(a, dict) and a.get("id") != alarm_id]
        self._on_patch({"alarms": alarms})
        self.schedule_refresh()

    def _refresh_process_combo(self) -> None:
        procs = sorted(list_running_process_names())[:150]
        self.cmb_procs.clear()
        for nm in procs:
            self.cmb_procs.addItem(nm, nm)

    def _add_selected_process(self) -> None:
        nm = str(self.cmb_procs.currentData() or self.cmb_procs.currentText() or "").strip()
        if not nm:
            return
        cur = self._split_csv(self.txt_watched_procs.text())
        if nm not in cur:
            cur.append(nm)
            self.txt_watched_procs.setText(", ".join(cur))
            self._save_watched_procs()

    def _save_watched_procs(self) -> None:
        self._on_patch({"watched_processes": self._split_csv(self.txt_watched_procs.text())})

    def _copy_text(self, text: str) -> None:
        try:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(text)
        except Exception:
            pass

    def _on_volume_changed(self, value: int) -> None:
        val = max(0, min(100, int(value)))
        self.lbl_volume.setText(f"{val}%")
        if self._building:
            return
        self._pending_volume_val = val
        if self.sld_volume.isSliderDown():
            self._vol_debounce.start()
        else:
            self._flush_volume_patch()

    def _flush_volume_patch(self) -> None:
        self._vol_debounce.stop()
        if self._pending_volume_val is None:
            return
        val = self._pending_volume_val
        self._pending_volume_val = None
        self._on_patch({"voice_volume": val})

    def _on_scale_changed(self, value: int) -> None:
        val = max(60, min(150, int(value)))
        self.lbl_scale.setText(f"{val}%")
        if self._building:
            return
        self._pending_scale_val = val
        if self.sld_scale.isSliderDown():
            self._scale_debounce.start()
        else:
            self._flush_scale_patch()

    def _flush_scale_patch(self) -> None:
        self._scale_debounce.stop()
        if self._pending_scale_val is None:
            return
        val = self._pending_scale_val
        self._pending_scale_val = None
        self._on_patch({"mascot_scale": val})

    def _preview_mascot_scale(self) -> None:
        self._flush_scale_patch()
        s = self._get_settings()
        sc = max(60, min(150, int(s.get("mascot_scale", 100))))
        mid = s.get("model_mode")
        payload: dict[str, Any] = {
            "source": "manual",
            "source_label": "크기 미리 보기",
            "app_name": "알림 허브",
            "mood": "happy",
            "voice_category": "greeting",
            "summary": f"현재 후부키 크기는 {sc}%예요!",
            "duration_ms": 4500,
            "force": True,
            "skip_history": True,
        }
        if mid and mid != "random":
            payload["model_id"] = mid
        self._on_trigger(payload)

    def _on_accessory_clicked(self, acc_id: str) -> None:
        cat = self._get_accessory_catalog() if self._get_accessory_catalog is not None else {}
        by_id = {str(a.get("id")): a for a in (cat.get("accessories") or []) if isinstance(a, dict) and a.get("id")}
        spec = by_id.get(str(acc_id))
        if not spec:
            return
        cur = [str(x) for x in (self._get_settings().get("accessories") or []) if str(x) in by_id]
        if acc_id in cur:
            nxt = [x for x in cur if x != acc_id]
        else:
            slot = str(spec.get("slot") or "head")
            nxt = [x for x in cur if str(by_id[x].get("slot") or "head") != slot]
            nxt.append(str(acc_id))
        self._on_patch({"accessories": nxt, "_skip_live_push": True})
        self.schedule_refresh()
        self._preview_accessories(play_voice=False)

    def _on_accessory_preset(self, items: list[str]) -> None:
        cat = self._get_accessory_catalog() if self._get_accessory_catalog is not None else {}
        by_id = {str(a.get("id")): a for a in (cat.get("accessories") or []) if isinstance(a, dict) and a.get("id")}
        nxt: list[str] = []
        seen_slots: set[str] = set()
        for aid in items:
            s_aid = str(aid)
            if s_aid not in by_id:
                continue
            slot = str(by_id[s_aid].get("slot") or "head")
            if slot in seen_slots:
                nxt = [x for x in nxt if str(by_id[x].get("slot") or "head") != slot]
            seen_slots.add(slot)
            nxt.append(s_aid)
        self._on_patch({"accessories": nxt, "_skip_live_push": True})
        self.schedule_refresh()
        self._preview_accessories(play_voice=False)

    def _on_clear_accessories(self) -> None:
        self._on_patch({"accessories": [], "_skip_live_push": True})
        self.schedule_refresh()
        self._preview_accessories(play_voice=False)

    def _preview_accessories(self, play_voice: bool = True) -> None:
        s = self._get_settings()
        accs = list(s.get("accessories") or [])
        mid = s.get("model_mode")
        summary = f"후부키 악세사리 {len(accs)}개를 착용했어요!" if accs else "모든 악세사리를 해제했어요."
        payload: dict[str, Any] = {
            "source": "manual",
            "source_label": "악세사리 미리 보기",
            "app_name": "알림 허브",
            "motion": "taskbar_bust_lean",
            "framing_mode": "bust",
            "mood": "happy",
            "voice_category": "greeting" if play_voice else "info",
            "play_voice": bool(play_voice),
            "summary": summary,
            "duration_ms": 5200,
            "force": True,
            "skip_history": True,
            "live_if_visible": not play_voice,
        }
        if mid and mid != "random":
            payload["model_id"] = mid
        self._on_trigger(payload)

    def _on_card_clicked(self, model_id: str) -> None:
        self._on_patch({"model_mode": model_id})
        self.schedule_refresh()
        self._emit_test(model_id, "happy")

    def _on_random_toggled(self, checked: bool) -> None:
        if self._building:
            return
        if checked:
            self._on_patch({"model_mode": "random"})
        else:
            models = self._get_models()
            if models:
                self._on_patch({"model_mode": models[0]["id"]})
        self.schedule_refresh()

    def _on_framing_clicked(self, mode: str) -> None:
        self._on_patch({"framing_mode": mode})
        self.schedule_refresh()
        s = self._get_settings()
        mid = s.get("model_mode")
        self._on_trigger({
            "model_id": None if mid == "random" else mid,
            "framing_mode": mode,
            "motion": "taskbar_bust_lean",
            "mood": "happy",
            "voice_category": "info",
            "summary": "확대 모드로 전환했어요." if mode == "full" else "상반신 모드로 전환했어요.",
            "force": True,
            "skip_history": True,
        })

    def _on_theme_changed(self) -> None:
        if self._building:
            return
        val = str(self.cmb_theme.currentData() or "system")
        self._on_patch({"theme_mode": val})
        self.apply_theme()

    def _on_autostart_toggled(self, checked: bool) -> None:
        if self._building:
            return
        _set_autostart(bool(checked), self._autostart_cmd)

    def _handle_install_hooks(self) -> None:
        if self._on_install_hooks is None:
            return
        msg = self._on_install_hooks()
        QMessageBox.information(self, "AI 에이전트 훅 구성", msg)

    def set_update_available(self, latest_version: str | None) -> None:
        self._latest_update_version = latest_version
        if latest_version:
            self.btn_update.setText(f"v{latest_version} 업데이트")
            self.btn_update.setObjectName("accent-btn")
        else:
            self.btn_update.setText("업데이트 확인")
            self.btn_update.setObjectName("")
        self.btn_update.style().unpolish(self.btn_update)
        self.btn_update.style().polish(self.btn_update)

    def _handle_check_update(self) -> None:
        if self._on_check_update is None:
            return
        self.btn_update.setEnabled(False)
        self.btn_update.setText("확인 중...")
        try:
            self._on_check_update(True)
        finally:
            self.btn_update.setEnabled(True)

    def _emit_test(self, model_id: str | None, mood: str) -> None:
        payload: dict[str, Any] = {
            "source": "manual",
            "source_label": "테스트 알림",
            "app_name": "알림 허브",
            "mood": mood,
            "summary": (self.msg_input.text() or "새 알림이 정상적으로 표시됩니다.").strip(),
            "force": True,
            "skip_history": True,
        }
        if model_id and model_id != "random":
            payload["model_id"] = model_id
        self._on_trigger(payload)

    def _emit_question_test(self) -> None:
        prompt = (self.msg_input.text() or "집중 세션을 시작하기 전에 알림 모드를 어떻게 설정할까요?").strip()
        if prompt == "새 알림이 정상적으로 표시됩니다.":
            prompt = "집중 세션을 시작하기 전에 알림 모드를 어떻게 설정할까요?"
        self._on_trigger({
            "source": "manual",
            "source_label": "빠른 응답 테스트",
            "via": "demo",
            "mood": "explain",
            "force": True,
            "is_demo": True,
            "skip_history": True,
            "summary": prompt,
            "question": {
                "kind": "choice",
                "agent": "알림 허브",
                "badge": "빠른 응답 테스트",
                "is_demo": True,
                "questions": [
                    {
                        "question": prompt,
                        "header": "알림 모드",
                        "options": [
                            {"label": "중요 알림만 허용", "description": "긴급 키워드·타이머만 표시"},
                            {"label": "모든 알림 유지", "description": "현재 카테고리 설정 유지"},
                            {"label": "30분 방해 금지", "description": "30분 동안 팝업 숨김"},
                        ],
                        "multi_select": False,
                        "allow_text": True,
                        "placeholder": "직접 메모 입력…",
                    }
                ],
            },
        })

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        try:
            apply_win11_window_chrome(int(self.winId()), is_dark=(self._current_theme == "dark"))
        except Exception:
            pass
        if not self._tick_timer.isActive():
            self._tick_timer.start()
        self._refresh_timer_widgets()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._tick_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        event.ignore()
        self.hide()