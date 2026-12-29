# 알림 허브 · 후부키 에디션 (Antigravity-chan)

Windows 11 기본 유틸리티(`설정` · `시계`) 감성의 **네이티브 Fluent UI 범용 알림 허브**입니다.  
Windows의 모든 앱 알림, 타이머·알람·뽀모도로, CLI/로컬 웹훅, PC 상태 감시를 한곳에 모으고, **홀로라이브 시라카미 후부키 Live2D 3종 & 상황·시간대별 큐레이션 보이스 팩 42종**과 **Windows 11 Fluent Toast 말풍선**으로 자연스럽게 알려줍니다.

---

## 설치파일로 바로 설치 (Windows 64-bit)

[Releases](https://github.com/Simon-Choi-1028/antigravity-chan/releases) 페이지에서 **`AntigravityChanSetup.exe`** 를 받아 실행하세요 (관리자 권한 불필요 · Python 불필요).
- 기존 `v1.1.x`–`v1.3.0` 사용자는 트레이 메뉴 또는 **`앱 설정 · 정보` → `업데이트 확인`** 으로 `v1.4.0` 자동 업데이트가 가능합니다 (`AppId` · 설치 경로 · 실행 파일명 유지).
- `v1.4.0` 설치 시 Inno Setup `[InstallDelete]`가 이전 버전의 비(非)후부키 잔여 에셋·웹 렌더러(`_internal\models`, `models`, `_internal\app\web`, `app\web`, `custom_models`)를 자동으로 깨끗하게 정리합니다.
- 시작 메뉴 / 바탕화면에 **`알림 허브 열기`** 바로가기가 생성되며, 트레이 아이콘 좌클릭/더블클릭으로 언제든 열 수 있습니다.

---

## 주요 기능 (`v1.4.0`)

### 1. 범용 Windows 11 알림 허브
- **전체 앱 알림 분류**: 메신저·채팅(카카오톡, Discord, Slack, Teams, Telegram, LINE), 휴대폰과 연결, 메일·캘린더(Outlook, Gmail, Notion), 웹 브라우저(Chrome, Edge, 웨일, Firefox), 개발 도구·터미널, 미디어·게임(Steam, Xbox, Spotify, OBS), Windows 시스템, 기타 모든 앱 알림을 자동 분류합니다. (`Microsoft.Copilot` 프로모션 알림 제외)
- **방해 금지 · 집중 규칙**: 수동/시간제 방해 금지(`30분` / `1시간` / `2시간` / 해제할 때까지), 전체 화면(게임·영상·발표) 자동 방해 금지, 야간 방해 금지 시간대(`23:00~08:00` 등).
- **앱 · 키워드 필터**: 차단 앱/키워드는 기록과 팝업 모두 생략하며, 긴급 통과 키워드(`긴급`, `장애`, `배터리` 등)는 방해 금지 중에도 즉시 표시합니다.
- **알림 기록 (`history.json`)**: 최근 200건 저장, 검색·카테고리 필터, 놓친 알림 **`다시 표시`**, 원클릭 **`앱 차단`**.

### 2. 타이머 · 집중 세션 · 예약 알람
- **뽀모도로 집중 세션**: 집중/휴식 분 설정, 회차 카운터, 집중 중 자동 방해 금지 연동.
- **빠른 카운트다운 타이머**: `1분` / `5분` / `10분` / `30분` 프리셋 및 `15m`, `90s`, `1:30` 자유 형식 지원.
- **예약 알람 · 리마인더**: `HH:MM` 지정, `매일` / `평일` / `한 번만` 반복 지원.

### 3. CLI · 로컬 웹훅 · PC 상태 모니터
- **빠른 Pre-Qt CLI** (`Antigravity-chan.exe`):
  - 즉시 알림: `Antigravity-chan.exe --notify "작업이 끝났어요!" --app "스크립트"`
  - 명령 완료 감지: `Antigravity-chan.exe --run --label "빌드" -- npm run build` (성공/실패 자동 분류 & 종료 코드 그대로 반환)
  - 타이머 시작: `Antigravity-chan.exe --timer 10m --label "휴식"`
  - 방해 금지 제어: `Antigravity-chan.exe --dnd 30m` / `--dnd off` / `--dnd on`
- **로컬 웹훅 API**: `POST http://127.0.0.1:47821/api/webhook` (JSON / form-urlencoded / plain text / query string 지원, Origin 보안 검증).
- **PC 상태 모니터**: 배터리 부족 경고, 메모리(RAM)·디스크 여유 공간 경고(30분 쿨다운), 지정 프로세스(`blender.exe`, `ffmpeg.exe` 등) 종료 감지.
- **AI 코딩 에이전트 훅 (선택 사항)**: `자동화 · 시스템` 페이지에서 Antigravity / Claude Code / Codex 훅을 필요 시에만 연동할 수 있습니다.

### 4. Windows 11 네이티브 Fluent UI & 후부키 전용 Live2D (`v1.4.0` 개편)
- **Live2D 입 파츠 · 시선 · 립싱크 정밀 보정**: `texture_00.png`의 `ArtMeshMouthClose` 불투명 흰 타원 잔상과 `ArtMeshFace` 고스트 윤곽선을 정리하고, `model.focus()` 단위 원 고정 버그를 `focusController.focus()` 직접 제어로 교체했으며, 무음 구간에 `ParamMouthOpenY`/`ParamA`를 항상 `0`으로 고정해 입이 떠다니는 현상을 제거했습니다.
- **상황 · 시간대별 후부키 보이스 팩 42종**: `message`, `complete`, `timer`, `focus_start`, `info`, `greeting`, `question`, `panic`, `pet`, `tap` 카테고리와 길이 비례 가중치를 적용하고, 아침(`오하요` 05–12시)·낮(`콘니치와` 11–18시)·저녁/밤(`콘방키츠네` 18–05시)·취침(`오야스미` 22–05시) 시간대 필터링을 추가했습니다.
- **마스코트 크기 조절 (`60%~150%`)**: 제어판 슬라이더(`100%` 초기화 + 미리 보기) 및 트레이 **`마스코트 크기`** 서브메뉴로 크기를 조절하며, 배율에 맞춘 오버레이 창 크기와 고해상도 WebGL 슈퍼샘플링이 자동 적용됩니다.
- **Windows 디스플레이 번호별 모니터 선택**: Win32 `EnumDisplayMonitors`/`MONITORINFOEXW` 기반으로 Windows 설정과 동일한 **`디스플레이 1`**, **`디스플레이 2`**, …, **`모든 디스플레이`** 목록을 제공하며, 팝업 배치와 열린 창 상단 빼꼼 모두 선택한 모니터로 제한합니다.
- **순수 후부키 전용 구성**: 비(非)후부키 모델, 3D/VRM/MMD/Pixel/SD 렌더러 및 불필요한 벤더 라이브러리를 완전히 제거해 패키지를 경량화하고, 제어판과 로더가 오직 내장 후부키 Live2D 3종만 로드하도록 고정했습니다.
- **제어판 UI (`app/control_panel.py`)**: Win32 DWM 몰입형 다크 모드·둥근 모서리·Mica 힌트, Windows Light/Dark 테마 및 Accent 색상 실시간 동기화, `QPainter` 벡터 라인 아이콘, 애니메이션 토글 스위치, 220px 좌측 NavigationView + 6개 페이지(`알림 및 집중`, `알림 기록`, `타이머 · 집중 세션`, `자동화 · 시스템`, `마스코트 · 음성`, `앱 설정 · 정보`).
- **Fluent Toast 말풍선 (`app/web/index.html`)**: 3px 세로 액센트 바, 상단 소스/시각 헤더, 우상단 내장 닫기 버튼, 쿠로카미 다크 `#202020` 서피스.

---

## 기본 내장 모델 (후부키 Live2D 3종)

| ID | 이름 | 엔진 | 특징 | 보이스 프로필 |
| :--- | :--- | :--- | :--- | :---: |
| `fubuki-live2d` | 시라카미 후부키 (기본 백여우) | Live2D Cubism 4 | 여우귀 더블 트위치 · 목도리 물리 · 스카이 시안 액센트 | `shirakami` |
| `fubuki-glasses-live2d` | 시라카미 후부키 (만능 안경) | Live2D Cubism 4 | 0-lag 눈 위치 추적 안경 · 크림슨 레드 액센트 | `glasses` |
| `fubuki-kurokami-live2d` | 쿠로카미 후부키 (흑여우 얼터) | Live2D Cubism 4 | Win11 다크(`#202020`) 토스트 · 츤데레 `ParamPout` 쓰다듬기 | `kurokami` |

---

## 개발 환경에서 직접 실행 & 설치파일 빌드

```powershell
git clone https://github.com/Simon-Choi-1028/antigravity-chan.git
cd antigravity-chan

python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 알림 허브 열기
.venv\Scripts\python app\mascot_app.py --panel

# 테스트 헬퍼 CLI
.venv\Scripts\python tools\trigger_test.py --summary "빌드 완료!" --app "CI"
.venv\Scripts\python tools\trigger_test.py --timer 10m --title "휴식"
.venv\Scripts\python tools\trigger_test.py --dnd 30m

# 선택 사항: AI 에이전트 훅 등록 (Antigravity + Claude Code + Codex)
.venv\Scripts\python install_hook.py --all

# 단위 테스트 + 헤드리스 Chrome WebGL E2E 테스트
.venv\Scripts\python -m unittest discover -s tests -v

# Windows 설치파일(dist\AntigravityChanSetup.exe) 빌드
powershell -ExecutionPolicy Bypass -File installer\build_installer.ps1
```

> **라이선스 & 출처**:
> - Live2D 모델: [osh3772-star/Fubuki-live2d](https://github.com/osh3772-star/Fubuki-live2d) 팬메이드 모델 기반 (입 파츠 클린업 패치 포함)
> - 보이스 클립: [hanyuu233/fubuki-button](https://github.com/hanyuu233/fubuki-button) (`tools/fetch_fubuki_voices.py`로 수집 · 검증, 과격한 공포 스크림 클립 제외)

---

## 개발 인수인계 문서

사용자 요청 내역, 사고과정 요약 및 수행 결과는 [docs/DEVELOPMENT_NOTES.md](docs/DEVELOPMENT_NOTES.md)에 정리되어 있습니다.
