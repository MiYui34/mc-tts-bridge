#Requires -Version 5.1
<#
.SYNOPSIS
  Install MC-TTS-Bridge Python deps on Windows and optionally register NSSM service.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\deploy\install-windows.ps1
  powershell -ExecutionPolicy Bypass -File .\deploy\install-windows.ps1 -RegisterService -NssmPath C:\nssm\nssm.exe
#>
param(
  [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
  [switch]$RegisterService,
  [string]$NssmPath = "nssm",
  [string]$ServiceName = "MC-TTS-Bridge",
  [string]$BindHost = "127.0.0.1",
  [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$App = Join-Path $RepoRoot "Python-Backend"
Set-Location $App

Write-Host "==> App: $App"

$py = $null
foreach ($c in @("py -3.12", "py -3.11", "py -3.10", "python")) {
  try {
    $ver = Invoke-Expression "$c -c `"import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')`""
    if ([version]$ver -ge [version]"3.10") {
      $py = $c
      Write-Host "==> Using $c ($ver)"
      break
    }
  } catch {}
}
if (-not $py) { throw "Need Python 3.10+" }

if (-not (Test-Path ".\.venv")) {
  Invoke-Expression "$py -m venv .venv"
}

$pip = ".\.venv\Scripts\pip.exe"
$python = ".\.venv\Scripts\python.exe"
& $pip install -U pip
& $pip install -r requirements.txt
& $python -m playwright install chromium

if (-not (Test-Path ".\config.json")) {
  Copy-Item ".\config.example.json" ".\config.json"
  Write-Host "!! Wrote config.json — edit secrets before production use"
}

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  Write-Warning "ffmpeg not found on PATH"
}

if ($RegisterService) {
  $uvicorn = Join-Path $App ".venv\Scripts\uvicorn.exe"
  if (-not (Test-Path $uvicorn)) { throw "uvicorn.exe missing" }
  & $NssmPath install $ServiceName $uvicorn
  & $NssmPath set $ServiceName AppDirectory $App
  & $NssmPath set $ServiceName AppParameters "main:app --host $BindHost --port $Port --workers 1"
  & $NssmPath set $ServiceName AppEnvironmentExtra "PYTHONUNBUFFERED=1"
  & $NssmPath set $ServiceName Start SERVICE_AUTO_START
  & $NssmPath start $ServiceName
  Write-Host "==> Service $ServiceName started"
}

Write-Host "Done. Next: configure Caddy/Nginx — see deploy/WINDOWS.md"
