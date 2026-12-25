# 안티그래비티-쨩 (Antigravity-chan) Desktop Mascot

Desktop Mate 스타일의 투명 오버레이 데스크톱 마스코트 앱입니다.  
평소에는 Windows 시스템 트레이에 조용히 숨어 있다가, **Antigravity 작업이 완료되면** 화면 가운데에 둥둥 뜨지 않고 **작업표시줄·화면 양쪽 끝·모서리**에서 빼꼼 튀어나와 말풍선으로 완료 내용을 설명하고 원래 있던 가장자리로 쏙 들어갑니다(무음).

---

## 미리보기

| 2D 일러스트 (`anime-2d`) | 16-bit 픽셀 (`pixel-retro`) | 극화체 배틀만화 (`gekkiga-manga`) |
| :---: | :---: | :---: |
| ![2D Anime](models/anime-2d/happy.png) | ![Pixel Art](models/pixel-retro/happy.png) | ![Gekkiga Manga](models/gekkiga-manga/happy.png) |

> **18관절 2D/픽셀 스켈레톤 리깅(`anime-rig2d`, `pixel-rig2d`)**과 **Blender 5.1 3D 리깅 모델 2종(`chibi-3d`, `cyber-3d`)**도 기본 포함되어 실시간 애니메이션됩니다.

---

## 기본 내장 모델 & 스타일 (7종)

| ID | 이름 | 스타일 | 특징 |
| :--- | :--- | :--- | :--- |
| `anime-rig2d` | 안티그래비티-쨩 (2D 관절 리깅) | 18관절 2D SVG | **머리·눈(깜빡임/시선 추적)·입(립싱크)·어깨·팔꿈치·손·다리·머리카락·아호게·헤일로·스커트** 분리 리깅 + 2차 스프링 물리 |
| `pixel-rig2d` | 도트 안티그래비티-쨩 (픽셀 관절 리깅) | 18관절 픽셀 SVG | 동일한 18관절 + 스프링 물리 엔진을 16-bit 도트 그래픽(`crispEdges`)으로 구동 |
| `anime-2d` | 안티그래비티-쨩 (2D 일러스트) | 2D 일러스트 | 표정 3종(`happy`, `explain`, `panic`) 스프라이트 + 글래스모피즘 말풍선 |
| `chibi-3d` | 안티그래비티-쨩 (3D 치비) | 3D 리깅 GLB | **Blender 5.1** 리깅 + 오버래핑 액션 적용 8종 애니메이션 클립 (Three.js) |
| `cyber-3d` | 사이버 안티그래비티-쨩 (3D 메카) | 3D 리깅 GLB | LED 바이저·궤도 링·홀로그램 날개 + 8종 모션 + SCI-FI HUD 말풍선 |
| `pixel-retro` | 도트 안티그래비티-쨩 (픽셀 일러스트) | 16-bit 픽셀 | `image-rendering: pixelated` + JRPG 도트 대화창 |
| `gekkiga-manga` | 극화체 안티그래비티-쨩 (배틀만화) | 극화체 만화 | 회전 집중선 SVG + `두둥!!` / `ゴゴゴ` 효과음 텍스트 + 모서리 슬램 연출 |

---

## 2D 관절 리깅 & 애니메이션 원칙 (`app/web/rig2d.js`)

단순한 이미지 흔들기가 아니라, 고전 애니메이션(Disney 12 Principles)과 Spine/Live2D 리깅 원리를 그대로 코드로 구현했습니다:

- **18관절 FK 본 계층**: `Root -> Torso -> Shoulder -> Forearm -> Hand + Ring`, `Neck -> Head -> Hair/Ahoge/Halo`, `Hip -> Leg -> Shin`
- **예비 동작(Anticipation) → 액션 → 오버슈트(Overshoot) → 정착(Settle)**: 작업표시줄을 잡고 올라올 때 눈만 빼꼼 내밀고 좌우를 살핀 뒤, 살짝 웅크렸다가(`anticipation`) 쭉 늘어나며(`stretch`) 올라와 탄성 있게 착지(`squash settle`)합니다.
- **부피 보존 스쿼시 & 스트레치**: `scaleX = 1 / sqrt(scaleY)`
- **오버래핑 액션(Overlapping Action)**: 몸통 → 어깨 → 팔꿈치 → 손목 → 머리카락 순으로 2~4프레임 위상 지연
- **2차 스프링-댐퍼 물리(`Spring1D`)**: 속도·관성을 계산해 헤일로, 아호게, 뒷머리, 옆머리, 치마, 손목 링이 자연스럽게 따라 움직입니다.
- **생동감 디테일**: 2.4~4.8초 주기 랜덤 눈 깜빡임(더블 블링크 포함), 마우스 커서 시선 추적, 말풍선 타이핑과 연동된 실시간 립싱크

---

## 가장자리 · 모서리 · 작업표시줄 등장 모션 (8종)

모든 등장은 **화면 베젤/모서리/작업표시줄에 밀착(0px 패딩)**해 튀어나오며, 퇴장할 때도 **원래 나왔던 방향**으로 쏙 숨습니다.

1. `taskbar_climb` — **작업표시줄 잡고 올라오기** (빼꼼 → 웅크림 → 쭉 올라와 착지)
2. `taskbar_pop` — 작업표시줄 아래서 뿅 점프
3. `edge_peek_left` — 왼쪽 화면 끝에서 빼꼼 + 손 흔들기
4. `edge_peek_right` — 오른쪽 화면 끝에서 빼꼼 + 손 흔들기
5. `corner_bottom_right` — 오른쪽 아래 모서리 빼꼼
6. `corner_bottom_left` — 왼쪽 아래 모서리 빼꼼
7. `edge_hang_top` — 화면 상단에서 반중력 거꾸로 매달려 빼꼼 (중력 반전 헤어!)
8. `corner_dramatic_slam` — 모서리 극화체 두둥!! 난입

- **캐릭터 클릭**: 2D 리깅/3D 모델의 관절 모션 클립 순환, 정적 2D는 표정 전환 + 스핀 리액션
- **말풍선 `↻` 버튼 / 스타일 배지 클릭**: 같은 완료 내용으로 다음 스타일 즉시 전환
- **말풍선 마우스 호버**: 자동 퇴장 일시정지 / **드래그**: 위치 이동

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

---

## 테스트 방법

```powershell
# 5종 대표 스타일 & 모서리/작업표시줄 쇼케이스
.venv\Scripts\python tools\trigger_test.py --showcase

# 특정 모델 / 모션 지정
.venv\Scripts\python tools\trigger_test.py --model anime-rig2d --motion taskbar_climb --summary "작업표시줄 잡고 뿅 올라왔어요!"
```

---

## NIBKUNA 영상 방식(Pixal3D + Blender)으로 새 3D 모델 추가하기

```powershell
blender --background `
  --python tools\blender_rig_pipeline.py -- `
  --input path\to\pixal3d_raw.glb `
  --output models\my-new-3d\model.glb
```

그다음 트레이 메뉴에서 **`🔄 커스텀 모델 다시 스캔`** 을 누르면 새 3D 모델이 자동 추가됩니다.
