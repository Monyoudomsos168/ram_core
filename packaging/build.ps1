<#
.SYNOPSIS
    Build the RamCore Windows executable.

.DESCRIPTION
    Regenerates the icon, runs PyInstaller against packaging/RamCore.spec, and
    smoke-tests the result. Produces dist/RamCore/RamCore.exe by default.

.PARAMETER OneFile
    Build a single self-contained RamCore.exe instead of a folder. Slower to
    start, and slower still when spawning many CPU workers, but easier to hand
    to someone as one file.

.PARAMETER Clean
    Delete build/ and dist/ before building.

.EXAMPLE
    .\packaging\build.ps1
    .\packaging\build.ps1 -OneFile -Clean
#>
[CmdletBinding()]
param(
    [switch]$OneFile,
    [switch]$Clean
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "RamCore build" -ForegroundColor Cyan
Write-Host "  project root : $root"

# --- checks ---------------------------------------------------------------
try { $null = Get-Command python -ErrorAction Stop }
catch { throw "python was not found on PATH." }

# Native commands: check $LASTEXITCODE, not $?. Windows PowerShell turns any
# stderr output from an .exe into an error record and clears $?, even when the
# process exited 0 — and PyInstaller logs its whole progress to stderr.
python -c "import PyInstaller"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller is not installed. Run: pip install pyinstaller" }

python -c "import PySide6"
if ($LASTEXITCODE -ne 0) { throw "PySide6 is not installed. Run: pip install PySide6" }

# --- clean ----------------------------------------------------------------
if ($Clean) {
    foreach ($dir in @('build', 'dist')) {
        if (Test-Path $dir) {
            Write-Host "  cleaning     : $dir"
            Remove-Item $dir -Recurse -Force
        }
    }
}

# --- icon -----------------------------------------------------------------
Write-Host "  icon         : generating packaging\ramcore.ico"
python packaging\make_icon.py
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed." }

# --- build ----------------------------------------------------------------
if ($OneFile) {
    $env:ONEFILE = '1'
    Write-Host "  mode         : one-file" -ForegroundColor Yellow
} else {
    Remove-Item Env:\ONEFILE -ErrorAction SilentlyContinue
    Write-Host "  mode         : one-dir"
}

# Invoked as a module: the pyinstaller.exe shim lives in a Scripts directory
# that is often absent from PATH, while -m always resolves.
Write-Host "  running      : python -m PyInstaller" -ForegroundColor Cyan
python -m PyInstaller packaging\RamCore.spec --noconfirm --distpath dist --workpath build
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

# --- verify ---------------------------------------------------------------
$exe = if ($OneFile) { 'dist\RamCore.exe' } else { 'dist\RamCore\RamCore.exe' }
if (-not (Test-Path $exe)) { throw "Expected $exe but it was not produced." }

$size = (Get-Item $exe).Length / 1MB
Write-Host ""
Write-Host "Built $exe ($([math]::Round($size,1)) MB)" -ForegroundColor Green
if (-not $OneFile) {
    $total = (Get-ChildItem dist\RamCore -Recurse | Measure-Object -Property Length -Sum).Sum / 1MB
    Write-Host "Distribution folder total: $([math]::Round($total,1)) MB"
    Write-Host "Ship the whole dist\RamCore folder (zip it), not just the .exe."
}
Write-Host ""
Write-Host "Smoke-test it before shipping:" -ForegroundColor Cyan
Write-Host "  $exe"
