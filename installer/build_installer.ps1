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

Write-Host "[2/2] Compiling Inno Setup installer with $Iscc ..."
& $Iscc (Join-Path $PSScriptRoot "AntigravityChan.iss")
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }

$SetupExe = Join-Path $Root "dist\AntigravityChanSetup.exe"
$SizeMB = [math]::Round((Get-Item $SetupExe).Length / 1MB, 1)
Write-Host "[OK] Built $SetupExe ($SizeMB MB)"
