$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = "C:\laragon\bin\python\python-3.13\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}

Write-Host "Starting Virtual AI Office..." -ForegroundColor Cyan

# Start FastAPI backend in a new window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root'; & '$Python' -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000"

# Start Vite frontend in a new window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root\frontend'; npm.cmd run dev -- --port 5173"

Start-Sleep -Seconds 3
Start-Process "http://localhost:5173"
Write-Host "Virtual AI Office launched at http://localhost:5173 (API: http://localhost:8000)" -ForegroundColor Green
