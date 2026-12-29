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
