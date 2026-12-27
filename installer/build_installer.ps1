$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PyInstaller = Join-Path $Root ".venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $PyInstaller)) {
    $Cmd = Get-Command pyinstaller -ErrorAction SilentlyContinue
    if ($Cmd) { $PyInstaller = $Cmd.Source }
    else { throw "PyInstaller not found. Run: pip install -r requirements.txt" }
}

Write-Host "[1/2] Building PyInstaller bundle..."
& $PyInstaller --noconfirm --clean (Join-Path $PSScriptRoot "antigravity_chan.spec") --distpath (Join-Path $Root "dist") --workpath (Join-Path $Root "build")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

$IsccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { throw "Inno Setup 6 (ISCC.exe) not found." }

$VersionFile = Join-Path $Root "app\version.py"
$AppVersion = "1.1.0"
if (Test-Path $VersionFile) {
    $Match = Select-String -Path $VersionFile -Pattern 'APP_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($Match) { $AppVersion = $Match.Matches[0].Groups[1].Value }
}

Write-Host "[2/3] Compiling Inno Setup installer v$AppVersion with $Iscc ..."
& $Iscc "/DMyAppVersion=$AppVersion" (Join-Path $PSScriptRoot "AntigravityChan.iss")
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }

$SetupExe = Join-Path $Root "dist\AntigravityChanSetup.exe"
$SizeMB = [math]::Round((Get-Item $SetupExe).Length / 1MB, 1)

Write-Host "[3/3] Generating SHA256SUMS.txt ..."
$Hash = (Get-FileHash -Path $SetupExe -Algorithm SHA256).Hash.ToLowerInvariant()
$SumsPath = Join-Path $Root "dist\SHA256SUMS.txt"
"$Hash  AntigravityChanSetup.exe" | Set-Content -Path $SumsPath -Encoding ascii
Write-Host "[OK] Built $SetupExe ($SizeMB MB, SHA256=$Hash)"
