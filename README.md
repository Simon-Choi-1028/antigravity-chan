# 안티그래비티-쨩 (Antigravity-chan) Desktop Mascot

Desktop Mate 스타일의 투명 오버레이 데스크톱 마스코트 앱입니다.  
평소에는 Windows 시스템 트레이에 조용히 숨어 있다가, **Antigravity 작업이 완료되면** 모니터 무작위 지점/가장자리에서 다양한 스타일과 모션으로 뿅 등장해 말풍선으로 작업 완료 내용을 설명하고 자동 퇴장합니다(무음).

---

## 미리보기

| 2D 애니 (`anime-2d`) | 16-bit 픽셀아트 (`pixel-retro`) | 극화체 배틀만화 (`gekkiga-manga`) |
| :---: | :---: | :---: |
| ![2D Anime](models/anime-2d/happy.png) | ![Pixel Art](models/pixel-retro/happy.png) | ![Gekkiga Manga](models/gekkiga-manga/happy.png) |

> 3D 리깅 모델 2종(`models/chibi-3d/model.glb`, `models/cyber-3d/model.glb`)도 레포지토리에 함께 포함되어 있으며, 앱 내장 Three.js WebGL 렌더러로 실시간 애니메이션됩니다.

---

## 기본 내장 모델 & 스타일 (5종)

| ID | 이름 | 스타일 | 특징 |
| :--- | :--- | :--- | :--- |
| `anime-2d` | 안티그래비티-쨩 (2D 애니) | 2D 일러스트 | 표정 3종(`happy`, `explain`, `panic`) + 반중력 둥둥/점프/스핀 모션 |
| `chibi-3d` | 안티그래비티-쨩 (3D 치비) | 3D 리깅 GLB | **Blender 5.1** 리깅 + 스켈레톤 애니메이션 6종 실시간 렌더링 (Three.js) |
| `cyber-3d` | 사이버 안티그래비티-쨩 (3D 메카) | 3D 리깅 GLB | LED 바이저·궤도 링·홀로그램 날개 + SCI-FI HUD 말풍선 |
| `pixel-retro` | 도트 안티그래비티-쨩 (픽셀아트) | 16-bit 픽셀 | `image-rendering: pixelated` + JRPG 도트 대화창 + 8비트 홉 모션 |
| `gekkiga-manga` | 극화체 안티그래비티-쨩 (배틀만화) | 극화체 만화 | 집중선 SVG + `두둥!!` / `ゴゴゴ` 효과음 텍스트 + 슬램 등장 연출 |

---

## 등장 모션 (8종)

1. `edge_peek_left` — 모니터 왼쪽 가장자리에서 빼꼼 등장
2. `edge_peek_right` — 모니터 오른쪽 가장자리에서 빼꼼 등장
3. `edge_peek_bottom` — 작업표시줄 아래에서 뿅 점프 등장
4. `edge_peek_top` — 화면 상단에서 반중력 거꾸로 매달려 등장
5. `zero_g_portal` — 모니터 무작위 좌표에서 반중력 워프 포털 등장
6. `parachute_float` — 좌우로 둥실둥실 낙하산 착지
7. `spiral_warp` — 360° 회전 스파이럴 워프 등장
8. `dramatic_slam` — 극화체 집중선과 함께 화면 줌인 슬램 등장

- **캐릭터 클릭**: 3D는 스켈레톤 모션(`IdleFloat`, `WaveHello`, `HappyJump`, `ExplainPoint`, `VictorySpin`, `PanicShake`) 순환, 2D는 표정 전환 + 스핀 리액션
- **말풍선 `↻` 버튼 / 스타일 배지 클릭**: 같은 완료 내용으로 다음 스타일 바로 전환
- **말풍선 마우스 호버**: 자동 퇴장 타이머 일시정지 / **드래그**: 위치 이동

---

## 설치 및 실행 (Windows)

```powershell
git clone https://github.com/Simon-Choi-1028/antigravity-chan.git
cd antigravity-chan

# 1. 가상환경 생성 및 패키지 설치
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 2. Antigravity 글로벌 Stop 훅 자동 등록 (~/.gemini/config/hooks.json)
.venv\Scripts\python install_hook.py

# 3. 마스코트 실행 (콘솔 창 없이 백그라운드 + 인사 등장)
wscript start_antigravity_chan.vbs
```

> **자동 실행**: `install_hook.py`로 `Stop` 훅을 등록해 두면, 트레이 앱이 꺼져 있더라도 Antigravity 작업이 완료되면 자동으로 백그라운드 실행되어 등장합니다.

---

## 테스트 방법

### 1) 5종 스타일 연속 쇼케이스
```powershell
.venv\Scripts\python tools\trigger_test.py --showcase
```

### 2) 특정 스타일 / 모션으로 직접 호출
```powershell
.venv\Scripts\python tools\trigger_test.py --model gekkiga-manga --motion dramatic_slam --summary "빌드가 0 에러로 완료됐다!!"
```

---

## NIBKUNA 영상 방식(Pixal3D + Blender)으로 새 3D 모델 추가하기

Pixal3D(`TencentARC/Pixal3D`), BOOTH, VRoid, Meshy, Tripo 등으로 만든 원본 3D 메쉬(`.glb`, `.obj`, `.fbx`)가 있다면, 내장 **Blender 5.1 자동 정리·리깅·애니메이션 파이프라인**으로 한 번에 안티그래비티-쨩 모델로 변환할 수 있습니다:

```powershell
blender --background `
  --python tools\blender_rig_pipeline.py -- `
  --input path\to\pixal3d_raw.glb `
  --output models\my-new-3d\model.glb
```

그다음 트레이 메뉴에서 **`🔄 커스텀 모델 다시 스캔`** 을 누르면 새 3D 모델이 자동으로 목록에 추가됩니다.  
(2D PNG 폴더도 `models/<새폴더>/happy.png` 형태로 넣으면 자동 인식됩니다.)

---

## 프로젝트 구조

```text
antigravity-chan/
├── app/
│   ├── mascot_app.py           # PySide6 투명 오버레이 + 시스템 트레이 + 로컬 HTTP API
│   └── web/
│       ├── index.html          # Three.js 3D 렌더러 + CSS 8종 등장 모션 + 4종 말풍선 테마
│       └── vendor/             # 오프라인 Three.js / GLTFLoader 번들
├── assets/raw/                 # 크로마키 처리 전 원본 캐릭터 일러스트
├── models/
│   ├── registry.json           # 내장 5종 모델/대사 메타데이터
│   ├── anime-2d/               # 2D 애니 스프라이트 (happy, explain, panic)
│   ├── chibi-3d/model.glb      # Blender 5.1 리깅·6모션 3D 치비 모델
│   ├── cyber-3d/model.glb      # Blender 5.1 리깅·6모션 3D 사이버 메카 모델
│   ├── pixel-retro/            # 16-bit 픽셀아트 스프라이트
│   └── gekkiga-manga/          # 극화체 배틀만화 스프라이트
├── hooks/
│   └── antigravity_stop_hook.py # Antigravity Stop 훅 연동 스크립트
├── tools/
│   ├── process_sprites.py      # 크로마키 배경 제거 및 스프라이트 후처리
│   ├── build_chibi_3d.py       # chibi-3d Blender 생성 스크립트
│   ├── build_cyber_3d.py       # cyber-3d Blender 생성 스크립트
│   ├── blender_rig_pipeline.py # 외부 3D 메쉬 자동 정리·리깅·모션 베이킹
│   └── trigger_test.py         # 수동 호출 & 5종 쇼케이스 CLI
├── install_hook.py             # 1-클릭 글로벌 Stop 훅 등록기
├── requirements.txt            # Python 의존성
└── start_antigravity_chan.vbs  # 무음/무콘솔 백그라운드 실행기
```
