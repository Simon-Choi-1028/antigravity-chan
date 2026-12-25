# 안티그래비티-쨩 (Antigravity-chan) Desktop Mascot

Desktop Mate 스타일의 투명 오버레이 **멀티 캐릭터 · 멀티 스타일 데스크톱 마스코트**입니다.  
**전용 제어판 GUI**, **Windows 설치파일(`AntigravityChanSetup.exe`)**, **픽셀 단위 클릭 통과(`WS_EX_TRANSPARENT`)**, **전역 마우스 시선 트래킹 & 머리 쓰다듬기**, **전신/상반신 모드**, **RAM/GPU 메모리 프리로드**, 그리고 **Live2D · MMD(`.pmx`/`.pmd`/`.vmd`) · VRM · SD · 도트 · 극화체**를 모두 지원합니다.

---

## 설치파일로 바로 설치 (Windows 64-bit)

[Releases](https://github.com/Simon-Choi-1028/antigravity-chan/releases) 페이지에서 **`AntigravityChanSetup.exe`** 를 받아 실행하세요 (관리자 권한 불필요 · Python 불필요).
- 시작 메뉴 / 바탕화면에 **`안티그래비티-쨩 제어판`** 바로가기가 생성됩니다.
- 트레이 아이콘을 **좌클릭(또는 더블클릭)**하면 언제든 제어판 GUI가 열립니다.

---

## 기본 내장 모델 & 스타일 (11종)

| ID | 이름 | 스타일 | 엔진 | 전신 |
| :--- | :--- | :--- | :--- | :---: |
| `antigravity-live2d` | 안티그래비티-쨩 (Cosmic Star-Cat) | 2D Live2D | Cubism 4 `.moc3` + 물리 + 헤일로 | ✅ |
| `antigravity-sd` | 안티그래비티-쨩 (SD 파츠 리깅) | 2.2등신 SD | 8파츠 계층 본 리깅 + 헤일로 | - |
| `codex-live2d` | 코덱스-쨩 (GPT 백룡 아가씨) | 2D Live2D | Cubism 4 `.moc3` + 물리 + 백룡 뿔 | ✅ |
| `codex-sd` | 코덱스-쨩 (SD 파츠 리깅 · 백룡) | 2.2등신 SD | 네이티브 8파츠 계층 본 리깅 | - |
| `claude-live2d` | 클로드코드-쨩 (문학소녀 규수) | 2D Live2D | Cubism 4 `.moc3` + 물리 + 별꽃핀 | ✅ |
| `claude-sd` | 클로드코드-쨩 (SD 파츠 리깅 · 문학소녀) | 2.2등신 SD | 8파츠 계층 본 리깅 | - |
| `fubuki-live2d` | 시라카미 후부키 (홀로라이브) | 2D Live2D | 팬메이드 Cubism 4 `.moc3` + 귀 물리 | - |
| `hisui-tenya` | 히스이 텐야 (전신/상반신 파츠 리깅) | 2D 파츠 리깅 | 11파츠(용 꼬리·날개옷·땋은 머리·뿔) | ✅ |
| `antigravity-pixel` | 안티그래비티-쨩 (도트 A) | 16비트 아케이드 | `128×128` 정수 도트 그리드 + 픽셀 말풍선 | - |
| `antigravity-pixel-b` | 안티그래비티-쨩 (도트 B) | `dotpict!` 레트로 | `64×64` 청키 도트 그리드 + 픽셀 말풍선 | - |
| `antigravity-gekkiga` | 안티그래비티-쨩 (정통 극화체) | 흑백 만화 잉크 | `36×36` WebGL `SimpleMesh` + 먹물 헤일로 | - |

---

## 주요 기능

- **전용 제어판 GUI (`app/control_panel.py`)**: 캐릭터 카드 그리드, 상반신/전신 토글, 알림 소스별 ON/OFF, AI 에이전트 훅 원클릭 설치, 인터랙션 설정, Windows 자동 시작, 빠른 테스트 바.
- **픽셀 단위 클릭 통과 (`WS_EX_LAYERED | WS_EX_TRANSPARENT`)**: 투명 여백은 Windows 클릭을 100% 통과시키며 말풍선과 실제 캐릭터 픽셀만 클릭/드래그 가능. Python 페일세이프 타이머로 절대 화면에 굳지 않습니다.
- **전역 마우스 시선 트래킹 & 머리 쓰다듬기**: 클릭 통과 상태에서도 전역 커서를 25ms 단위로 추적해 눈/고개가 따라오고, 머리 위를 좌우로 문지르면 하트 이펙트와 기쁨 표정(꼬리 흔들기/눈웃음/볼터치/도트 하트/극화체 `ッ…!`)으로 반응합니다.
- **메모리 프리로드 & 더블 rAF 동기화**: 시작 시 정적 에셋 RAM 캐시 + WebGL GPU 텍스처 프리로드(`~1.7초`)로 팝업 시 뚝 끊김을 제거했습니다.
- **3자매 알림 라우팅**: Antigravity / Codex / Claude Code 완료 알림을 자동으로 구분해 각 에이전트 쨩으로 표시합니다. 메신저(카카오톡·Discord·Slack·Telegram)와 Windows 휴대폰과의 연결 알림도 개별 ON/OFF 가능합니다.

---

## 커스텀 모델 추가 (Live2D · MMD · VRM · 2D)

제어판 → **`📂 모델 폴더 열기`**에 원하는 모델 폴더를 넣고 **`🔄 모델 다시 스캔`**을 누르면 자동 인식됩니다.
- **Live2D**: `*.model3.json` 포함 폴더 전체 (`.moc3`, 텍스처, `physics3.json`)
- **MMD**: `*.pmx` 또는 `*.pmd` 포함 폴더 (선택적으로 같은 폴더에 `*.vmd` 모션을 넣으면 재생, 없으면 자동 호흡·눈깜빡임·립싱크·쓰다듬기 모션 적용!)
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

> **라이선스**: Live2D 기반 모델(`Mao`/`Rice`/`Hiyori`)은 [Live2D Free Material License](https://github.com/Live2D/CubismWebSamples)를 따릅니다. `fubuki-live2d`는 [osh3772-star/Fubuki-live2d](https://github.com/osh3772-star/Fubuki-live2d) 팬메이드 모델입니다.
