"""
Dedicated Modern Control Panel GUI for Antigravity-chan.

Replaces fiddly tray right-click submenus with:
- Tab 1 (캐릭터 · 스타일): 3-column character card grid with live thumbnails,
  bust / full-body segmented toggle, random mode toggle, rescan & custom models folder
  (supports Live2D .model3.json, MMD .pmx/.pmd + .vmd, VRM .vrm, 2D PNG!)
- Tab 2 (알림 · 인터랙션): per-source notification toggles, one-click AI hook installer,
  global mouse tracking, head-patting reaction, full click-through mode, Windows auto-start,
  motion / monitor / duration dropdowns
- Fixed Bottom Quick-Test Bar: custom message + instant preview buttons
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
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
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

if sys.platform == "win32":
    import winreg

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "AntigravityChan"

QSS = """
QMainWindow, QWidget#root {
    background-color: #0f172a;
    color: #e2e8f0;
    font-family: "Malgun Gothic", "Pretendard", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#header {
    background-color: #131c31;
    border-bottom: 1px solid #1e293b;
}
QLabel#title {
    font-size: 19px;
    font-weight: 800;
    color: #f8fafc;
}
QLabel#status-pill {
    background-color: #1e293b;
    color: #38bdf8;
    border: 1px solid #334155;
    border-radius: 11px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 600;
}
QTabWidget::pane {
    border: none;
    background-color: #0f172a;
}
QTabBar::tab {
    background-color: #131c31;
    color: #94a3b8;
    padding: 10px 22px;
    margin-right: 4px;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    font-weight: 700;
    font-size: 13px;
}
QTabBar::tab:selected {
    background-color: #1e293b;
    color: #f8fafc;
    border-bottom: 2px solid #38bdf8;
}
QTabBar::tab:hover:!selected {
    color: #cbd5e1;
}
QScrollArea {
    border: none;
    background: transparent;
}
QWidget#grid-wrap {
    background: transparent;
}
QFrame.card {
    background-color: #162036;
    border: 1.5px solid #24324d;
    border-radius: 14px;
}
QFrame.card:hover {
    border-color: #4f6a99;
    background-color: #1b2842;
}
QFrame.card[selected="true"] {
    border: 2px solid #38bdf8;
    background-color: #182b47;
}
QFrame.section {
    background-color: #162036;
    border: 1px solid #24324d;
    border-radius: 14px;
}
QLabel.section-title {
    font-size: 14px;
    font-weight: 800;
    color: #f1f5f9;
}
QLabel.hint {
    font-size: 11.5px;
    color: #94a3b8;
}
QLabel.badge {
    background-color: #233352;
    color: #bae6fd;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10.5px;
    font-weight: 700;
}
QLabel.badge-full {
    background-color: #134e4a;
    color: #5eead4;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10.5px;
    font-weight: 700;
}
QLabel.badge-bust {
    background-color: #27273a;
    color: #cbd5e1;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10.5px;
    font-weight: 700;
}
QLabel.badge-mmd {
    background-color: #4c1d95;
    color: #ddd6fe;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10.5px;
    font-weight: 700;
}
QLabel.badge-toon3d {
    background-color: #0e7490;
    color: #cffafe;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10.5px;
    font-weight: 700;
}
QPushButton {
    background-color: #1e293b;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 9px;
    padding: 7px 14px;
    font-weight: 700;
}
QPushButton:hover {
    background-color: #2a3954;
    border-color: #475569;
}
QPushButton:pressed {
    background-color: #162036;
}
QPushButton#cta {
    background-color: #0284c7;
    color: #ffffff;
    border: 1px solid #38bdf8;
    padding: 8px 16px;
}
QPushButton#cta:hover {
    background-color: #0369a1;
}
QPushButton.seg {
    padding: 6px 14px;
    border-radius: 8px;
}
QPushButton.seg[active="true"] {
    background-color: #0284c7;
    color: #ffffff;
    border-color: #38bdf8;
}
QCheckBox {
    spacing: 8px;
    color: #e2e8f0;
    font-weight: 600;
}
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1.5px solid #475569;
    background-color: #0f172a;
}
QCheckBox::indicator:checked {
    background-color: #0284c7;
    border-color: #38bdf8;
    image: url("__CHECK_ICON_PATH__");
}
QSlider::groove:horizontal {
    height: 6px;
    background-color: #0f172a;
    border: 1px solid #334155;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background-color: #0284c7;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 8px;
    background-color: #38bdf8;
    border: 2px solid #f8fafc;
}
QComboBox, QLineEdit {
    background-color: #0f172a;
    color: #f1f5f9;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 6px 10px;
}
QComboBox:hover, QLineEdit:focus {
    border-color: #38bdf8;
}
QFrame#footer {
    background-color: #131c31;
    border-top: 1px solid #1e293b;
}
"""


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

    # Always prefer curated bust showcase thumbnail first (`models/<id>/thumb.png` or `custom_dir/<id>/thumb.png`)!
    mid = str(model.get("id", "")).strip()
    if mid:
        id_thumb = root_dir / "models" / mid / "thumb.png"
        if id_thumb.exists():
            return id_thumb
        if custom_dir is not None:
            custom_thumb = custom_dir / mid / "thumb.png"
            if custom_thumb.exists():
                return custom_thumb
    if model.get("assetsDir"):
        d = resolve_rel(model["assetsDir"])
        if d:
            for cand in ("thumb.png", "normal.png", "happy.png", "parts/head_face.png"):
                if (d / cand).exists():
                    return d / cand
    if isinstance(model.get("sprites"), dict) and model["sprites"]:
        first_url = model["sprites"].get("happy") or next(iter(model["sprites"].values()), None)
        if isinstance(first_url, str):
            sp = resolve_rel(first_url)
            if sp:
                if (sp.parent / "thumb.png").exists():
                    return sp.parent / "thumb.png"
                return sp
    for asset_key in ("vrm", "glb", "walkGlb"):
        val = model.get(asset_key)
        if isinstance(val, str) and val:
            ap = resolve_rel(val)
            if ap and (ap.parent / "thumb.png").exists():
                return ap.parent / "thumb.png"
    if model.get("spriteUrl"):
        p = resolve_rel(model["spriteUrl"])
        if p:
            return p
    if model.get("model3"):
        m3 = resolve_rel(model["model3"])
        if m3:
            if (m3.parent / "thumb.png").exists():
                return m3.parent / "thumb.png"
            for p in sorted(m3.parent.rglob("texture_00.png")):
                return p
            for p in sorted(m3.parent.rglob("*.png")):
                return p
    if model.get("pmx") or model.get("pmd"):
        pm = resolve_rel(model.get("pmx") or model.get("pmd"))
        if pm:
            if (pm.parent / "thumb.png").exists():
                return pm.parent / "thumb.png"
            for p in sorted(pm.parent.rglob("*.png")):
                return p
            for p in sorted(pm.parent.rglob("*.jpg")):
                return p
    return None


def _make_card_pixmap(model: dict[str, Any], root_dir: Path, custom_dir: Path | None, w: int = 236, h: int = 130) -> QPixmap:
    pix = QPixmap(w, h)
    pix.fill(QColor("#0d1526"))
    src = _find_thumb_path(model, root_dir, custom_dir)
    if src is not None:
        img = QPixmap(str(src))
        if not img.isNull():
            kind = model.get("kind", "")
            is_curated = (src.name.lower() == "thumb.png")
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, kind != "pixel")
            if kind == "live2d" and not is_curated and img.width() >= 1024 and img.height() >= 1024:
                painter.drawPixmap(
                    (w - h) // 2, 4, h - 8, h - 8, img.scaled(h - 8, h - 8, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
            else:
                src_crop = img
                if (not is_curated) and img.height() > img.width() * 1.25:
                    qimg = img.toImage()
                    y_top = 0
                    found = False
                    step_x = max(1, qimg.width() // 48)
                    for y in range(0, qimg.height(), 4):
                        for x in range(0, qimg.width(), step_x):
                            if qimg.pixelColor(x, y).alpha() > 24:
                                y_top = y
                                found = True
                                break
                        if found:
                            break
                    y0 = max(0, y_top - 6)
                    crop_h = max(1, int((qimg.height() - y0) * 0.56))
                    src_crop = img.copy(0, y0, img.width(), min(qimg.height() - y0, crop_h))
                mode = Qt.TransformationMode.FastTransformation if kind == "pixel" else Qt.TransformationMode.SmoothTransformation
                scaled = src_crop.scaled(w - 6, h - 2, Qt.AspectRatioMode.KeepAspectRatio, mode)
                painter.drawPixmap((w - scaled.width()) // 2, h - scaled.height(), scaled)
            painter.end()
            return pix
    painter = QPainter(pix)
    painter.setPen(QColor("#94a3b8"))
    f = painter.font()
    f.setPointSize(22)
    f.setBold(True)
    painter.setFont(f)
    icon_txt = {"toon3d": "3D", "mmd": "MMD", "vrm": "VRM", "live2d": "Live2D", "pixel": "도트"}.get(model.get("kind", ""), "AI")
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, icon_txt)
    painter.end()
    return pix


class ModelCard(QFrame):
    clicked = Signal(str)

    def __init__(self, model: dict[str, Any], thumb: QPixmap, selected: bool) -> None:
        super().__init__()
        self.model_id = model["id"]
        self.setProperty("class", "card")
        self.setProperty("selected", "true" if selected else "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(216)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)

        img_lbl = QLabel()
        img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_lbl.setPixmap(thumb)
        img_lbl.setStyleSheet("border-radius: 9px; background-color: #0d1526;")
        lay.addWidget(img_lbl)

        name_lbl = QLabel(model.get("name", self.model_id))
        name_lbl.setWordWrap(True)
        name_lbl.setStyleSheet("font-weight: 700; font-size: 12px; color: #f1f5f9; padding-top: 2px;")
        lay.addWidget(name_lbl)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(5)
        raw_kind = str(model.get("kind", "2d")).lower()
        kind_labels = {
            "toon3d": "3D 카툰",
            "sd": "2D 리깅",
            "live2d": "Live2D",
            "mmd": "MMD 3D",
            "vrm": "VRM 3D",
            "pixel": "도트",
        }
        b_kind = QLabel(kind_labels.get(raw_kind, raw_kind.upper()))
        if raw_kind == "mmd":
            b_kind.setProperty("class", "badge-mmd")
        elif raw_kind == "toon3d":
            b_kind.setProperty("class", "badge-toon3d")
        else:
            b_kind.setProperty("class", "badge")
        badge_row.addWidget(b_kind)
        if model.get("canWalk"):
            b_walk = QLabel("3D 산책")
            b_walk.setProperty("class", "badge-full")
            badge_row.addWidget(b_walk)
        elif model.get("supportsFullBody"):
            b_full = QLabel("손 빼꼼")
            b_full.setProperty("class", "badge-full")
            badge_row.addWidget(b_full)
        else:
            b_bust = QLabel("상반신 전용")
            b_bust.setProperty("class", "badge-bust")
            badge_row.addWidget(b_bust)
        badge_row.addStretch()
        lay.addLayout(badge_row)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.model_id)
        super().mousePressEvent(event)


class ControlPanelWindow(QMainWindow):
    def __init__(
        self,
        *,
        get_models: Callable[[], list[dict[str, Any]]],
        get_settings: Callable[[], dict[str, Any]],
        on_patch_settings: Callable[[dict[str, Any]], None],
        on_trigger: Callable[[dict[str, Any]], None],
        on_reload_models: Callable[[], None],
        root_dir: Path,
        models_dir: Path,
        custom_models_dir: Path,
        motions: list[tuple[str, str]],
        source_items: list[tuple[str, str, str]],
        autostart_cmd: str,
        app_icon: QIcon | None = None,
        on_install_hooks: Callable[[], str] | None = None,
        app_version: str = "1.2.0",
        on_check_update: Callable[[bool], None] | None = None,
        on_preview_voice: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self._get_models = get_models
        self._get_settings = get_settings
        self._on_patch = on_patch_settings
        self._on_trigger = on_trigger
        self._on_reload = on_reload_models
        self._root_dir = root_dir
        self._models_dir = models_dir
        self._custom_models_dir = custom_models_dir
        self._motions = motions
        self._source_items = source_items
        self._autostart_cmd = autostart_cmd
        self._on_install_hooks = on_install_hooks
        self._app_version = app_version
        self._on_check_update = on_check_update
        self._on_preview_voice = on_preview_voice

        self._cards: list[ModelCard] = []
        self._src_checks: dict[str, QCheckBox] = {}
        self._building = False

        self.setWindowTitle(f"홀로라이브 후부키 마스코트 제어판 v{app_version}")
        self.resize(880, 680)
        if app_icon and not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self.setStyleSheet(QSS.replace("__CHECK_ICON_PATH__", (root_dir / "app" / "web" / "check_white.svg").as_posix()))

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        main_lay = QVBoxLayout(root)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Header
        header = QFrame()
        header.setObjectName("header")
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(20, 14, 20, 14)
        title = QLabel(f"🦊 홀로라이브 후부키 마스코트 제어판  v{app_version}")
        title.setObjectName("title")
        h_lay.addWidget(title)
        h_lay.addSpacing(10)
        self.status_pill = QLabel("대기 중")
        self.status_pill.setObjectName("status-pill")
        h_lay.addWidget(self.status_pill)
        h_lay.addStretch()
        self.btn_update = QPushButton("🔄 업데이트 확인")
        self.btn_update.clicked.connect(self._handle_check_update)
        h_lay.addWidget(self.btn_update)
        btn_test = QPushButton("👁️ 지금 테스트 등장")
        btn_test.setObjectName("cta")
        btn_test.clicked.connect(lambda: self._emit_test(None, "happy"))
        h_lay.addWidget(btn_test)
        main_lay.addWidget(header)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_models_tab(), "🎭 후부키 모델 · 스타일")
        self.tabs.addTab(self._build_settings_tab(), "⚙️ 알림 · 보이스 · 인터랙션")
        main_lay.addWidget(self.tabs, 1)

        # Footer quick-test bar
        footer = QFrame()
        footer.setObjectName("footer")
        f_lay = QVBoxLayout(footer)
        f_lay.setContentsMargins(16, 10, 16, 12)
        f_lay.setSpacing(8)
        msg_row = QHBoxLayout()
        msg_lbl = QLabel("테스트 대사")
        msg_lbl.setStyleSheet("color:#94a3b8; font-weight:700;")
        msg_row.addWidget(msg_lbl)
        self.msg_input = QLineEdit("콘콘키츠네~! 요청하신 작업 다 끝났어요! 🌽✨")
        self.msg_input.setPlaceholderText("말풍선에 띄울 테스트 메시지를 입력하세요")
        msg_row.addWidget(self.msg_input, 1)
        f_lay.addLayout(msg_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        quick_defs = [
            ("🌽 백여우 후부키", {"model_id": "fubuki-live2d", "mood": "happy"}),
            ("👓 안경 후부키", {"model_id": "fubuki-glasses-live2d", "mood": "explain"}),
            ("🖤 쿠로카미", {"model_id": "fubuki-kurokami-live2d", "mood": "happy"}),
            ("👀 창 위 빼꼼", {"motion": "window_top_peek", "mood": "happy"}),
            ("🖐️ 손만 빼꼼", {"motion": "taskbar_eye_peek", "mood": "happy"}),
            ("💦 야바이!", {"mood": "panic", "summary": "야바이~! 에러가 났어요, 잠깐 확인해주세요! 💦"}),
        ]
        for label, extra in quick_defs:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, ex=dict(extra): self._emit_quick(ex))
            btn_row.addWidget(b)
        btn_qtest = QPushButton("❓ 질문 테스트")
        btn_qtest.clicked.connect(self._emit_question_test)
        btn_row.addWidget(btn_qtest)
        f_lay.addLayout(btn_row)
        main_lay.addWidget(footer)

        self.refresh_all()

    def _build_models_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(18, 14, 18, 10)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.chk_random = QCheckBox("🎲 매번 랜덤 후부키")
        self.chk_random.toggled.connect(self._on_random_toggled)
        top.addWidget(self.chk_random)
        top.addSpacing(14)

        self.btn_bust = QPushButton("상반신 모드 (권장)")
        self.btn_bust.setProperty("class", "seg")
        self.btn_bust.clicked.connect(lambda: self._on_framing_clicked("bust"))
        self.btn_full = QPushButton("확대 모드")
        self.btn_full.setProperty("class", "seg")
        self.btn_full.clicked.connect(lambda: self._on_framing_clicked("full"))
        top.addWidget(self.btn_bust)
        top.addWidget(self.btn_full)
        top.addStretch()

        btn_rescan = QPushButton("🔄 모델 다시 스캔")
        btn_rescan.clicked.connect(self._on_rescan_clicked)
        top.addWidget(btn_rescan)
        btn_folder = QPushButton("📂 모델 폴더 열기")
        btn_folder.clicked.connect(self._open_models_folder)
        top.addWidget(btn_folder)
        lay.addLayout(top)

        hint = QLabel("💡 기본 내장 3종은 모두 홀로라이브 시라카미 후부키 Live2D(백여우 · 만능 안경 · 쿠로카미) 전용으로 튜닝되어 있으며, 전용 보이스 39종과 실시간 립싱크를 지원합니다.")
        hint.setProperty("class", "hint")
        lay.addWidget(hint)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.grid_wrap = QWidget()
        self.grid_wrap.setObjectName("grid-wrap")
        self.grid = QGridLayout(self.grid_wrap)
        self.grid.setContentsMargins(2, 4, 2, 10)
        self.grid.setSpacing(12)
        self.scroll.setWidget(self.grid_wrap)
        lay.addWidget(self.scroll, 1)
        return tab

    def _build_settings_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(18, 14, 18, 10)
        outer.setSpacing(12)

        # Voice settings
        sec_voice = QFrame()
        sec_voice.setProperty("class", "section")
        v_lay = QVBoxLayout(sec_voice)
        v_lay.setContentsMargins(16, 14, 16, 14)
        v_lay.setSpacing(9)
        vt = QLabel("🔊 후부키 보이스 & 립싱크")
        vt.setProperty("class", "section-title")
        v_lay.addWidget(vt)

        self.chk_voice = QCheckBox("🎤 알림 · 클릭 · 쓰다듬기 시 후부키 음성 재생 (WebAudio 실시간 립싱크)")
        self.chk_voice.toggled.connect(lambda c: self._patch_if_ready({"voice_enabled": bool(c)}))
        v_lay.addWidget(self.chk_voice)

        vol_row = QHBoxLayout()
        vol_row.setSpacing(10)
        vol_row.addWidget(QLabel("볼륨"))
        self.sld_volume = QSlider(Qt.Orientation.Horizontal)
        self.sld_volume.setRange(0, 100)
        self.sld_volume.setValue(75)
        self.sld_volume.valueChanged.connect(self._on_volume_changed)
        vol_row.addWidget(self.sld_volume, 1)
        self.lbl_volume = QLabel("75%")
        self.lbl_volume.setFixedWidth(40)
        self.lbl_volume.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        vol_row.addWidget(self.lbl_volume)
        self.btn_voice_sample = QPushButton("🔊 보이스 미리듣기")
        self.btn_voice_sample.clicked.connect(self._handle_preview_voice)
        vol_row.addWidget(self.btn_voice_sample)
        v_lay.addLayout(vol_row)
        outer.addWidget(sec_voice)

        # Notification sources
        sec_src = QFrame()
        sec_src.setProperty("class", "section")
        s_lay = QVBoxLayout(sec_src)
        s_lay.setContentsMargins(16, 14, 16, 14)
        s_lay.setSpacing(8)
        sh = QHBoxLayout()
        t1 = QLabel("🔔 알림 소스 켜기 / 끄기")
        t1.setProperty("class", "section-title")
        sh.addWidget(t1)
        sh.addStretch()
        if self._on_install_hooks is not None:
            btn_hooks = QPushButton("🔗 AI 에이전트 훅 자동 설치")
            btn_hooks.clicked.connect(self._handle_install_hooks)
            sh.addWidget(btn_hooks)
        s_lay.addLayout(sh)
        for key, label, _short in self._source_items:
            chk = QCheckBox(label)
            chk.toggled.connect(lambda checked, k=key: self._on_source_toggled(k, checked))
            self._src_checks[key] = chk
            s_lay.addWidget(chk)
        outer.addWidget(sec_src)

        # Interaction & startup
        sec_int = QFrame()
        sec_int.setProperty("class", "section")
        i_lay = QVBoxLayout(sec_int)
        i_lay.setContentsMargins(16, 14, 16, 14)
        i_lay.setSpacing(9)
        t2 = QLabel("🖐️ 인터랙션 & 실행 옵션")
        t2.setProperty("class", "section-title")
        i_lay.addWidget(t2)

        self.chk_tracking = QCheckBox("👀 전역 마우스 시선 트래킹 (클릭 통과 상태에서도 눈/고개 따라감)")
        self.chk_tracking.toggled.connect(lambda c: self._patch_if_ready({"mouse_tracking": bool(c)}))
        i_lay.addWidget(self.chk_tracking)

        self.chk_patting = QCheckBox("🖐️ 머리 쓰다듬기 반응 (백여우/안경: 행복 · 쿠로카미: 츤데레 뾰루퉁)")
        self.chk_patting.toggled.connect(lambda c: self._patch_if_ready({"head_patting": bool(c)}))
        i_lay.addWidget(self.chk_patting)

        self.chk_bubble_reply = QCheckBox("💬 말풍선에서 에이전트 질문 · 권한 직접 응답 (Enter: 전송 / Esc: 창에서 입력)")
        self.chk_bubble_reply.toggled.connect(lambda c: self._patch_if_ready({"bubble_reply": bool(c)}))
        i_lay.addWidget(self.chk_bubble_reply)

        self.chk_click_through = QCheckBox("🖱️ 완전 클릭 통과 모드 (캐릭터·말풍선 포함 모든 클릭 투과)")
        self.chk_click_through.toggled.connect(lambda c: self._patch_if_ready({"click_through": bool(c)}))
        i_lay.addWidget(self.chk_click_through)

        self.chk_autostart = QCheckBox("🚀 Windows 시작 시 트레이에 자동 실행")
        self.chk_autostart.toggled.connect(self._on_autostart_toggled)
        i_lay.addWidget(self.chk_autostart)

        self.chk_auto_update = QCheckBox("🔄 시작 시 자동 업데이트 확인 (GitHub Releases)")
        self.chk_auto_update.toggled.connect(lambda c: self._patch_if_ready({"auto_update_check": bool(c)}))
        i_lay.addWidget(self.chk_auto_update)
        outer.addWidget(sec_int)

        # Display options
        sec_disp = QFrame()
        sec_disp.setProperty("class", "section")
        d_lay = QGridLayout(sec_disp)
        d_lay.setContentsMargins(16, 14, 16, 14)
        d_lay.setHorizontalSpacing(14)
        d_lay.setVerticalSpacing(10)
        t3 = QLabel("🎬 표시 옵션")
        t3.setProperty("class", "section-title")
        d_lay.addWidget(t3, 0, 0, 1, 2)

        d_lay.addWidget(QLabel("등장 모션"), 1, 0)
        self.cmb_motion = QComboBox()
        self.cmb_motion.addItem("🎲 매번 랜덤 모션 (기본)", "random")
        for key, label in self._motions:
            self.cmb_motion.addItem(label, key)
        self.cmb_motion.currentIndexChanged.connect(lambda _i: self._patch_if_ready({"motion_mode": self.cmb_motion.currentData()}))
        d_lay.addWidget(self.cmb_motion, 1, 1)

        d_lay.addWidget(QLabel("등장 모니터"), 2, 0)
        self.cmb_monitor = QComboBox()
        self.cmb_monitor.addItem("모든 모니터 무작위", "all")
        self.cmb_monitor.addItem("주 모니터만", "primary")
        self.cmb_monitor.currentIndexChanged.connect(lambda _i: self._patch_if_ready({"monitor_mode": self.cmb_monitor.currentData()}))
        d_lay.addWidget(self.cmb_monitor, 2, 1)

        d_lay.addWidget(QLabel("말풍선 유지 시간"), 3, 0)
        self.cmb_duration = QComboBox()
        for ms, lbl in ((8000, "8초"), (12000, "12초 (기본)"), (18000, "18초"), (0, "수동으로 닫을 때까지")):
            self.cmb_duration.addItem(lbl, ms)
        self.cmb_duration.currentIndexChanged.connect(lambda _i: self._patch_if_ready({"duration_ms": self.cmb_duration.currentData()}))
        d_lay.addWidget(self.cmb_duration, 3, 1)
        d_lay.setColumnStretch(1, 1)
        outer.addWidget(sec_disp)

        outer.addStretch()
        return tab

    def _on_volume_changed(self, value: int) -> None:
        val = max(0, min(100, int(value)))
        self.lbl_volume.setText(f"{val}%")
        self._patch_if_ready({"voice_volume": val})

    def _handle_preview_voice(self) -> None:
        if self._on_preview_voice is not None:
            self._on_preview_voice()
        else:
            self._emit_test(None, "happy")

    def _patch_if_ready(self, patch: dict[str, Any]) -> None:
        if self._building:
            return
        self._on_patch(patch)

    def refresh_all(self) -> None:
        self._building = True
        try:
            s = self._get_settings()
            models = self._get_models()
            self.status_pill.setText(f"대기 중 · 후부키 {len(models)}종 준비됨")

            model_mode = s.get("model_mode", "random")
            self.chk_random.setChecked(model_mode == "random")

            frame_mode = s.get("framing_mode", "bust")
            self.btn_bust.setProperty("active", "true" if frame_mode == "bust" else "false")
            self.btn_full.setProperty("active", "true" if frame_mode == "full" else "false")
            self.btn_bust.style().unpolish(self.btn_bust); self.btn_bust.style().polish(self.btn_bust)
            self.btn_full.style().unpolish(self.btn_full); self.btn_full.style().polish(self.btn_full)

            # Rebuild character card grid cleanly
            while self.grid.count():
                item = self.grid.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.deleteLater()
            self._cards.clear()

            for idx, m in enumerate(models):
                thumb = _make_card_pixmap(m, self._root_dir, self._custom_models_dir)
                card = ModelCard(m, thumb, selected=(model_mode == m["id"]))
                card.clicked.connect(self._on_card_clicked)
                self.grid.addWidget(card, idx // 3, idx % 3)
                self._cards.append(card)

            # Voice settings
            self.chk_voice.setChecked(bool(s.get("voice_enabled", True)))
            vol = max(0, min(100, int(s.get("voice_volume", 75))))
            self.sld_volume.setValue(vol)
            self.lbl_volume.setText(f"{vol}%")

            # Notification sources
            sources = s.get("sources") or {}
            for key, chk in self._src_checks.items():
                chk.setChecked(bool(sources.get(key, True)))

            self.chk_tracking.setChecked(bool(s.get("mouse_tracking", True)))
            self.chk_patting.setChecked(bool(s.get("head_patting", True)))
            self.chk_bubble_reply.setChecked(bool(s.get("bubble_reply", True)))
            self.chk_click_through.setChecked(bool(s.get("click_through", False)))
            self.chk_autostart.setChecked(_is_autostart_enabled())
            self.chk_auto_update.setChecked(bool(s.get("auto_update_check", True)))

            def set_combo(cmb: QComboBox, val: Any) -> None:
                i = cmb.findData(val)
                cmb.setCurrentIndex(i if i >= 0 else 0)

            set_combo(self.cmb_motion, s.get("motion_mode", "random"))
            set_combo(self.cmb_monitor, s.get("monitor_mode", "all"))
            set_combo(self.cmb_duration, s.get("duration_ms", 12000))
        finally:
            self._building = False

    def _on_card_clicked(self, model_id: str) -> None:
        self._on_patch({"model_mode": model_id})
        self.refresh_all()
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
        self.refresh_all()

    def _on_framing_clicked(self, mode: str) -> None:
        self._on_patch({"framing_mode": mode})
        self.refresh_all()
        s = self._get_settings()
        mid = s.get("model_mode")
        models = self._get_models()
        cur_m = next((m for m in models if m["id"] == mid), None)
        if mode == "full" and (not cur_m or not cur_m.get("supportsFullBody")):
            fm = next((m for m in models if m.get("supportsFullBody")), None)
            if fm:
                mid = fm["id"]
        target_m = next((m for m in models if m["id"] == mid), None)
        is_walker = bool(target_m and str(target_m.get("kind", "")).lower() in ("toon3d", "3d", "vrm", "mmd") and target_m.get("canWalk", True))
        self._on_trigger({
            "model_id": None if mid == "random" else mid,
            "framing_mode": mode,
            "motion": "taskbar_walk" if (mode == "full" and is_walker) else ("taskbar_bust_lean" if mode == "bust" else "taskbar_eye_peek"),
            "mood": "happy",
            "summary": "전신 모드로 전환했어요! ✨" if mode == "full" else "상반신 모드로 전환했어요! ✨",
            "force": True,
        })

    def _on_rescan_clicked(self) -> None:
        self._on_reload()
        self.refresh_all()

    def _open_models_folder(self) -> None:
        target = self._custom_models_dir if self._custom_models_dir != self._models_dir else self._models_dir
        target.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["explorer", str(target)])

    def _on_source_toggled(self, key: str, checked: bool) -> None:
        if self._building:
            return
        self._on_patch({"sources": {key: bool(checked)}})

    def _on_autostart_toggled(self, checked: bool) -> None:
        if self._building:
            return
        _set_autostart(bool(checked), self._autostart_cmd)

    def _handle_install_hooks(self) -> None:
        if self._on_install_hooks is None:
            return
        msg = self._on_install_hooks()
        QMessageBox.information(self, "AI 에이전트 훅 설치", msg)

    def set_update_available(self, latest_version: str | None) -> None:
        if latest_version:
            self.btn_update.setText(f"⬆️ v{latest_version} 업데이트")
            self.btn_update.setStyleSheet("background-color:#059669; color:#ffffff; border:1px solid #34d399; padding:7px 14px;")
        else:
            self.btn_update.setText("🔄 업데이트 확인")
            self.btn_update.setStyleSheet("")

    def _handle_check_update(self) -> None:
        if self._on_check_update is None:
            return
        self.btn_update.setEnabled(False)
        self.btn_update.setText("⏳ 확인 중...")
        try:
            self._on_check_update(True)
        finally:
            self.btn_update.setEnabled(True)

    def _emit_test(self, model_id: str | None, mood: str) -> None:
        payload: dict[str, Any] = {
            "mood": mood,
            "summary": (self.msg_input.text() or "테스트 알림이에요! ✨").strip(),
            "force": True,
        }
        if model_id and model_id != "random":
            payload["model_id"] = model_id
        self._on_trigger(payload)

    def _emit_quick(self, extra: dict[str, Any]) -> None:
        payload: dict[str, Any] = {
            "summary": (self.msg_input.text() or "테스트 알림이에요! ✨").strip(),
            "force": True,
        }
        payload.update(extra)
        self._on_trigger(payload)

    def _emit_question_test(self) -> None:
        prompt = (self.msg_input.text() or "테스트 작업을 어떤 방식으로 진행할까요?").strip()
        if prompt == "콘콘키츠네~! 요청하신 작업 다 끝났어요! 🌽✨":
            prompt = "테스트 작업을 어떤 방식으로 진행할까요?"
        self._on_trigger(
            {
                "source": "antigravity",
                "persona": "antigravity",
                "via": "demo",
                "mood": "explain",
                "force": True,
                "is_demo": True,
                "summary": prompt,
                "question": {
                    "kind": "choice",
                    "agent": "Antigravity",
                    "persona": "antigravity",
                    "badge": "질문 테스트 · 후부키",
                    "is_demo": True,
                    "questions": [
                        {
                            "question": prompt,
                            "header": "방식",
                            "options": [
                                {"label": "자동 실행", "description": "변경 사항 적용 후 테스트"},
                                {"label": "미리보기", "description": "수정 계획 먼저 확인"},
                                {"label": "건너뛰기", "description": "지금은 보류"},
                            ],
                            "multi_select": False,
                            "allow_text": True,
                            "placeholder": "직접 답변 입력…",
                        }
                    ],
                },
            }
        )

    def closeEvent(self, event) -> None:
        # Keep daemon running cleanly in tray!
        event.ignore()
        self.hide()