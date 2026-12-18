$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$pyinstaller = Join-Path $root ".venv\Scripts\pyinstaller.exe"
$iscc = $env:INNO_SETUP_COMPILER

if (-not $iscc) {
    $isccCommand = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($isccCommand) {
        $iscc = $isccCommand.Source
    }
}

if (-not $iscc) {
    $commonLocations = @(
        "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 7\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $iscc = $commonLocations | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if (-not (Test-Path $pyinstaller)) {
    throw "PyInstaller was not found at $pyinstaller"
}
if (-not $iscc) {
    throw "Inno Setup Compiler (ISCC.exe) was not found. Set INNO_SETUP_COMPILER or install Inno Setup 6 or 7."
}

Push-Location $root
try {
    & $pyinstaller --clean --noconfirm AutoShutdown.spec
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE"
    }

    & $iscc (Join-Path $root "dist\AutoShutdown.iss")
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup failed with exit code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}
