# 개발 인수인계 및 설계 요약 (Development Notes)

다른 기기에서 프로젝트를 이어서 개발할 때 참고할 수 있도록 핵심 설계 판단과 코드 구조를 요약한 문서입니다.

## 1. 핵심 설계 판단 요약

투명 데스크톱 오버레이 위에서 2D·Live2D·3D 캐릭터를 동시에 구동하기 위해 `PySide6` + `QtWebEngine`(120 FPS WebGL)과 Win32 `WS_EX_LAYERED | WS_EX_TRANSPARENT` 히트맵 폴링 구조를 채택했습니다. 정면 2D 일러스트와 3D 모델의 표현 특성을 분리하여, 보행(작업표시줄 산책)은 셀 셰이딩·외곽선이 적용된 3D 모델(`Toon3DController`) 전용으로 제한하고 2D·Live2D 모델은 작업표시줄·창 상단·모니터 베젤을 잡고 빼꼼하는 연출에 집중하도록 구성했습니다. 배포 환경에서는 Python 의존성 없이 바로 실행되도록 `PyInstaller` 번들과 `Inno Setup` 설치파일(`AntigravityChanSetup.exe`)로 패키징했습니다.

## 2. 디렉터리 및 모듈 구조

- `app/mascot_app.py`: 시스템 트레이 데몬, 로컬 HTTP 브리지(`127.0.0.1:47821`), Win32 픽셀 클릭 통과 제어, 열려있는 창 상단(`DwmGetWindowAttribute`) 추적, 알림 소스 라우팅.
- `app/control_panel.py`: 캐릭터 카드 그리드, 상반신/전신 모드, 알림 소스 ON/OFF, 인터랙션 설정 및 빠른 테스트 GUI.
- `app/notification_watcher.py`: Windows 토스트 알림(메신저·휴대폰과 연결·AI 에이전트) 감지 워처.
- `app/web/index.html`: 투명 스테이지 레이아웃, 말풍선 위치/타이핑, 전역 마우스 시선 및 쓰다듬기 입력 라우팅, `32×32` 알파 히트맵 생성.
- `app/web/toon3d.js`: Three.js 기반 카툰 3D 보행 컨트롤러 (`MeshToonMaterial` 2단 셀 램프, 스킨드 역-껍질 외곽선, 발밑 그림자, 호버 정지 및 정면 회전).
- `app/web/sd_rig.js`: PixiJS 계층 본 기반 2D 파츠 리깅 컨트롤러 (층별 눈동자 시선, 눈깜빡임/눈웃음, 립싱크, 베젤/창 상단 마스크 및 손 빼꼼).
- `app/web/live2d_ctrl.js`: Cubism 4 `.moc3` Live2D 컨트롤러 (눈 거리 비례 손 빼꼼 배치, 눈 추적 안경 오버레이, 물리 연산).
- `app/web/vrm3d.js` / `app/web/mmd3d.js`: 커스텀 `.vrm` 및 `.pmx`/`.pmd`(선택 `.vmd`) 로더.
- `models/registry.json`: 내장 13종 모델 메타데이터 정의 (`toon3d` 3종, `sd` 7종, `live2d` 3종).
- `hooks/` & `install_hook.py`: Antigravity · Claude Code · Codex 작업 완료 훅 스크립트 및 자동 등록기.
- `tools/`: 캐릭터 파츠 분리, 원화 손 매팅(`build_painted_grip_hands.py`), 3D 꼬리 웨이트 보정(`fix_codex_3d_tail.py`), 카드 썸네일 생성(`build_all_card_thumbs.py`) 파이프라인.
- `installer/`: `antigravity_chan.spec`(`PyInstaller`) 및 `AntigravityChan.iss`(`Inno Setup`), 원클릭 빌드 스크립트 `build_installer.ps1`.

## 3. 새 기기에서 개발 환경 세팅 및 빌드

```powershell
git clone https://github.com/Simon-Choi-1028/antigravity-chan.git
cd antigravity-chan

python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 데몬 + 제어판 실행
.venv\Scripts\python app\mascot_app.py --panel

# 설치파일(dist\AntigravityChanSetup.exe) 재빌드 (Inno Setup 6 필요)
powershell -ExecutionPolicy Bypass -File installer\build_installer.ps1
```

## 4. 향후 확장 포인트

- **3D 카툰 모델 추가**: `models/<id>/walk.glb`(Mixamo 호환 biped 클립)와 `rig.glb`, `thumb.png`를 추가하고 `models/registry.json`에 `"kind": "toon3d", "canWalk": true` 항목을 등록하면 즉시 산책 풀에 합류합니다.
- **2D / Live2D 모델 추가**: `models/`(또는 설치 버전의 `%LOCALAPPDATA%\Antigravity-chan\custom_models\`) 아래에 폴더를 넣고 제어판의 `모델 다시 스캔`을 누르면 자동 등록됩니다.
