# AI 2D · 3D 캐릭터 제작 및 QA 워크플로 가이드

> 참조 영상: [AI로 라투디, 3D 버추얼 만들기 (`aO9qW92jl0I`)](https://www.youtube.com/watch?v=aO9qW92jl0I)의 제작 노하우를 `antigravity-chan`의 2D/3D 런타임 및 파이프라인에 통합한 실전 가이드입니다.

---

## 1. 핵심 설계 원칙 (영상 10개 챕터 요약 → 코드 매핑)

| 영역 | 문제 / 실패 원인 | `antigravity-chan` 적용 해법 | 관련 파일 |
|---|---|---|---|
| **3D 표정 · 불쾌한 골짜기 (Ch 2/5/6)** | Meshy 등 AI 생성 GLB는 모프 타깃(블렌드셰이프)이 `0`개라 눈을 깜빡이지 않고 멍하게 정면만 응시함 | 정지 포즈(bind-pose) 3D 셰이더로 자연스러운 눈 깜빡임, `^ ^` 눈웃음 + 볼 홍조, 한국어/영어 모음별 입모양(`A/I/U/E/O`) 구현 + 모프 타깃이 있는 모델은 자동 연동 | `app/web/toon3d.js`, `models/registry.json` |
| **3D 헤어 셰이딩 & 클레이 검수 (Ch 5/6)** | 텍스처에 가려져 뭉개진 머리카락·실루엣 결함을 놓치기 쉬움 | 밝은 2단 애니 셀 셰이딩 + 회색 무광 **클레이 미리보기(`setClayMode(true)`)** 및 6면 턴어라운드 시트 자동 생성 | `app/web/toon3d.js`, `tools/qa_6view_ab.py` |
| **2D/SD 리깅 · 시차 & 머리카락 (Ch 4)** | 고개를 돌릴 때 얼굴이 가면처럼 평면 미끄러짐, 머리카락이 딱딱한 판처럼 회전하다 각도 제한에서 툭 끊김 | 전/중/후 레이어 깊이 시차(`backBone` ↔ `headStack` ↔ `sideLBone/RBone`), `Math.tanh` 부드러운 포화, `SimpleMesh` 곡면 굽힘(`deformHairRibbon`) | `app/web/sd_rig.js` |
| **3D 관절 리깅 · 쇄골/보정 (Ch 7)** | 팔을 들 때 어깨가 탈골되거나 겨드랑이·무릎이 찌그러짐 | 런타임 `LeftShoulder`/`RightShoulder` 쇄골 연동 리프트 + Blender `Shoulder.L/R`·`ForearmTwist`·각도 연동 교정 셰이프키(`Corr_ShoulderUp`, `Corr_KneeBend`) | `app/web/toon3d.js`, `tools/blender_rig_pipeline.py` |
| **춤 스트레스 테스트 · 접지 · 떨림 제거 (Ch 8)** | 걷기만 보면 어깨/무릎/발 붕뜸 결함을 놓침, 미세 트래킹 노이즈로 떨림 발생 | `dance` 전신 관절 스트레스 포즈 + 실시간 발바닥 바닥 접지 보정(`y = 0`) + **One-Euro 적응형 저역통과 필터** + 관절 궤적/발 붕뜸 감사 | `app/web/toon3d.js`, `app/web/facial_filter.js`, `tools/qa_6view_ab.py` |
| **한국어/영어 모음 립싱크 & 노이즈 게이트 (Ch 9)** | 단순 사인파 입 뻐끔거림, 고개 숙임 시 눈 깜빡임 오인식, 키보드 타건음에 입 열림 | 한글 중성(`0xAC00..0xD7A3`) 및 영어 모음 → `aa/ih/ou/ee/oh` 5모음 비젬 매핑 + `DualConditionBlinkGate` + `VoiceNoiseGate` | `app/web/facial_filter.js`, `app/web/index.html`, `live2d_ctrl.js`, `vrm3d.js`, `sd_rig.js` |
| **블라인드 A/B 비교 & 백업 안전장치 (Ch 6/10)** | 파일명/버전 편향 때문에 개선 여부를 착각하고 원본을 덮어써 유실 | `Candidate A / B` 랜덤 블라인드 비교 시트 + 별도 `answer_key.json`, 덮어쓰기 전 타임스탬프 `.bak` 자동 백업 | `tools/qa_6view_ab.py`, `tools/generate_3d_character.py` |

---

## 2. AI 3D 캐릭터 생성 · 리깅 · 애니메이션 CLI (Meshy & Tripo3D)

정면/좌/후/우 3~4면 참조 시트를 준비한 뒤, Meshy 또는 Tripo3D API로 모델 생성 → 자동 리깅 → `walk`/`dance` 클립까지 한 번에 추출합니다. 기존 `.glb`가 있으면 덮어쓰기 전에 자동으로 `backups/*.bak`에 백업합니다.

```bash
# 1) 드라이런(API 키 없이 요청 엔드포인트/페이로드 검증)
python tools/generate_3d_character.py \
  --provider meshy \
  --images front.png left.png back.png \
  --out-dir models/antigravity-3d \
  --animations walk,dance \
  --dry-run

# 2) Meshy 멀티뷰 생성 -> 자동 리깅 -> walk + dance GLB 추출 (MESHY_API_KEY 필요)
python tools/generate_3d_character.py \
  --provider meshy \
  --images front.png left.png back.png \
  --out-dir models/antigravity-3d \
  --animations walk,dance

# 3) Tripo3D 멀티뷰 생성 -> 자동 리깅 -> walk GLB 추출 (TRIPO_API_KEY 필요)
python tools/generate_3d_character.py \
  --provider tripo \
  --images front.png left.png back.png right.png \
  --out-dir models/codex-3d \
  --animations walk
```

> **팁 (Ch 3/5)**: 애니풍 셀 셰이딩을 쓸 때는 기본적으로 `--pbr`를 끈 상태(플랫 알베도)가 깔끔하며, Meshy/Tripo 생성 시 정면+측면+후면 **멀티뷰**를 주면 뒷머리·어깨 실루엣 붕괴를 크게 줄일 수 있습니다.

---

## 3. Blender 오프라인 리깅 + 교정 셰이프키 (선택)

AI가 생성한 원본 메시를 로컬 Blender 5.1에서 직접 정리·리깅하고 싶을 때 사용합니다. 쇄골(`Shoulder.L/R`), 전완 트위스트(`ForearmTwist.L/R`), 무릎·발 관절, 그리고 각도 연동 교정 셰이프키(`Corr_ShoulderUp.L/R`, `Corr_KneeBend.L/R`)와 `DanceStressTest` 클립을 자동으로 베이크합니다.

```bash
"C:/Program Files/Blender Foundation/Blender 5.1/blender.exe" --background \
  --python tools/blender_rig_pipeline.py -- \
  --input path/to/raw_mesh.glb \
  --output models/custom-3d/model.glb
```

---

## 4. 6면 클레이/텍스처 검수 · 관절 텔레메트리 · 블라인드 A/B QA

모델을 수정하거나 새로 뽑은 뒤에는 **반드시 클레이 6면 + 표정 스트립 + 춤 관절 텔레메트리**로 검증합니다.

```bash
# 1) 6면 클레이/텍스처 턴어라운드 + 표정 6종 + 춤 포즈 + 관절/발접지 텔레메트리 생성
python tools/qa_6view_ab.py --model antigravity-3d --out-dir /tmp/qa_ag3d

# 2) 이전 버전 vs 새 버전 블라인드 A/B 비교 시트 생성 (정답은 answer_key.json에 분리 저장)
python tools/qa_6view_ab.py \
  --blind-ab /tmp/qa_old/antigravity-3d_turnaround_clay.png /tmp/qa_new/antigravity-3d_turnaround_clay.png \
  --out-dir /tmp/qa_ab
```

### QA 체크리스트
1. **클레이 6면 (`*_turnaround_clay.png`)**: 앞/좌우 45°/좌우 90°/후면에서 머리카락 뭉개짐, 어깨 두께, 치마/옷자락 관통 여부 확인.
2. **표정 스트립 (`*_expressions.png`)**: `Normal / Blink / Smile+Blush / Vowel AA / Vowel OU / Panic`에서 눈꺼풀·웃음선·볼 홍조·입모양이 모델 얼굴 좌표(`models/registry.json -> faceRig`)에 정확히 정렬되는지 확인.
3. **춤 스트레스 테스트 (`*_dance.png`, `*_telemetry.json`)**: `maxFootFloatY`가 바닥(`0`) 근처에 유지되는지, `clavicleLRange`/`clavicleRRange`가 팔 들기와 연동되는지, `headYawJerkRMS`에 급격한 튐이 없는지 확인.
4. **앱 내 실시간 확인**: 제어판 하단의 `💃 3D 춤 테스트` 버튼으로 데스크톱 오버레이에서 바로 관절/표정/접지를 확인할 수 있습니다.
