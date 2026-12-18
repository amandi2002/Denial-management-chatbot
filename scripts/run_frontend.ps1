# Start the Vite dev server on http://127.0.0.1:5173 (proxies /api to the local backend).
Set-Location (Join-Path (Split-Path $PSScriptRoot -Parent) "frontend")
npm run dev
