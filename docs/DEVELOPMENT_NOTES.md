# 프로젝트 요청 내역 · 사고과정 · 수행 결과

## 1. 사용자 명령 (요청 내역)

1. **초기 콘셉트 및 공개 배포 (`v1.0.x`)**: 알람·작업 완료 시 모니터 모서리나 작업표시줄에서 등장해 말풍선으로 알려주는 데스크톱 마스코트를 만들고 공개 GitHub 레포지토리와 Windows 설치파일로 배포.
2. **말풍선 질문 처리 · Live2D 개선 · 자동 업데이트 (`v1.1.x`–`v1.2.x`)**: AI 에이전트 질문/승인을 말풍선에서 직접 응답할 수 있도록 브로커/훅을 추가하고, GitHub Release 기반 SHA-256 검증 자동 업데이터 구현.
3. **후부키 단독 범용 알림 허브 개편 (`v1.3.0`)**: 홀로라이브 시라카미 후부키만 남기고 범용 Windows 11 알림 허브(메신저/메일/브라우저/개발도구/타이머·뽀모도로·알람/CLI·웹훅/PC 상태 모니터) 및 네이티브 Fluent UI 제어판으로 전면 개편.
4. **Live2D 입 정밀 점검 · 보이스 재배치 · 크기 조절 · 디스플레이 1/2 선택 · 잔여 에셋 완전 제거 (`v1.4.0`)**: 입 떠다님(텍스처 잔상·`model.focus()` 단위 원 고정·립싱크) 수정, 42종 상황/시간대별 보이스 재배치, `60%~150%` 크기 조절, Win32 `디스플레이 1, 2` 선택, 비후부키 잔여 에셋 완전 삭제 및 `[InstallDelete]`.
5. **후부키 악세사리 추가 (`v1.5.0`)**: Live2D 후부키에 자유롭게 조합할 수 있는 악세사리(왕관, 수콘부, 헤일로, 안경/선글라스, 여우 가면, 수염, 마이크, 방울, 오루얀, 폭스 버거)를 추가하고, 제어판과 트레이에서 즉시 착용·해제할 수 있도록 구현.

---

## 2. 핵심 설계 (`v1.5.0`)

- **스튜디오급 4x SVG → PNG 에셋 (`tools/render_fubuki_accessories.py`)**:
  - `numpy`/`scipy`/`cairosvg` 의존성 없이 Python stdlib + Pillow + Headless Chrome `<canvas>`로 4배 슈퍼샘플링 SVG를 투명 PNG로 렌더링한 뒤 `LANCZOS` 다운샘플링해 `models/accessories/`에 12종 + `accessories.json`(`version: "1.5.0"`)을 생성했습니다.
  - `fox_whiskers.png`는 중앙 영역(`x=120..240`)을 투명하게 비워 입·코와 겹치지 않도록 설계했습니다.
- **0-프레임 지연 Live2D 메시 추적 (`app/web/live2d_ctrl.js`)**:
  - `internal.update` 래퍼 내부에서 `coreModel.update()` 직후 `_updateAccessories(core)`를 실행해 눈(`ArtMeshEyewhiteL/R`)·목/칼라(`ArtMeshNeckwear2`) 변형 좌표에 0-프레임 지연으로 밀착시킵니다.
  - `SLOT_Z_ORDER`(`shoulder_l`, `shoulder_r`, `neck`, `ear_side`, `head`, `face`, `eyewear`, `mic`) 순으로 `ledgeClearOverlay` **이전**에 배치해 `taskbar_bust_lean`/`taskbar_eye_peek`/`window_top_peek`에서도 작업표시줄 영역(`y > 350`)으로 절대 번지지 않습니다.
  - `eyewear` 슬롯 착용 시 `fubuki-glasses-live2d`의 기본 `haloUrl`을 자동으로 숨겨 안경 이중 중첩을 방지하고, 해제 시 즉시 복원합니다.
  - `setAccessories()`와 `window.setAccessories(specs, extendMs)`를 통해 화면에 표시 중인 후부키가 다시 슬라이드하지 않고 실시간으로 갈아입으며 히트맵도 갱신됩니다.
- **설정·API·제어판·트레이 통합 (`app/mascot_app.py`, `app/control_panel.py`)**:
  - `load_accessory_catalog()`, `normalize_accessories()`, `toggle_accessory_id()`, `resolve_accessory_specs()`로 슬롯당 1개 규칙과 정합성을 보장하고 `GET /api/accessories`(Origin 검증)를 제공합니다.
  - 제어판 `마스코트 · 음성` 페이지에 `sparkle` 아이콘, 2행 Fluent 툴바(착용 요약·추천 세트 3종·전부 해제·미리 보기), 3×4 `AccessoryCard` 그리드를 추가했고, 트레이에 **`후부키 악세사리`** 서브메뉴를 추가했습니다.

---

## 3. 수행 결과 (`v1.5.0`)

- **에셋 12종 / 8슬롯 / 추천 세트 3종**:
  - `head`: `fubuking_crown`, `head_sukonbu`, `star_halo`
  - `eyewear`: `red_glasses`, `gold_glasses`, `neon_shades`
  - `ear_side`: `kitsune_mask`
  - `face`: `fox_whiskers`
  - `neck`: `suzu_bell`
  - `mic`: `gamer_mic`
  - `shoulder_r`: `oruyan_shoulder`
  - `shoulder_l`: `fox_burger`
  - 프리셋: `후부킹 세트`, `마스코트 세트`, `방송인 세트`
- **시각 검수 & 보정**: 헤드리스 Chrome 시트(`scratch/fubuki_accessories_sheet.png`)로 12종 개별 착용, 시라카미·만능 안경(이중 안경 없음)·쿠로카미 조합, 고개 회전(`ptr(1.1,-0.3)`), `taskbar_eye_peek`까지 확인하고 `suzu_bell` 리본 꼬리 확장, `fox_burger` 하이라이트 정리 및 10개 좌표·크기 미세 보정을 완료했습니다.
- **검증 및 배포**: `tests/test_mascot_suite.py`에 카탈로그/PNG/슬롯/HTTP 테스트, 헤드리스 Chrome 8슬롯·이중 안경 방지·라이브 `setAccessories([])` 복원 E2E 테스트, 오프스크린 실제 `PySide6` 12카드·프리셋·해제 테스트를 추가해 검증 후 Windows CI(`v1.5.0`)로 배포합니다.

---

## 4. 안정성 · 충돌 버그 수정 (`v1.5.1`)

- **콜드스타트 루프백 경쟁 & 다중 실행 충돌 수정 (`app/mascot_app.py`)**:
  - `AntigravityTrayApp.__init__`에서 `ReusableThreadingHTTPServer`를 `MascotOverlayWindow` 생성 **이전**에 바인딩해 `QtWebEngine`의 초기 `index.html` 로드 실패를 제거했습니다.
  - `--panel` / 중복 실행 시 `PySide6`·`QtWebEngine`을 로드하기 전에 `GET /health` 확인 후 `/api/open_panel` (또는 `/notify`)로 즉시 전달하도록 개선했습니다.
  - `QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture = False`, 초기 로드 실패 재시도(최대 8회), `renderProcessTerminated` 자동 복구를 추가했습니다.
- **Qt6 위젯 수명주기 크래시(`0xC0000005`) · HWND 폭증 · 슬라이더 재구성 수정 (`app/control_panel.py`, `app/mascot_app.py`)**:
  - `ModelCard`/`AccessoryCard`의 `clicked` emit을 `super().mousePressEvent(event)` 이후 `QTimer.singleShot(0, ...)`로 지연했습니다.
  - `w.setParent(None); w.deleteLater()` 대신 `_dispose_layout_widget()`으로 교체하고 `schedule_refresh()` 코얼레싱 및 모델/악세사리/프리셋 그리드 인플레이스 재사용 캐시를 도입했습니다.
  - `sld_volume`/`sld_scale` 드래그 중 `100ms` 디바운스(`sliderReleased` 즉시 플러시) 및 `isSliderDown()` 보호를 추가했습니다.
- **64비트 Windows `ctypes` 핸들 절삭 수정 (`app/notification_hub.py`, `app/control_panel.py`)**:
  - `_win32_hub_apis()`로 `CreateToolhelp32Snapshot`, `Process32FirstW/NextW`, `CloseHandle`, `GetForegroundWindow`, `MonitorFromWindow`, `GetMonitorInfoW`, `GetSystemPowerStatus`, `GlobalMemoryStatusEx`와 `DwmSetWindowAttribute`의 64비트 `argtypes`/`restype`를 명시하고 핸들 값을 정규화했습니다.
- **자동 업데이트 파일 잠금 · 이중 재실행 충돌 수정 (`app/updater.py`, `app/mascot_app.py`, `installer/AntigravityChan.iss`)**:
  - `--quit`이 `GET /health` 종료까지 대기하고 `_shutdown_resources()`가 `server.server_close()`까지 수행한 뒤 메인 스레드에서 설치 파일을 실행하도록 수정했습니다.
  - `/RESTARTAPPLICATIONS` 제거 및 `RestartApplications=no`로 Inno Setup `[Run]`과 중복 실행되지 않도록 정리했습니다.
- **Frozen `console=False` `None` stdio · `cp949` 인코딩 보호 (`app/mascot_app.py`, `app/cli_runner.py`, `hooks/antigravity_stop_hook.py`)**:
  - `_ensure_safe_stdio()` 및 `_safe_emit_json_str()`를 추가해 `stdout`/`stderr`가 `None`이거나 `cp949` 파이프여도 안전하게 UTF-8/ASCII JSON을 출력합니다.
- **`[확대]`(`closeupFraming`) 모드 및 Live2D 비동기 경합 수정 (`models/registry.json`, `app/web/live2d_ctrl.js`, `app/web/index.html`)**:
  - 3종 후부키 모델에 `closeupFraming`(`scaleMul: 1.38, focusY: 0.28, posY: 32`)을 추가하고 `setAccessories`, `loadAndPlay`, `showMascot`에 시퀀스 토큰(`_accSeq`, `_loadSeq`, `showSeq`)을 적용했습니다.
  - 악세사리 토글 시 `_skip_live_push`로 중복 호출을 제거하고 `window.setAccessories(..., summaryMsg)`로 말풍선 요약 텍스트를 즉시 갱신합니다.
