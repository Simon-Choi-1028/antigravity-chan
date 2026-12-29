# 프로젝트 요청 내역 · 사고과정 · 수행 결과

## 1. 사용자 명령 (요청 내역)

1. **초기 콘셉트 및 공개 배포 (`v1.0.x`)**: 알람·작업 완료 시 모니터 모서리나 작업표시줄에서 등장해 말풍선으로 알려주는 데스크톱 마스코트를 만들고 공개 GitHub 레포지토리와 Windows 설치파일로 배포.
2. **말풍선 질문 처리 · Live2D 개선 · 자동 업데이트 (`v1.1.x`–`v1.2.x`)**: AI 에이전트 질문/승인을 말풍선에서 직접 응답할 수 있도록 브로커/훅을 추가하고, GitHub Release 기반 SHA-256 검증 자동 업데이터 구현.
3. **후부키 단독 범용 알림 허브 개편 (`v1.3.0`)**: 홀로라이브 시라카미 후부키만 남기고 범용 Windows 11 알림 허브(메신저/메일/브라우저/개발도구/타이머·뽀모도로·알람/CLI·웹훅/PC 상태 모니터) 및 네이티브 Fluent UI 제어판으로 전면 개편.
4. **Live2D 입 정밀 점검 · 보이스 재배치 · 크기 조절 · 디스플레이 1/2 선택 · 잔여 에셋 완전 제거 (`v1.4.0`)**:
   - 후부키 입이 떠다니는 현상을 Live2D 텍스처·시선·립싱크 전체에서 점검해 수정.
   - 음성을 알림 맥락과 시간대에 맞게 재배치하고 보강.
   - 마스코트 크기(`60%~150%`) 조절 기능 추가.
   - 모니터 선택을 `주 모니터/모든 모니터`에서 Windows `디스플레이 1`, `디스플레이 2`, … 번호별로 전환.
   - 비(非)후부키 에셋·렌더러·3D 도구·문서 및 업그레이드 잔여 폴더를 100% 제거.

---

## 2. 핵심 설계 및 원인 분석 (`v1.4.0`)

- **입이 떠다니던 근본 원인 3가지**:
  1. `texture_00.png` 내 `ArtMeshMouthClose` 고립 섬 영역에 불투명 흰색 타원 잔상이 남아 있었고, `ArtMeshFace` 윗입술 영역에 어두운 고스트 윤곽선이 남아 있었습니다. 순수 Pillow 기반 `tools/fix_fubuki_mouth_texture.py`로 두 텍스처(시라카미/쿠로카미)에서 턱선과 미소선을 건드리지 않고 잔상만 투명화·복원했습니다.
  2. `pixi-live2d-display`의 `model.focus(fx, fy)`가 `Math.atan2`로 항상 단위 원(반지름 `1.0`)으로 정규화해 중립 시선에서도 `ParamAngleY=+30°`가 고정되던 문제를 `focusController.focus(gx, gy)` 직접 호출(`_applyGazeFocus`)과 합성 후 각도 클램프(`ParamAngleX ±16°`, `ParamAngleY/Z ±12°`, `ParamBodyAngleX/Z ±8°`)로 해결했습니다.
  3. 무음 구간에 합성 사인파가 섞이거나 표정(`Surprised`, `Laugh`)이 `ParamMouthOpenY`를 다시 여는 문제를 분리해, 음성 활성 시 순수 WebAudio 진폭만 반영하고 매 프레임 `ParamMouthOpenY`/`ParamA`를 무조건 기록하도록 수정했습니다.
- **업그레이드 시 비(非)후부키 모델이 되살아나던 원인**:
  - 기존 Inno Setup `.iss`에 `[InstallDelete]`가 없어 구버전 `_internal\models\*`가 디스크에 남았고, 기존 `load_models()`가 미등록 폴더를 자동 탐색했습니다. `[InstallDelete]` 5개 경로 정리와 `load_models()`의 엄격한 `fubuki-*` 화이트리스트 검증으로 이중 차단했습니다.
- **Windows 디스플레이 번호 일치**:
  - `EnumDisplayMonitors` + `GetMonitorInfoW`(`MONITORINFOEXW.szDevice`)와 `QGuiApplication.screens()`를 매칭해 `\\.\DISPLAY1`, `\\.\DISPLAY2` 순서를 따르도록 구현하고, `_compute_placement`와 `_find_open_window_ledge` 양쪽에 동일하게 적용했습니다.
- **동적 크기 조절과 해상도 유지**:
  - `compute_scaled_geometry(mascot_scale, use_full, has_question)`으로 `60%~150%` 배율에 맞춰 오버레이 창 크기와 `#char-slot` CSS 변수를 동기화하고, `live2d_ctrl.js`의 `setDisplayScale()`로 WebGL 슈퍼샘플링 해상도를 높여 확대 시에도 선명하게 렌더링합니다.

---

## 3. 수행 결과 (`v1.4.0`)

- **순수 후부키 전용 구성**:
  - `app/web/`의 `mmd3d.js`, `vrm3d.js`, `toon3d.js`, `pixel_rig.js`, `sd_rig.js`, `check_white.svg`, Three.js/MMD/VRM 벤더 11개, `models/shared_hands/`, `grip_hands.png`, 3D·QA 도구 4종, `docs/AI_CHARACTER_WORKFLOW.md`를 삭제하고 `hand_left.png`/`hand_right.png`를 `models/fubuki-live2d/`로 이동했습니다.
  - `installer/AntigravityChan.iss`에 `[InstallDelete]`를 추가하고 `app/version.py`와 버전 정보를 `1.4.0`으로 올렸습니다(`AppId`·설치 경로·실행 파일명 유지).
- **Live2D 텍스처 · 썸네일 · 아이콘 재생성**:
  - `tools/fix_fubuki_mouth_texture.py` (순수 Pillow, 멱등 확인) 및 `tools/render_fubuki_icons.py`로 `texture_00.png`, `thumb.png` 3종, `icon.png`, `installer/app_icon.ico`를 갱신했습니다.
  - 헤드리스 Chrome 확대 렌더링으로 시라카미·쿠로카미의 닫힌 입, 중간 열림, 크게 벌린 입, 표정 전환 후 무음 닫힘, 극단적 시선 클램프에서 흰 타원·고스트 윤곽선이 완전히 사라졌음을 확인했습니다.
- **후부키 보이스 42종 재배치 (`tools/fetch_fubuki_voices.py`, `models/voices/voices.json`, `app/web/fubuki_voice.js`)**:
  - `f-077.mp3`(`ohayou`), `f-054.mp3`(`oyasumi`), `f-119.mp3`(`kitaze`) 3종을 추가해 총 42클립(`f-064.mp3` 제외 유지)으로 구성했습니다.
  - 맥락별 카테고리(`message`, `complete`, `timer`, `focus_start`, `info`, `greeting`, `question`, `panic`, `pet`, `tap`), 길이 비례 가중치(`math_class`는 `focus_start` 전용 `0.35`), 시간대 필터(`hours`)를 적용했습니다.
- **제어판 · 트레이 UI (`app/control_panel.py`, `app/mascot_app.py`)**:
  - `마스코트 크기` 슬라이더(`60%~150%`, `100%` 초기화, 미리 보기) 및 트레이 서브메뉴 추가.
  - 동적 `표시할 디스플레이` 드롭다운(`디스플레이 1`, `디스플레이 2`, …, `모든 디스플레이`) 및 트레이 서브메뉴 추가.
  - 구버전 설정(`model_mode: "hisui-tenya"`, `monitor_mode: "primary"`, `motion_mode: "taskbar_walk"`) 자동 마이그레이션 유지.
- **검증 및 배포**:
  - `tests/test_mascot_suite.py`를 `v1.4.0` 기준으로 갱신(비후부키 제거 및 잔여 폴더 무시, 텍스처 픽셀 검증, 보이스 42종/시간대/카테고리, 배율 지오메트리, 디스플레이 매핑, 헤드리스 Chrome E2E, 제어판 위젯 테스트)하고 Windows CI 빌드(`v1.4.0`)를 통해 `AntigravityChanSetup.exe` + `SHA256SUMS.txt`를 배포합니다.
