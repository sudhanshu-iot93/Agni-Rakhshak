# Launches Project AgniRakshak Simulator Backend (:8085) + React Web Dashboard (:5173)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "Starting Project AgniRakshak UNO Q Simulator (:8085)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\firmware\unoq_agnirakshak\python'; python main.py --simulate --port 8085"

Write-Host "Starting React Web Dashboard (:5173)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\apps\web-dashboard'; npm run dev"

Start-Sleep -Seconds 3
Start-Process "http://localhost:5173/"
