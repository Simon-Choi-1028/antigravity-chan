# 안티그래비티-쨩 (Antigravity-chan) Desktop Mascot

Desktop Mate 스타일의 투명 오버레이 데스크톱 마스코트입니다.  
평소에는 Windows 시스템 트레이에 조용히 대기하다가, **Antigravity 작업이 완료되면** 화면 가장자리·모서리·작업표시줄 뒤에서 **실제로 몸이 밀려 올라오듯(`opacity: 1` 물리적 Pop-Up)** 등장해 **깔끔한 한 줄 말풍선**으로 완료 내용을 전하고 원래 가장자리로 쏙 들어갑니다.

---

## 기본 내장 모델 & 스타일 (9종 · 정식 리깅 전용)

| ID | 이름 | 스타일 | 엔진 |
| :--- | :--- | :--- | :--- |
| `antigravity-live2d` | 안티그래비티-쨩 (기본) | 오리지널 2D Live2D | 정식 `.moc3` Cubism 4 리깅(`Mao.moc3` 기반 커스텀 텍스처 아틀라스 + 모자/소품 제거 + 헤드 트래킹 네온 헤일로·별 헤어핀) + 물리 엔진 |
| `antigravity-sd` | 안티그래비티-쨩 (SD 치비) | 2.2등신 SD 데포르메 | 전용 SD 치비 포트레이트(기본/패닉) + `36×36` WebGL `SimpleMesh` 스쿼시&스트레치·2.5D 시선 패럴랙스·블링크·립싱크·중력 물리 + 네온 헤일로 |
| `antigravity-pixel` | 안티그래비티-쨩 (도트 시안 프리뷰) | 정밀 픽셀아트 데포르메 | `90×90` 정수 도트 그리드(`1 dot = 4×4 px`) 스프라이트 애니메이션 + 계단형 `3px` 픽셀 말풍선 *(최종 시안 선택 후 파츠 분리 리깅 예정)* |
| `antigravity-gekkiga` | 안티그래비티-쨩 (정통 극화체) | 극화체 흑백 만화 잉크 | 8등신 극화체 골격 순수 흑백 먹물(`ベタ`)·G펜 크로스해칭(`カケアミ`) 포트레이트 + `36×36` WebGL `SimpleMesh` 2.5D 리깅·먹물 헤일로·명조체 타원 만화 말풍선 |
| `rice-live2d` | Rice | 2D 애니 Live2D | Live2D Cubism 4 (`.moc3` + `physics3.json` + 모션 4종 + 블링크/시선 추적) |
| `mao-live2d` | Mao | 2D 애니 Live2D | Live2D Cubism 4 (`.moc3` + `physics3.json` + 표정 8종 + 모션 8종 + 립싱크) |
| `hiyori-live2d` | Hiyori | 2D 애니 Live2D | Live2D Cubism 4 (`.moc3` + `physics3.json` + 모션 10종 + 립싱크) |
| `vita-vrm` | Vita (CC0) | 3D 애니 셀셰이딩 | `@pixiv/three-vrm` 풀리깅 + 손가락 + SpringBone 헤어 물리 + 블링크/립싱크 |
| `shino-vrm` | Shino (CC0) | 3D 애니 셀셰이딩 | `@pixiv/three-vrm` 풀리깅 + 손가락 + SpringBone 헤어 물리 + 블링크/립싱크 |

> **라이선스**:
> - Live2D 샘플 모델 `Rice`, `Mao`, `Hiyori` (및 `antigravity-live2d`의 기반 리깅 `Mao.moc3`)는 [Live2D/CubismWebSamples](https://github.com/Live2D/CubismWebSamples) 의 **Live2D Free Material License** 하에 제공됩니다 (상업적 이용 시 Live2D 공식 약관 확인 필요).
> - 3D VRoid 모델 `Vita.vrm`, `Sendagaya_Shino.vrm` (및 `antigravity-vrm`의 기반 모델 `Vita.vrm`)는 [madjin/vrm-samples](https://github.com/madjin/vrm-samples) 의 **CC0 (Public Domain)** 샘플 모델입니다.

---

## 알림 소스 (기본 모두 ON · 켜기/끄기 지원)

시스템 트레이 우클릭 → **`🔔 알림 소스 켜기 / 끄기`** 에서 개별적으로 즉시 켜고 끌 수 있습니다 (`settings.json` 자동 저장).

| 키 | 대상 | 감지 방식 |
| :--- | :--- | :--- |
| `ai_agents` | 🤖 AI 에이전트 (Antigravity · Claude Code · Gemini CLI · Cursor · ChatGPT · Windsurf · Copilot) | 글로벌 `Stop` 훅 + Windows 토스트 (중복 자동 제거) |
| `messengers` | 💬 메신저 알림 (카카오톡 · Discord · Slack · Telegram · Teams · LINE · WhatsApp · 웹 메신저) | Windows 토스트 DB + 카카오톡 PC 팝업 감지 |
| `phone_link` | 📱 Windows 휴대폰과의 연결 (문자 · 모바일 카톡 · Instagram · 파일 전송 등) | Windows 토스트 DB (`Microsoft.YourPhone` / `CrossDevice`) |

CLI로 상태 조회·전환:

```powershell
.venv\Scripts\python tools\trigger_test.py --status
.venv\Scripts\python tools\trigger_test.py --disable phone_link
.venv\Scripts\python tools\trigger_test.py --enable all
```

---

## 조작법

- **캐릭터 클릭**: Live2D 모션·표정 순환 / VRM 포즈 순환 (`point` → `wave` → `grip` → `cheer`)
- **캐릭터 우클릭**: 다음 스타일로 즉시 전환
- **말풍선 드래그**: 위치 이동 / **말풍선 호버**: 닫기(`×`) 표시 & 자동 퇴장 일시정지

---

## 설치 및 실행 (Windows)

```powershell
git clone https://github.com/Simon-Choi-1028/antigravity-chan.git
cd antigravity-chan

python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# Antigravity Stop 훅 자동 등록 (~/.gemini/config/hooks.json)
.venv\Scripts\python install_hook.py

# 콘솔 창 없이 백그라운드 실행
wscript start_antigravity_chan.vbs
```

### 쇼케이스 테스트

```powershell
.venv\Scripts\python tools\trigger_test.py --showcase
```

### 커스텀 Live2D / VRM / GLB 모델 추가

`models/<원하는이름>/<모델>.model3.json` (Live2D Cubism 4 폴더 전체) 또는 `model.vrm` / `model.glb` 를 넣고 트레이 메뉴에서 **`🔄 커스텀 모델 다시 스캔`** 을 누르면 자동 등록됩니다.  
BOOTH, Live2D 공식 샘플, VRoid Studio, Tripo Studio 웹, Meshy에서 받은 리깅 모델을 바로 넣을 수 있습니다.
