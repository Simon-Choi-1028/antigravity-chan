# 안티그래비티-쨩 (Antigravity-chan) Desktop Mascot

Desktop Mate 스타일의 투명 오버레이 **멀티 캐릭터 · 멀티 엔진 데스크톱 마스코트**입니다.  
**전용 제어판 GUI**, **Windows 설치파일(`AntigravityChanSetup.exe`)**, **픽셀 단위 클릭 통과(`WS_EX_TRANSPARENT`)**, **전역 마우스 시선 트래킹 & 머리 쓰다듬기**, **카툰 셰이딩 3D 작업표시줄 산책**, **2D 손만 빼꼼 / 창 상단 빼꼼 / 잡아당기기**, **Live2D & MMD(`.pmx`/`.pmd`/`.vmd`) & VRM 호환**을 지원합니다.

---

## 설치파일로 바로 설치 (Windows 64-bit)

[Releases](https://github.com/Simon-Choi-1028/antigravity-chan/releases) 페이지에서 **`AntigravityChanSetup.exe`** 를 받아 실행하세요 (관리자 권한 불필요 · Python 불필요).
- 시작 메뉴 / 바탕화면에 **`안티그래비티-쨩 제어판`** 바로가기가 생성됩니다.
- 트레이 아이콘을 **좌클릭(또는 더블클릭)**하면 언제든 제어판 GUI가 열립니다.

---

## 기본 내장 모델 (13종)

걷기(산책)는 **카툰 렌더링 3D 모델 3종 전용**으로 자연스러운 3/4 측면 보행 모션과 외곽선·발밑 그림자를 적용했고, 2D 리깅/Live2D 모델은 **손만 빼꼼 · 상반신 내밀기 · 창 상단 빼꼼 · 베젤 빼꼼**으로 동작합니다.

| ID | 이름 | 엔진 | 특징 | 산책 |
| :--- | :--- | :--- | :--- | :---: |
| `antigravity-3d` | 안티그래비티-쨩 (3D 카툰 · 산책) | 3D 카툰 (`.glb`) | 셀 셰이딩 · 외곽선 · 3D 프리즘 헤일로 · 호버 정지 | ✅ |
| `codex-3d` | 코덱스-쨩 (3D 카툰 · 산책) | 3D 카툰 (`.glb`) | 백룡 뿔 · 꼬리 · 셀 셰이딩 · 외곽선 · 호버 정지 | ✅ |
| `claude-3d` | 클로드코드-쨩 (3D 카툰 · 산책) | 3D 카툰 (`.glb`) | 테라코타 웨이브 헤어 · 셀 셰이딩 · 외곽선 · 호버 정지 | ✅ |
| `antigravity-a` | 안티그래비티-쨩 (아스트랄 제로-G 아이돌) | 2D 리깅 | 분리형 헤일로 · 2관절 팔 · 아이 리깅 · 손만 빼꼼 | - |
| `antigravity-b` | 안티그래비티-쨩 (스타라이트 리서치 메이드) | 2D 리깅 | 분리형 헤일로 · 트윈테일 · 손만 빼꼼 | - |
| `codex-a` | 코덱스-쨩 (백룡 아키텍트 규수) | 2D 리깅 | 백룡 뿔 · 꼬리 물리 · 손만 빼꼼 | - |
| `codex-b` | 코덱스-쨩 (에메랄드 사이버 코더) | 2D 리깅 | 포니테일 · 테크웨어 · 손만 빼꼼 | - |
| `claude-a` | 클로드코드-쨩 (테라코타 문학소녀) | 2D 리깅 | 꽃핀 · 케이프 조끼 · 손만 빼꼼 | - |
| `claude-b` | 클로드코드-쨩 (아틀리에 엔지니어) | 2D 리깅 | 라운드 금테 안경 · 땋은 머리 · 손만 빼꼼 | - |
| `hisui-tenya` | 히스이 텐야 (2관절 · 아이 리깅) | 2D 리깅 | 용 꼬리 · 날개옷 · 아이 리깅 · 손만 빼꼼 | - |
| `fubuki-live2d` | 시라카미 후부키 (Live2D · 기본 백여우) | Live2D (`.moc3`) | 공식 상반신 리깅 · 귀 물리 · 비율 맞춤 손 빼꼼 | - |
| `fubuki-glasses-live2d` | 시라카미 후부키 (Live2D · 만능 안경 👓) | Live2D (`.moc3`) | 눈 위치 추적 안경 · 귀 물리 · 비율 맞춤 손 빼꼼 | - |
| `fubuki-kurokami-live2d` | 쿠로카미 후부키 (Live2D · 흑여우 얼터 🖤) | Live2D (`.moc3`) | 흑여우 얼터 텍스처 · 귀 물리 · 비율 맞춤 손 빼꼼 | - |

---

## 주요 기능

- **3D 카툰 산책 (`app/web/toon3d.js`)**: `MeshToonMaterial` + 따뜻한 2단 셀 램프 + 스킨드 역-껍질 외곽선 + 발밑 접촉 그림자. 이동 방향(`±70°` 3/4 측면)으로 자연스럽게 걷고, 마우스를 올리거나 쓰다듬으면 걸음을 멈추고 정면으로 돌아보며 하트 이펙트로 반응합니다.
- **2D 데스크톱 펫 연출 (`app/web/sd_rig.js`, `app/web/live2d_ctrl.js`)**:
  - **손만 빼꼼**: 작업표시줄 / 열려있는 앱 창 상단 / 좌·우·상단 베젤을 모에 스타일 손으로 잡고 빼꼼(열려있는 창을 이동시키면 마스코트가 실시간으로 따라갑니다).
  - **작업표시줄 짚고 상반신 내밀기**: 손만 빼꼼에서 부드럽게 올라오며 실제 팔을 자연스럽게 흔듭니다.
  - **잡아당기기(Pull-Out Drag)**: 모서리/창 위에서 마우스로 잡아당기면 모니터 영역 안에서 잘림 없이 전신으로 풀려납니다.
- **전용 제어판 GUI (`app/control_panel.py`)**: 캐릭터 카드 그리드(투명 썸네일 & 실제 3D 카툰 썸네일), 상반신/전신 토글, 알림 소스별 ON/OFF, AI 에이전트 훅 원클릭 설치, 인터랙션 설정, Windows 자동 시작, 빠른 테스트 바.
- **픽셀 단위 클릭 통과 (`WS_EX_LAYERED | WS_EX_TRANSPARENT`)**: 투명 여백은 Windows 클릭을 100% 통과시키며 말풍선과 실제 캐릭터 픽셀만 클릭/드래그 가능합니다.
- **전역 마우스 시선 트래킹 & 머리 쓰다듬기**: 120 FPS 스프링 물리로 눈/고개가 전역 커서를 따라가고, 머리 위를 문지르면 하트·눈웃음·볼터치로 반응합니다.
- **에이전트별 알림 라우팅**: Antigravity / Codex / Claude Code 완료 알림을 구분해 각 에이전트 쨩이 등장하며, 메신저(카카오톡·Discord·Slack·Telegram)와 Windows 휴대폰과의 연결 알림도 개별 ON/OFF 가능합니다.

---

## 커스텀 모델 추가 (Live2D · MMD · VRM · 2D)

제어판 → **`📂 모델 폴더 열기`**에 원하는 모델 폴더를 넣고 **`🔄 모델 다시 스캔`**을 누르면 자동 인식됩니다.
- **Live2D**: `*.model3.json` 포함 폴더 전체 (`.moc3`, 텍스처, `physics3.json`)
- **MMD**: `*.pmx` 또는 `*.pmd` 포함 폴더 (선택적으로 같은 폴더에 `*.vmd` 모션 포함 가능)
- **VRM / GLB**: `*.vrm`, `*.glb`, `*.gltf`
- **2D PNG**: `happy.png`, `explain.png`, `panic.png`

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

# Windows 설치파일(dist\AntigravityChanSetup.exe) 빌드
powershell -ExecutionPolicy Bypass -File installer\build_installer.ps1
```

> **라이선스**: `fubuki-live2d` 계열은 [osh3772-star/Fubuki-live2d](https://github.com/osh3772-star/Fubuki-live2d) 팬메이드 모델을 기반으로 합니다.

---

## 개발 인수인계 문서

다른 기기에서 개발을 이어갈 때의 핵심 설계 판단, 모듈 구조, 환경 세팅 및 확장 포인트는 [docs/DEVELOPMENT_NOTES.md](docs/DEVELOPMENT_NOTES.md)에 정리되어 있습니다.
