# 안티그래비티-쨩 (Antigravity-chan) Desktop Mascot

Desktop Mate 스타일의 투명 오버레이 데스크톱 마스코트입니다.  
평소에는 Windows 시스템 트레이에 조용히 대기하다가, **Antigravity 작업이 완료되면** 화면 가장자리·모서리·작업표시줄 뒤에서 **실제로 몸이 밀려 올라오듯(`opacity: 1` 물리적 Pop-Up)** 등장해 **깔끔한 한 줄 말풍선**으로 완료 내용을 전하고 원래 가장자리로 쏙 들어갑니다.

---

## 기본 내장 모델 & 스타일 (7종)

| ID | 이름 | 스타일 | 엔진 |
| :--- | :--- | :--- | :--- |
| `vita-vrm` | Vita (CC0 VRoid VRM) | 3D 애니 셀셰이딩 | `@pixiv/three-vrm` 풀리깅 + 손가락 + SpringBone 헤어 물리 + 블링크/립싱크 |
| `shino-vrm` | Shino (CC0 VRoid VRM) | 3D 애니 셀셰이딩 | `@pixiv/three-vrm` 풀리깅 + 손가락 + SpringBone 헤어 물리 + 블링크/립싱크 |
| `pixel-vrm` | 도트 3D VRM | 16-bit 픽셀 3D | 저해상도 렌더링(`104×110`) + `image-rendering: pixelated` |
| `gekkiga-vrm` | 극화체 3D VRM | 만화 잉크 3D | 고대비 만화 잉크 셰이딩 필터 |
| `anime-2d` | 안티그래비티-쨩 | 2D 일러스트 | Live2D식 `10×14` ArtMesh 메쉬 변형 + 스프링 물리 (`happy`, `explain`, `panic`) |
| `pixel-retro` | 도트 쨩 | 16-bit 픽셀 2D | ArtMesh2D 도트 변형 + 픽셀 말풍선 |
| `gekkiga-manga` | 극화체 쨩 | 배틀만화 2D | 극화체 일러스트 + 만화 말풍선 |

> **라이선스**: 기본 포함된 `Vita.vrm`, `Sendagaya_Shino.vrm`은 [madjin/vrm-samples](https://github.com/madjin/vrm-samples) 의 **CC0 (Public Domain)** VRoid 샘플 모델입니다.

---

## 조작법

- **캐릭터 클릭**: VRM 포즈 순환 (`point` → `wave` → `grip` → `cheer`) / 2D 리액션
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

### 커스텀 VRM / GLB 모델 추가

`models/<원하는이름>/model.vrm` (또는 `model.glb`) 을 넣고 트레이 메뉴에서 **`🔄 커스텀 모델 다시 스캔`** 을 누르면 자동 등록됩니다.  
Tripo Studio 웹 / Meshy / VRoid Studio / BOOTH에서 받은 모델을 바로 넣을 수 있습니다.
