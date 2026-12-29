"""Download and validate curated Shirakami Fubuki & Kurokami Fubuki MP3 voice clips.

Sources (tried in order):
  1. https://raw.githubusercontent.com/hanyuu233/fubuki-button/master/static/voices/
  2. https://raw.githubusercontent.com/3kanAlpha/fubuki-button-2.0-nuxt/main/public/voices/

Writes MP3 assets and manifest `models/voices/voices.json`.
Loud horror-game scream (`f-064.mp3`) is intentionally excluded.
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "models" / "voices"
MANIFEST_PATH = OUT_DIR / "voices.json"

SOURCES = [
    ("hanyuu233/fubuki-button", "https://raw.githubusercontent.com/hanyuu233/fubuki-button/master/static/voices/"),
    ("3kanAlpha/fubuki-button-2.0-nuxt", "https://raw.githubusercontent.com/3kanAlpha/fubuki-button-2.0-nuxt/main/public/voices/"),
]

# Deduplicated curated clips (each entry maps to a unique MP3 file with all matching profiles/categories)
CURATED_CLIPS: list[dict[str, Any]] = [
    # --- Shirakami & Glasses: Happy ---
    {
        "id": "konkon_kitsune",
        "file": "f-004.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["happy"],
        "ja": "うん～こんこん～こんこんきーつね!",
        "ko": "음~ 콘콘~ 콘콘키츠네!",
    },
    {
        "id": "yatta_poi",
        "file": "f-053.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["happy"],
        "ja": "やった!やりました!poi~",
        "ko": "해냈다! 완수했어요!",
    },
    {
        "id": "konban_kitsune",
        "file": "f-013.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["happy"],
        "ja": "こんばんきーつね!",
        "ko": "콘방키츠네!",
    },
    {
        "id": "shirakami_intro",
        "file": "f-040.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["happy"],
        "ja": "白上フブキです",
        "ko": "시라카미 후부키입니다!",
    },
    {
        "id": "hai_oshimai",
        "file": "f-139.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["happy"],
        "ja": "はい おしまい",
        "ko": "네, 작업 끝~!",
    },
    {
        "id": "kokodayo",
        "file": "f-057.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["happy"],
        "ja": "こ～こ～だ～よ～☆",
        "ko": "여~기~야~☆",
    },
    {
        "id": "kon_nya_nya_kon",
        "file": "f-001.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["happy"],
        "ja": "こ～んにゃにゃこ～ん~",
        "ko": "콘~냐냐콘~",
    },
    # --- Shirakami & Glasses: Explain ---
    {
        "id": "sounandesuyo",
        "file": "f-052.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["explain"],
        "ja": "そうなんですよ～",
        "ko": "그렇답니다~",
    },
    {
        "id": "koreda",
        "file": "f-011.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["explain"],
        "ja": "これだ!これだ!",
        "ko": "이거다! 이거예요!",
    },
    {
        "id": "tasukaru",
        "file": "f-137.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["explain"],
        "ja": "たすかる ラスカル",
        "ko": "정말 큰 도움이 됐어요!",
    },
    {
        "id": "konnichiwa",
        "file": "f-112.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["explain"],
        "ja": "あ、どうも、こんにちは",
        "ko": "아, 안녕하세요!",
    },
    {
        "id": "ikimasu",
        "file": "f-056.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["explain"],
        "ja": "行きます!",
        "ko": "갑니다!",
        "weight": {"glasses": 2.0, "shirakami": 1.0},
    },
    {
        "id": "mattetadayo",
        "file": "f-073.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["explain"],
        "ja": "これを待ってるだよ",
        "ko": "이걸 기다리고 있었어요!",
    },
    {
        "id": "math_class",
        "file": "f-068.mp3",
        "profiles": ["glasses"],
        "categories": ["explain"],
        "ja": "みんなー!白上のさんすう教室はじまるよー！",
        "ko": "시라카미의 브리핑 교실 시작해요~!",
    },
    # --- Shirakami & Glasses: Question ---
    {
        "id": "arere",
        "file": "f-117.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["question"],
        "ja": "あれれ？",
        "ko": "어라라?",
    },
    {
        "id": "moshikashite",
        "file": "f-141.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["question"],
        "ja": "あれ もしかして",
        "ko": "어라, 혹시…?",
    },
    {
        "id": "korewa_nandesuka",
        "file": "f-030.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["question"],
        "ja": "これはなんですか？",
        "ko": "이건 어떻게 할까요?",
    },
    {
        "id": "nanino_oto",
        "file": "f-115.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["question"],
        "ja": "わー、何の音？",
        "ko": "앗, 확인이 필요해요!",
    },
    # --- Shirakami & Glasses: Panic ---
    {
        "id": "aya",
        "file": "f-048.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["panic"],
        "ja": "あや!",
        "ko": "앗, 야바이!",
    },
    {
        "id": "nandanda",
        "file": "f-060.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["panic"],
        "ja": "えぇ?なんだ!?なんだ、なんだ、本当",
        "ko": "에엣?! 뭐야 뭐야?!",
    },
    {
        "id": "tasukete",
        "file": "f-147.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["panic"],
        "ja": "あ～ だすけて",
        "ko": "아~ 도와주세요!",
    },
    {
        "id": "nigerundayo",
        "file": "f-149.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["panic"],
        "ja": "逃げるんだよォ！",
        "ko": "도망쳐어어!",
    },
    # --- Shirakami & Glasses: Pet ---
    {
        "id": "un_ehehe",
        "file": "f-009.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["pet"],
        "ja": "うん~えへへ",
        "ko": "응~ 에헤헤",
    },
    {
        "id": "iyasaremasenka",
        "file": "f-055.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["pet"],
        "ja": "狐にいやされませんか？",
        "ko": "여우에게 치유받지 않으실래요?",
    },
    {
        "id": "homerareta",
        "file": "f-096.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["pet"],
        "ja": "褒められた へへ ありがとうございます",
        "ko": "칭찬받았다~ 헤헤 고마워요!",
    },
    # --- Shirakami & Glasses: Tap ---
    {
        "id": "neko_janai",
        "file": "f-018.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["tap"],
        "ja": "猫じゃない!",
        "ko": "고양이 아니야!",
    },
    {
        "id": "kitsune_jai",
        "file": "f-022.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["tap"],
        "ja": "狐じゃい!",
        "ko": "여우라고!",
    },
    {
        "id": "a_kawaii",
        "file": "f-010.mp3",
        "profiles": ["shirakami", "glasses"],
        "categories": ["tap"],
        "ja": "あ!かわいい!",
        "ko": "아! 귀여워!",
    },
    # --- Kurokami ---
    {
        "id": "kuro_shigoto",
        "file": "f-072.mp3",
        "profiles": ["kurokami"],
        "categories": ["happy", "explain"],
        "ja": "(黒様) 仕事頑張って",
        "ko": "일 열심히 해라. 마무리됐으면 확인해 봐.",
    },
    {
        "id": "kuro_genki",
        "file": "f-058.mp3",
        "profiles": ["kurokami"],
        "categories": ["happy"],
        "ja": "(黒様) 元気出してよ、ばか",
        "ko": "기운 내라고, 바보야.",
    },
    {
        "id": "kuro_cola",
        "file": "f-071.mp3",
        "profiles": ["kurokami"],
        "categories": ["happy"],
        "ja": "(黒様) コーラ飲みますか",
        "ko": "콜라라도 마실래?",
    },
    {
        "id": "kuro_wasurero",
        "file": "f-080.mp3",
        "profiles": ["kurokami"],
        "categories": ["explain"],
        "ja": "(黒様) 忘れろビーム！",
        "ko": "깔끔하게 처리 완료다.",
    },
    {
        "id": "kuro_nanisore",
        "file": "f-074.mp3",
        "profiles": ["kurokami"],
        "categories": ["question"],
        "ja": "(黒様) なにそれ?おいしいの?",
        "ko": "그게 뭔데? 빨리 골라.",
    },
    {
        "id": "kuro_nandayo",
        "file": "f-124.mp3",
        "profiles": ["kurokami"],
        "categories": ["question", "tap"],
        "ja": "(黒様) なんだよ",
        "ko": "뭐야, 결정할 게 있잖아.",
    },
    {
        "id": "kuro_fubuki_angry",
        "file": "f-127.mp3",
        "profiles": ["kurokami"],
        "categories": ["panic"],
        "ja": "(黒様) フーブーキー（怒）",
        "ko": "후—부—키—!! 에러 났잖아!",
    },
    {
        "id": "kuro_kikanakatta",
        "file": "f-079.mp3",
        "profiles": ["kurokami"],
        "categories": ["panic"],
        "ja": "(黒様) 聞かなかったことにしろ！",
        "ko": "칫, 방금 에러는 못 본 걸로 해라!",
    },
    {
        "id": "kuro_nemui",
        "file": "f-126.mp3",
        "profiles": ["kurokami"],
        "categories": ["pet"],
        "ja": "(黒様) あ～ねみい",
        "ko": "아~ 졸려… 쓰다듬지 마.",
    },
    {
        "id": "kuro_intro",
        "file": "f-088.mp3",
        "profiles": ["kurokami"],
        "categories": ["pet"],
        "ja": "(ちびっ黒様) わ...わたしの名前は黒上フ...",
        "ko": "내… 내 이름은 쿠로카미…!",
    },
    {
        "id": "kuro_jibunde",
        "file": "f-128.mp3",
        "profiles": ["kurokami"],
        "categories": ["tap"],
        "ja": "(黒様) 自分でいくやん 何だよ こいつ",
        "ko": "자꾸 찌르지 마, 뭐야 이 녀석.",
    },
]


def is_valid_mp3(data: bytes) -> bool:
    if len(data) <= 4096:
        return False
    if data[:3] == b"ID3":
        return True
    return len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0


def estimate_mp3_duration_sec(data: bytes, bitrate_bps: int = 128000) -> float:
    payload_len = len(data)
    if data[:3] == b"ID3" and len(data) >= 10:
        tag_size = (
            ((data[6] & 0x7F) << 21)
            | ((data[7] & 0x7F) << 14)
            | ((data[8] & 0x7F) << 7)
            | (data[9] & 0x7F)
        )
        payload_len = max(0, len(data) - 10 - tag_size)
    return round((payload_len * 8.0) / float(bitrate_bps), 2)


def download_mp3(filename: str) -> tuple[bytes, str]:
    last_err: Exception | None = None
    for repo_name, base_url in SOURCES:
        url = base_url + filename
        req = urllib.request.Request(url, headers={"User-Agent": "antigravity-chan-voice-fetcher/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read()
            if not is_valid_mp3(data):
                raise RuntimeError(f"Invalid MP3 payload from {url} (size={len(data)}, head={data[:4]!r})")
            return data, repo_name
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Failed downloading {filename} from all sources: {last_err}")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    clips_out: list[dict[str, Any]] = []
    used_repos: set[str] = set()
    total_bytes = 0

    for spec in CURATED_CLIPS:
        fname = spec["file"]
        out_path = OUT_DIR / fname
        if out_path.exists():
            data = out_path.read_bytes()
            if is_valid_mp3(data):
                repo_name = "cached"
            else:
                data, repo_name = download_mp3(fname)
                out_path.write_bytes(data)
        else:
            data, repo_name = download_mp3(fname)
            out_path.write_bytes(data)
        if repo_name != "cached":
            used_repos.add(repo_name)
        sha = hashlib.sha256(data).hexdigest()
        dur = estimate_mp3_duration_sec(data)
        total_bytes += len(data)
        entry: dict[str, Any] = {
            "id": spec["id"],
            "file": fname,
            "url": f"/models/voices/{fname}",
            "profiles": spec["profiles"],
            "categories": spec["categories"],
            "ja": spec["ja"],
            "ko": spec["ko"],
            "sha256": sha,
            "size_bytes": len(data),
            "duration_sec": dur,
        }
        if "weight" in spec:
            entry["weight"] = spec["weight"]
        clips_out.append(entry)
        print(f"[OK] {fname} ({len(data)/1024:.1f} KB, ~{dur:.2f}s) [{', '.join(spec['profiles'])}] {spec['id']} <- {repo_name}")

    manifest = {
        "version": "1.2.0",
        "source_repo": ", ".join(sorted(used_repos)) if used_repos else SOURCES[0][0],
        "excluded": ["f-064.mp3"],
        "clips": clips_out,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote {MANIFEST_PATH} with {len(clips_out)} clips ({total_bytes/1024/1024:.2f} MB total).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
