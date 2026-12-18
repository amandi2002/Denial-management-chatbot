# Start the FastAPI backend bound to localhost only.  .\scripts\run_backend.ps1 [-Reload]
param([switch]$Reload)
Set-Location (Split-Path $PSScriptRoot -Parent)
$port = if ($env:API_PORT) { $env:API_PORT } else { "8000" }
$extra = @()
if ($Reload) { $extra += "--reload" }
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port $port --no-access-log @extra
