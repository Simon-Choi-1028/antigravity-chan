"""
GitHub Releases Auto-Updater for Antigravity-chan.

Supports:
- Checking latest GitHub release (`releases/latest`) with semver comparison
- Strict HTTPS + GitHub host allowlist validation on installer & checksum URLs
- Streaming download + SHA-256 integrity verification (when SHA256SUMS.txt is published)
- Silent Inno Setup upgrade (`/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`) for frozen Windows builds
- Clean `git pull --ff-only` update helper for source-checkout installs
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    from version import APP_VERSION, CHECKSUM_ASSET_NAME, GITHUB_REPO, INSTALLER_ASSET_NAME
except ImportError:
    from app.version import APP_VERSION, CHECKSUM_ASSET_NAME, GITHUB_REPO, INSTALLER_ASSET_NAME

TRUSTED_DOWNLOAD_HOSTS: frozenset[str] = frozenset(
    {
        "github.com",
        "api.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "github-releases.githubusercontent.com",
    }
)

_SEMVER_RE = re.compile(r"v?\s*(\d+)(?:\.(\d+))?(?:\.(\d+))?")


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    tag_name: str
    title: str
    notes: str
    html_url: str
    installer_url: str | None
    checksum_url: str | None
    asset_size: int = 0


def parse_semver(version_str: str) -> tuple[int, int, int]:
    """Parse a semantic version string such as 'v1.2.3' or '1.2' into a 3-int tuple."""
    m = _SEMVER_RE.search(str(version_str or "").strip())
    if not m:
        return (0, 0, 0)
    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    return parse_semver(latest) > parse_semver(current)


def is_trusted_download_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(str(url or "").strip())
    except Exception:
        return False
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    return host in TRUSTED_DOWNLOAD_HOSTS


def parse_sha256_sums(text: str, target_filename: str = INSTALLER_ASSET_NAME) -> str | None:
    """Extract lowercase 64-hex SHA-256 digest for target_filename from a SHA256SUMS.txt file."""
    target_low = target_filename.lower()
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        digest = parts[0].strip().lower()
        fname = parts[-1].lstrip("*").strip().replace("\\", "/").split("/")[-1].lower()
        if re.fullmatch(r"[0-9a-f]{64}", digest) and fname == target_low:
            return digest
    return None


def parse_release_payload(data: dict[str, Any]) -> ReleaseInfo | None:
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        return None
    ver = tag.lstrip("vV").strip() or tag
    html_url = str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases/tag/{tag}").strip()
    title = str(data.get("name") or tag).strip()
    notes = str(data.get("body") or "").strip()

    installer_url: str | None = None
    checksum_url: str | None = None
    asset_size = 0
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        dl = str(asset.get("browser_download_url") or "").strip()
        if not is_trusted_download_url(dl):
            continue
        if name.lower() == INSTALLER_ASSET_NAME.lower() or (installer_url is None and name.lower().endswith(".exe")):
            installer_url = dl
            asset_size = int(asset.get("size") or 0)
        elif name.lower() == CHECKSUM_ASSET_NAME.lower():
            checksum_url = dl

    return ReleaseInfo(
        version=ver,
        tag_name=tag,
        title=title,
        notes=notes,
        html_url=html_url,
        installer_url=installer_url,
        checksum_url=checksum_url,
        asset_size=asset_size,
    )


def fetch_latest_release(repo: str = GITHUB_REPO, timeout: float = 8.0) -> ReleaseInfo | None:
    """Query GitHub Releases API for the latest non-draft, non-prerelease version."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Antigravity-chan/{APP_VERSION}",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise RuntimeError(f"GitHub API 오류 (HTTP {exc.code})") from exc
    except Exception as exc:
        raise RuntimeError(f"업데이트 서버에 연결하지 못했습니다: {exc}") from exc

    if not isinstance(payload, dict):
        return None
    return parse_release_payload(payload)


def check_for_update(current_version: str = APP_VERSION, repo: str = GITHUB_REPO, timeout: float = 8.0) -> ReleaseInfo | None:
    """Return ReleaseInfo if a newer version is available on GitHub Releases, else None."""
    latest = fetch_latest_release(repo=repo, timeout=timeout)
    if latest is None:
        return None
    if is_newer_version(latest.version, current_version):
        return latest
    return None


def _fetch_expected_sha256(checksum_url: str, timeout: float = 15.0) -> str | None:
    if not is_trusted_download_url(checksum_url):
        raise ValueError(f"Untrusted checksum URL: {checksum_url}")
    req = urllib.request.Request(checksum_url, headers={"User-Agent": f"Antigravity-chan/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    return parse_sha256_sums(text, INSTALLER_ASSET_NAME)


def download_and_verify_installer(
    info: ReleaseInfo,
    dest_dir: Path | None = None,
    *,
    timeout: float = 120.0,
    progress_cb: Callable[[int, int], None] | None = None,
    min_bytes: int = 1024,
) -> Path:
    """
    Download AntigravityChanSetup.exe into dest_dir, verify PE magic & SHA-256 (when available),
    and return the verified installer path.
    """
    if not info.installer_url or not is_trusted_download_url(info.installer_url):
        raise ValueError("유효한 공식 설치파일 다운로드 URL을 찾을 수 없습니다.")

    expected_sha: str | None = None
    if info.checksum_url:
        expected_sha = _fetch_expected_sha256(info.checksum_url)

    out_dir = dest_dir if dest_dir is not None else (Path(tempfile.gettempdir()) / "AntigravityChanUpdates")
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", info.version)
    final_path = out_dir / f"AntigravityChanSetup-{safe_ver}.exe"
    part_path = out_dir / f"AntigravityChanSetup-{safe_ver}.exe.part"

    req = urllib.request.Request(info.installer_url, headers={"User-Agent": f"Antigravity-chan/{APP_VERSION}"})
    hasher = hashlib.sha256()
    downloaded = 0
    total = info.asset_size

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = resp.geturl()
            if not is_trusted_download_url(final_url):
                raise RuntimeError(f"신뢰할 수 없는 리다이렉트 호스트가 차단되었습니다: {final_url}")
            cl = resp.headers.get("Content-Length")
            if cl and cl.isdigit():
                total = int(cl)
            with part_path.open("wb") as fp:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fp.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)

        if downloaded < min_bytes:
            raise RuntimeError(f"다운로드된 설치파일 크기가 너무 작습니다 ({downloaded} bytes).")

        with part_path.open("rb") as fp:
            magic = fp.read(2)
        if magic != b"MZ":
            raise RuntimeError("다운로드된 파일이 올바른 Windows 실행파일(PE)이 아닙니다.")

        actual_sha = hasher.hexdigest().lower()
        if expected_sha and actual_sha != expected_sha:
            raise RuntimeError(f"SHA-256 무결성 검증 실패 (기대값: {expected_sha[:12]}…, 실제값: {actual_sha[:12]}…)")

        part_path.replace(final_path)
        return final_path
    except Exception:
        try:
            part_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise


def build_silent_installer_cmd(installer_path: Path) -> list[str]:
    return [
        str(installer_path),
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CLOSEAPPLICATIONS",
        "/RESTARTAPPLICATIONS",
    ]


def launch_windows_installer(installer_path: Path) -> subprocess.Popen:
    """Spawn the Inno Setup silent updater detached from the current process."""
    if sys.platform != "win32":
        raise RuntimeError("설치파일 자동 실행은 Windows에서만 지원됩니다.")
    cmd = build_silent_installer_cmd(installer_path)
    flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    return subprocess.Popen(cmd, creationflags=flags, close_fds=True)


def run_git_pull_update(repo_dir: Path, branch: str = "main") -> tuple[bool, str]:
    """Fast-forward update for local git-clone source installs."""
    if not (repo_dir / ".git").exists():
        return False, "Git 저장소 폴더가 아닙니다."
    try:
        res = subprocess.run(
            ["git", "pull", "--ff-only", "origin", branch],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=30,
        )
        out = (res.stdout or res.stderr or "").strip()
        if res.returncode != 0:
            return False, f"git pull 실패: {out[:240]}"
        return True, out or "최신 코드로 업데이트되었습니다."
    except Exception as exc:
        return False, f"git 실행 오류: {exc}"
