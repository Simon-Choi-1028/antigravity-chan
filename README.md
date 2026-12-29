# 안티그래비티-쨩 (Antigravity-chan) — Hololive Shirakami Fubuki Edition

Desktop Mate 스타일의 투명 오버레이 **홀로라이브 시라카미 후부키 전용 Live2D 데스크톱 마스코트**입니다.  
**3종 Live2D 모델(백여우 · 만능 안경 · 쿠로카미)**, **큐레이션 보이스 팩 39종 & 실시간 WebAudio 립싱크**, **전용 제어판 GUI**, **Windows 자동 업데이트 & 설치파일(`AntigravityChanSetup.exe`)**, **픽셀 단위 클릭 통과(`WS_EX_TRANSPARENT`)**, **전역 마우스 시선 트래킹 & 머리 쓰다듬기**, **말풍선 에이전트 질문/승인 응답**을 지원합니다.

---

## 설치파일로 바로 설치 (Windows 64-bit)

[Releases](https://github.com/Simon-Choi-1028/antigravity-chan/releases) 페이지에서 **`AntigravityChanSetup.exe`** 를 받아 실행하세요 (관리자 권한 불필요 · Python 불필요).
- 기존 `v1.1.0` / `v1.1.1` 사용자는 제어판 우측 상단 또는 트레이의 **`업데이트 확인`**으로 바로 `v1.2.0` 자동 업데이트가 가능합니다.
- 시작 메뉴 / 바탕화면에 **`안티그래비티-쨩 제어판`** 바로가기가 생성되며, 트레이 아이콘 좌클릭/더블클릭으로 언제든 열 수 있습니다.

---

## 기본 내장 모델 (후부키 Live2D 3종)

| ID | 이름 | 엔진 | 특징 | 보이스 프로필 |
| :--- | :--- | :--- | :--- | :---: |
| `fubuki-live2d` | 시라카미 후부키 (기본 백여우 🌽) | Live2D Cubism 4 | 여우귀 더블 트위치 · 목도리 물리 · 스카이 시안 말풍선 · 🌽/🦊 파티클 | `shirakami` |
| `fubuki-glasses-live2d` | 시라카미 후부키 (만능 안경 👓) | Live2D Cubism 4 | 0-lag 눈 위치 추적 안경 · 크림슨 레드 말풍선 · 👓/🌽 파티클 | `glasses` |
| `fubuki-kurokami-live2d` | 쿠로카미 후부키 (흑여우 얼터 🖤) | Live2D Cubism 4 | 다크 옵시디언 말풍선 · 츤데레 `ParamPout` 쓰다듬기 · 🖤/⚡/💢 파티클 | `kurokami` |

---

## 주요 기능 (`v1.2.0`)

- **전용 큐레이션 보이스 팩 (`models/voices/`, 39 클립 · 2.08 MB)**: `shirakami` / `glasses` / `kurokami` 프로필 × 6 카테고리(`happy`, `explain`, `question`, `panic`, `pet`, `tap`)를 내장하고 `app/web/fubuki_voice.js`의 WebAudio `AnalyserNode` + OneEuro 필터로 실시간 립싱크를 구동합니다. (오디오 장치 없음/무음 환경에서는 텍스트 비짐으로 자동 폴백)
- **후부키 맞춤형 Live2D 안무 (`app/web/live2d_ctrl.js`)**: 여우귀 쫑긋/더블 트위치, 질문 시 갸우뚱 귀 반응, 패닉(`ParamFright`) 떨림, 목도리 바람 물리(`ParamScarfPullL/R`), 안경 0-lag 눈 추적, `ParamHairpinVisible` 초기화, 변형별 쓰다듬기(백여우/안경 행복 vs 쿠로카미 츤데레 뾰루퉁).
- **6종 빼꼼 모션 & 창 추적**: 작업표시줄/열린 창 상단 손만 빼꼼, 상반신 내밀기, 좌·우 베젤 빼꼼, 화면 상단 거꾸로 빼꼼 (`gl.scissor` 하단 10px 컷으로 베젤 누출 0px).
- **전용 제어판 GUI (`app/control_panel.py`)**: 3종 고해상도 WebGL 썸네일 카드 그리드, 보이스 ON/OFF · 볼륨 슬라이더(0–100%) · 미리듣기 버튼, 알림 소스 토글, AI 에이전트 훅 자동 설치, 자동 업데이트 확인, 빠른 테스트 바.
- **말풍선 에이전트 Q&A**: Antigravity / Claude Code / Codex의 질문·권한 요청·계획 승인을 말풍선에서 직접 클릭/입력해 응답합니다.
- **픽셀 단위 클릭 통과 & 전역 시선/쓰다듬기**: 투명 여백은 클릭을 통과시키고 실제 캐릭터/말풍선 픽셀만 인터랙션하며, 120 FPS 스프링 물리로 눈과 고개가 커서를 따라갑니다.

---

## 커스텀 모델 추가 (선택)

제어판 → **`📂 모델 폴더 열기`**에 폴더를 넣고 **`🔄 모델 다시 스캔`**을 누르면 Live2D(`*.model3.json`), MMD(`*.pmx`/`*.pmd`+`*.vmd`), VRM/GLB, 2D PNG 커스텀 모델을 자동 인식합니다.

---

## 개발 환경에서 직접 실행 & 설치파일 빌드

```powershell
git clone https://github.com/Simon-Choi-1028/antigravity-chan.git
cd antigravity-chan

python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# AI 에이전트 훅 등록 (Antigravity + Claude Code + Codex)
.venv\Scripts\python install_hook.py --all

# 제어판과 함께 실행
.venv\Scripts\python app\mascot_app.py --panel

# 단위 테스트 + 헤드리스 Chrome WebGL E2E 테스트
.venv\Scripts\python -m unittest discover -s tests -v

# Windows 설치파일(dist\AntigravityChanSetup.exe) 빌드
powershell -ExecutionPolicy Bypass -File installer\build_installer.ps1
```

> **라이선스 & 출처**:
> - Live2D 모델: [osh3772-star/Fubuki-live2d](https://github.com/osh3772-star/Fubuki-live2d) 팬메이드 모델 기반
> - 보이스 클립: [hanyuu233/fubuki-button](https://github.com/hanyuu233/fubuki-button) (`tools/fetch_fubuki_voices.py`로 수집 · 검증, 과격한 공포 스크림 클립 제외)

---

## 개발 인수인계 문서

사용자 요청 내역, 사고과정 요약 및 수행 결과는 [docs/DEVELOPMENT_NOTES.md](docs/DEVELOPMENT_NOTES.md)에 정리되어 있습니다.
