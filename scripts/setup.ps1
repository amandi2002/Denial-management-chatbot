# One-time local setup (Windows PowerShell). Run from the project root:  .\scripts\setup.ps1
# Creates .venv, installs pinned Python deps, installs frontend deps, creates .env and seeds SYNTHETIC data.
# It does NOT download Ollama models; run `ollama pull qwen3.5:4b` and `ollama pull bge-m3` yourself.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .venv)) {
    $py = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
    & $py -m venv .venv
}
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($args -contains "-Optional") { .\.venv\Scripts\python.exe -m pip install -r requirements-optional.txt }

if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env from .env.example" }

Push-Location frontend
npm install --no-fund --no-audit
Pop-Location

.\.venv\Scripts\python.exe scripts\seed_demo.py
.\.venv\Scripts\python.exe scripts\check_environment.py
Write-Host "`nSetup complete. Start everything with start.cmd"
