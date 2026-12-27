"""
Unified Meshy & Tripo3D Multi-View 3D Character Generation, Auto-Rigging & Animation CLI.

Inspired by the AI 3D character production workflow (front/side/back multi-view turnaround ->
Meshy / Tripo3D mesh -> auto-rig -> walk/dance clips -> safe timestamped backup before overwrite).

Environment variables (loaded from process env or local .env without printing secrets):
  MESHY_API_KEY   -> https://api.meshy.ai
  TRIPO_API_KEY   -> https://api.tripo3d.ai

Examples:
  # Dry-run payload inspection (no network or API key required)
  python tools/generate_3d_character.py --provider meshy --images front.png left.png back.png --out-dir models/custom-3d --dry-run

  # Live Meshy multi-view -> rig -> walk + dance clips
  python tools/generate_3d_character.py --provider meshy --images front.png side.png back.png --out-dir models/antigravity-3d --animations walk,dance

  # Live Tripo3D single-image or 4-view -> rig -> walk clip
  python tools/generate_3d_character.py --provider tripo --images front.png left.png back.png right.png --out-dir models/codex-3d --animations walk
"""
from __future__ import annotations

import argparse
import base64
import datetime
import json
import mimetypes
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

MESHY_BASE_URL = "https://api.meshy.ai/openapi/v1"
TRIPO_BASE_URL = "https://api.tripo3d.ai/v2/openapi"

# Meshy v1 animation action IDs (common Mixamo-compatible presets)
MESHY_ANIMATION_PRESETS: dict[str, int] = {
    "idle": 0,
    "walk": 1,
    "run": 14,
    "wave": 21,
    "cheer": 24,
    "dance": 38,
}

# Tripo3D v2 retarget preset names
TRIPO_ANIMATION_PRESETS: dict[str, str] = {
    "idle": "preset:idle",
    "walk": "preset:walk",
    "run": "preset:run",
    "wave": "preset:wave",
    "cheer": "preset:cheer",
    "dance": "preset:dance",
}


def load_dotenv_key(env_var: str, root: Path | None = None) -> str:
    """Resolve an API key from os.environ first, falling back to a local .env file."""
    val = os.environ.get(env_var, "").strip()
    if val:
        return val
    candidates = []
    if root is not None:
        candidates.append(root / ".env")
    candidates.append(Path.cwd() / ".env")
    candidates.append(Path(__file__).resolve().parent.parent / ".env")
    seen: set[Path] = set()
    for path in candidates:
        try:
            rp = path.resolve()
        except OSError:
            continue
        if rp in seen or not rp.is_file():
            continue
        seen.add(rp)
        try:
            for raw_line in rp.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == env_var:
                    cleaned = v.strip().strip('"').strip("'")
                    if cleaned:
                        return cleaned
        except OSError:
            continue
    return ""


def image_to_data_uri(image_path: Path) -> str:
    """Encode a local image file as a base64 data URI (or pass through an http(s) URL)."""
    s = str(image_path)
    if s.startswith("http://") or s.startswith("https://") or s.startswith("data:"):
        return s
    mime, _ = mimetypes.guess_type(s)
    if not mime:
        mime = "image/png"
    raw = image_path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def backup_before_overwrite(target: Path, backup_dir: Path | None = None) -> Path | None:
    """
    Create a timestamped backup before overwriting an existing 3D asset (Ch 6).
    Never deletes or overwrites previous backups.
    """
    if not target.exists():
        return None
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dest_dir = backup_dir if backup_dir is not None else (target.parent / "backups")
    dest_dir.mkdir(parents=True, exist_ok=True)
    candidate = dest_dir / f"{target.stem}.{ts}{target.suffix}.bak"
    idx = 1
    while candidate.exists():
        candidate = dest_dir / f"{target.stem}.{ts}_{idx}{target.suffix}.bak"
        idx += 1
    shutil.copy2(target, candidate)
    return candidate


def build_meshy_generate_payload(
    image_sources: list[str],
    *,
    ai_model: str = "meshy-5",
    topology: str = "quad",
    target_polycount: int = 30000,
    symmetry_mode: str = "on",
    should_remesh: bool = True,
    should_texture: bool = True,
    enable_pbr: bool = False,
    texture_prompt: str = "",
) -> tuple[str, dict[str, Any]]:
    """
    Build the Meshy v1 endpoint and JSON payload.
    Uses multi-image-to-3d when 2..4 turnaround views are provided, else image-to-3d.
    """
    if not image_sources:
        raise ValueError("At least one input image is required.")
    common: dict[str, Any] = {
        "ai_model": ai_model,
        "topology": topology,
        "target_polycount": int(target_polycount),
        "symmetry_mode": symmetry_mode,
        "should_remesh": bool(should_remesh),
        "should_texture": bool(should_texture),
        "enable_pbr": bool(enable_pbr),
    }
    if texture_prompt.strip():
        common["texture_prompt"] = texture_prompt.strip()

    if len(image_sources) >= 2:
        endpoint = f"{MESHY_BASE_URL}/multi-image-to-3d"
        payload = {"image_urls": image_sources[:4], **common}
    else:
        endpoint = f"{MESHY_BASE_URL}/image-to-3d"
        payload = {"image_url": image_sources[0], **common}
    return endpoint, payload


def build_meshy_rig_payload(input_task_id: str, height_meters: float = 1.70) -> tuple[str, dict[str, Any]]:
    return (
        f"{MESHY_BASE_URL}/rigging",
        {
            "input_task_id": input_task_id,
            "height_meters": round(float(height_meters), 3),
        },
    )


def build_meshy_animation_payload(rig_task_id: str, anim_name: str, fps: int = 30) -> tuple[str, dict[str, Any]]:
    key = anim_name.strip().lower()
    action_id = MESHY_ANIMATION_PRESETS.get(key)
    if action_id is None:
        if key.isdigit():
            action_id = int(key)
        else:
            raise ValueError(f"Unknown Meshy animation preset '{anim_name}'. Valid: {sorted(MESHY_ANIMATION_PRESETS)}")
    return (
        f"{MESHY_BASE_URL}/animations",
        {
            "rig_task_id": rig_task_id,
            "action_id": action_id,
            "post_process": {"operation_type": "change_fps", "fps": int(fps)},
        },
    )


def build_tripo_generate_payload(
    file_tokens: list[dict[str, str]],
    *,
    model_version: str = "v2.5-20250123",
    face_limit: int = 30000,
    texture: bool = True,
    pbr: bool = False,
    style: str = "",
) -> tuple[str, dict[str, Any]]:
    """
    Build the Tripo3D v2 task endpoint and JSON payload.
    Supports single image (`image_to_model`) and 2..4 turnaround views (`multiview_to_model`
    in front/left/back/right order).
    """
    if not file_tokens:
        raise ValueError("At least one Tripo file token is required.")
    base: dict[str, Any] = {
        "model_version": model_version,
        "face_limit": int(face_limit),
        "texture": bool(texture),
        "pbr": bool(pbr),
    }
    if style.strip():
        base["style"] = style.strip()

    if len(file_tokens) >= 2:
        # Tripo multiview expects up to 4 entries: [front, left, back, right]
        views = list(file_tokens[:4])
        while len(views) < 4:
            views.append({})
        payload = {"type": "multiview_to_model", "files": views, **base}
    else:
        payload = {"type": "image_to_model", "file": file_tokens[0], **base}
    return f"{TRIPO_BASE_URL}/task", payload


def build_tripo_rig_payload(original_model_task_id: str, out_format: str = "glb") -> tuple[str, dict[str, Any]]:
    return (
        f"{TRIPO_BASE_URL}/task",
        {
            "type": "animate_rig",
            "original_model_task_id": original_model_task_id,
            "out_format": out_format,
        },
    )


def build_tripo_retarget_payload(rig_task_id: str, anim_name: str, out_format: str = "glb") -> tuple[str, dict[str, Any]]:
    key = anim_name.strip().lower()
    preset = TRIPO_ANIMATION_PRESETS.get(key)
    if preset is None:
        preset = key if key.startswith("preset:") else f"preset:{key}"
    return (
        f"{TRIPO_BASE_URL}/task",
        {
            "type": "animate_retarget",
            "original_model_task_id": rig_task_id,
            "animation": preset,
            "out_format": out_format,
        },
    )


def _http_json(
    url: str,
    *,
    api_key: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body) if body.strip() else {}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} calling {url}: {err_body[:400]}") from exc


def _upload_tripo_image(image_path: Path, api_key: str, timeout: int = 60) -> dict[str, str]:
    """Upload a local image to Tripo3D multipart /upload and return its file token dict."""
    mime, _ = mimetypes.guess_type(str(image_path))
    mime = mime or "image/png"
    ext = image_path.suffix.lstrip(".").lower() or "png"
    boundary = f"----AntigravityTripo{int(time.time() * 1000)}"
    raw = image_path.read_bytes()
    parts = [
        f"--{boundary}\r\n".encode("ascii"),
        f'Content-Disposition: form-data; name="file"; filename="{image_path.name}"\r\n'.encode("utf-8"),
        f"Content-Type: {mime}\r\n\r\n".encode("ascii"),
        raw,
        f"\r\n--{boundary}--\r\n".encode("ascii"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{TRIPO_BASE_URL}/upload",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        res = json.loads(resp.read().decode("utf-8", errors="replace"))
    token = ((res.get("data") or {}).get("image_token")) or res.get("image_token")
    if not token:
        raise RuntimeError(f"Tripo upload succeeded but no image_token returned: {res}")
    return {"type": ext, "file_token": token}


def _download_file(url: str, dest: Path, *, backup_dir: Path | None = None, timeout: int = 120) -> Path | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    bak = backup_before_overwrite(dest, backup_dir=backup_dir)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    req = urllib.request.Request(url, headers={"User-Agent": "AntigravityChan/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        tmp.write_bytes(resp.read())
    tmp.replace(dest)
    return bak


def _poll_meshy_task(endpoint: str, task_id: str, api_key: str, *, poll_sec: float = 5.0, max_wait: float = 600.0) -> dict[str, Any]:
    url = f"{endpoint}/{task_id}"
    deadline = time.monotonic() + max_wait
    while True:
        res = _http_json(url, api_key=api_key, method="GET")
        status = str(res.get("status", "")).upper()
        progress = res.get("progress", 0)
        print(f"  [Meshy] {task_id}: {status} ({progress}%)", flush=True)
        if status == "SUCCEEDED":
            return res
        if status in ("FAILED", "EXPIRED", "CANCELED"):
            raise RuntimeError(f"Meshy task {task_id} ended with {status}: {res.get('task_error')}")
        if time.monotonic() > deadline:
            raise TimeoutError(f"Timed out waiting for Meshy task {task_id}")
        time.sleep(poll_sec)


def _poll_tripo_task(task_id: str, api_key: str, *, poll_sec: float = 5.0, max_wait: float = 600.0) -> dict[str, Any]:
    url = f"{TRIPO_BASE_URL}/task/{task_id}"
    deadline = time.monotonic() + max_wait
    while True:
        res = _http_json(url, api_key=api_key, method="GET")
        data = res.get("data") or res
        status = str(data.get("status", "")).lower()
        progress = data.get("progress", 0)
        print(f"  [Tripo] {task_id}: {status} ({progress}%)", flush=True)
        if status == "success":
            return data
        if status in ("failed", "cancelled", "banned", "expired"):
            raise RuntimeError(f"Tripo task {task_id} ended with {status}: {data}")
        if time.monotonic() > deadline:
            raise TimeoutError(f"Timed out waiting for Tripo task {task_id}")
        time.sleep(poll_sec)


def run_meshy_pipeline(args: argparse.Namespace, image_paths: list[Path], animations: list[str]) -> dict[str, Any]:
    sources = [
        str(p) if str(p).startswith(("http://", "https://", "data:")) else (f"<data-uri:{p.name}>" if args.dry_run else image_to_data_uri(p))
        for p in image_paths
    ]
    gen_url, gen_payload = build_meshy_generate_payload(
        sources,
        ai_model=args.meshy_model,
        topology=args.topology,
        target_polycount=args.polycount,
        enable_pbr=args.pbr,
        texture_prompt=args.texture_prompt,
    )
    rig_url, rig_payload = build_meshy_rig_payload("<GENERATED_TASK_ID>", height_meters=args.height)
    anim_plans = [build_meshy_animation_payload("<RIG_TASK_ID>", name) for name in animations]

    if args.dry_run:
        return {
            "provider": "meshy",
            "dry_run": True,
            "steps": [
                {"step": "generate", "url": gen_url, "payload": gen_payload},
                {"step": "rig", "url": rig_url, "payload": rig_payload},
                *[{"step": f"animate:{name}", "url": u, "payload": p} for name, (u, p) in zip(animations, anim_plans)],
            ],
        }

    api_key = load_dotenv_key("MESHY_API_KEY")
    if not api_key:
        raise SystemExit("[ERROR] MESHY_API_KEY is not set. Add it to your environment or .env file.")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"provider": "meshy", "outputs": {}, "backups": {}}

    print(f"[1/3] Submitting Meshy 3D generation ({len(sources)} view(s))...", flush=True)
    gen_submit = _http_json(gen_url, api_key=api_key, method="POST", payload=gen_payload)
    gen_id = gen_submit.get("result") or gen_submit.get("id")
    if not gen_id:
        raise RuntimeError(f"Meshy generate did not return task ID: {gen_submit}")
    gen_done = _poll_meshy_task(gen_url, gen_id, api_key, poll_sec=args.poll_sec)
    raw_glb = ((gen_done.get("model_urls") or {}).get("glb"))
    if raw_glb:
        bak = _download_file(raw_glb, out_dir / "raw_mesh.glb")
        manifest["outputs"]["raw_mesh"] = str(out_dir / "raw_mesh.glb")
        if bak:
            manifest["backups"]["raw_mesh"] = str(bak)

    if args.skip_rig:
        return manifest

    print(f"[2/3] Auto-rigging Meshy mesh {gen_id}...", flush=True)
    rig_url, rig_payload = build_meshy_rig_payload(gen_id, height_meters=args.height)
    rig_submit = _http_json(rig_url, api_key=api_key, method="POST", payload=rig_payload)
    rig_id = rig_submit.get("result") or rig_submit.get("id")
    rig_done = _poll_meshy_task(rig_url, rig_id, api_key, poll_sec=args.poll_sec)
    rig_glb = ((rig_done.get("result") or {}).get("rigged_character_glb_url"))
    if rig_glb:
        bak = _download_file(rig_glb, out_dir / "rig.glb")
        manifest["outputs"]["rig"] = str(out_dir / "rig.glb")
        if bak:
            manifest["backups"]["rig"] = str(bak)

    print(f"[3/3] Generating Meshy animation clips: {animations}", flush=True)
    for name in animations:
        anim_url, anim_payload = build_meshy_animation_payload(rig_id, name)
        a_submit = _http_json(anim_url, api_key=api_key, method="POST", payload=anim_payload)
        a_id = a_submit.get("result") or a_submit.get("id")
        a_done = _poll_meshy_task(anim_url, a_id, api_key, poll_sec=args.poll_sec)
        a_glb = ((a_done.get("result") or {}).get("animation_glb_url"))
        if a_glb:
            dest = out_dir / f"{name}.glb"
            bak = _download_file(a_glb, dest)
            manifest["outputs"][name] = str(dest)
            if bak:
                manifest["backups"][name] = str(bak)

    (out_dir / "generation_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def run_tripo_pipeline(args: argparse.Namespace, image_paths: list[Path], animations: list[str]) -> dict[str, Any]:
    if args.dry_run:
        fake_tokens = [{"type": p.suffix.lstrip(".") or "png", "file_token": f"<UPLOAD_TOKEN:{p.name}>"} for p in image_paths]
        gen_url, gen_payload = build_tripo_generate_payload(
            fake_tokens,
            model_version=args.tripo_model,
            face_limit=args.polycount,
            pbr=args.pbr,
        )
        rig_url, rig_payload = build_tripo_rig_payload("<GENERATED_TASK_ID>")
        anim_plans = [build_tripo_retarget_payload("<RIG_TASK_ID>", name) for name in animations]
        return {
            "provider": "tripo",
            "dry_run": True,
            "steps": [
                {"step": "generate", "url": gen_url, "payload": gen_payload},
                {"step": "rig", "url": rig_url, "payload": rig_payload},
                *[{"step": f"animate:{name}", "url": u, "payload": p} for name, (u, p) in zip(animations, anim_plans)],
            ],
        }

    api_key = load_dotenv_key("TRIPO_API_KEY")
    if not api_key:
        raise SystemExit("[ERROR] TRIPO_API_KEY is not set. Add it to your environment or .env file.")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"provider": "tripo", "outputs": {}, "backups": {}}

    print(f"[1/3] Uploading {len(image_paths)} image(s) to Tripo3D...", flush=True)
    tokens = [_upload_tripo_image(p, api_key) for p in image_paths]
    gen_url, gen_payload = build_tripo_generate_payload(
        tokens,
        model_version=args.tripo_model,
        face_limit=args.polycount,
        pbr=args.pbr,
    )
    gen_submit = _http_json(gen_url, api_key=api_key, method="POST", payload=gen_payload)
    gen_id = (gen_submit.get("data") or {}).get("task_id")
    if not gen_id:
        raise RuntimeError(f"Tripo generate did not return task_id: {gen_submit}")
    gen_done = _poll_tripo_task(gen_id, api_key, poll_sec=args.poll_sec)
    raw_glb = ((gen_done.get("output") or {}).get("model")) or ((gen_done.get("output") or {}).get("pbr_model"))
    if raw_glb:
        bak = _download_file(raw_glb, out_dir / "raw_mesh.glb")
        manifest["outputs"]["raw_mesh"] = str(out_dir / "raw_mesh.glb")
        if bak:
            manifest["backups"]["raw_mesh"] = str(bak)

    if args.skip_rig:
        return manifest

    print(f"[2/3] Auto-rigging Tripo3D mesh {gen_id}...", flush=True)
    rig_url, rig_payload = build_tripo_rig_payload(gen_id)
    rig_submit = _http_json(rig_url, api_key=api_key, method="POST", payload=rig_payload)
    rig_id = (rig_submit.get("data") or {}).get("task_id")
    rig_done = _poll_tripo_task(rig_id, api_key, poll_sec=args.poll_sec)
    rig_glb = (rig_done.get("output") or {}).get("model")
    if rig_glb:
        bak = _download_file(rig_glb, out_dir / "rig.glb")
        manifest["outputs"]["rig"] = str(out_dir / "rig.glb")
        if bak:
            manifest["backups"]["rig"] = str(bak)

    print(f"[3/3] Retargeting Tripo3D animations: {animations}", flush=True)
    for name in animations:
        anim_url, anim_payload = build_tripo_retarget_payload(rig_id, name)
        a_submit = _http_json(anim_url, api_key=api_key, method="POST", payload=anim_payload)
        a_id = (a_submit.get("data") or {}).get("task_id")
        a_done = _poll_tripo_task(a_id, api_key, poll_sec=args.poll_sec)
        a_glb = (a_done.get("output") or {}).get("model")
        if a_glb:
            dest = out_dir / f"{name}.glb"
            bak = _download_file(a_glb, dest)
            manifest["outputs"][name] = str(dest)
            if bak:
                manifest["backups"][name] = str(bak)

    (out_dir / "generation_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Generate, auto-rig, and animate 3D characters via Meshy or Tripo3D.")
    p.add_argument("--provider", choices=("meshy", "tripo"), required=True, help="3D AI generation provider")
    p.add_argument("--images", nargs="+", required=True, help="1 to 4 reference images (front [left back right])")
    p.add_argument("--out-dir", required=True, help="Output directory for rig.glb and animation GLBs")
    p.add_argument("--animations", default="walk", help="Comma-separated animations (e.g. walk,dance,wave,idle)")
    p.add_argument("--height", type=float, default=1.70, help="Target character height in meters (Meshy rig)")
    p.add_argument("--polycount", type=int, default=30000, help="Target polygon/face budget")
    p.add_argument("--topology", choices=("quad", "triangle"), default="quad", help="Meshy remesh topology")
    p.add_argument("--meshy-model", default="meshy-5", help="Meshy model version")
    p.add_argument("--tripo-model", default="v2.5-20250123", help="Tripo3D model version")
    p.add_argument("--texture-prompt", default="", help="Optional style/texture hint for Meshy")
    p.add_argument("--pbr", action="store_true", help="Request PBR maps (off by default for flat anime cel shading)")
    p.add_argument("--skip-rig", action="store_true", help="Only generate raw_mesh.glb without auto-rigging")
    p.add_argument("--poll-sec", type=float, default=5.0, help="Polling interval in seconds")
    p.add_argument("--dry-run", action="store_true", help="Print planned API endpoints/payloads without calling network")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    image_paths = [Path(p) for p in args.images]
    if not args.dry_run:
        for p in image_paths:
            if not str(p).startswith(("http://", "https://", "data:")) and not p.is_file():
                raise SystemExit(f"[ERROR] Reference image not found: {p}")
    animations = [a.strip().lower() for a in args.animations.split(",") if a.strip()]
    if args.provider == "meshy":
        result = run_meshy_pipeline(args, image_paths, animations)
    else:
        result = run_tripo_pipeline(args, image_paths, animations)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
