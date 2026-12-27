param(
    [string]$AdbPath = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe",
    [string]$RemoteAppDir = "/home/arduino/ArduinoApps/agnirakshak",
    [switch]$SetDefault
)

$ErrorActionPreference = "Stop"
$AppRoot = Split-Path -Parent $PSScriptRoot
$WebRoot = Join-Path (Split-Path -Parent (Split-Path -Parent $AppRoot)) "apps\web-dashboard"

Write-Host "=== 1. Rebuilding React UI & bundling into UNO Q static_ui ===" -ForegroundColor Cyan
if (Test-Path (Join-Path $WebRoot "package.json")) {
    Push-Location $WebRoot
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "Web UI build failed." }
    Pop-Location

    $StaticDest = Join-Path $AppRoot "python\static_ui"
    if (Test-Path $StaticDest) { Remove-Item $StaticDest -Recurse -Force }
    Copy-Item (Join-Path $WebRoot "dist") $StaticDest -Recurse -Force
}

Write-Host "=== 2. Checking Arduino UNO Q ADB connection ===" -ForegroundColor Cyan
& $AdbPath devices

Write-Host "=== 3. Uploading Project AgniRakshak to $RemoteAppDir ===" -ForegroundColor Cyan
& $AdbPath shell "mkdir -p $RemoteAppDir"
& $AdbPath push "$AppRoot\app.yaml" "$RemoteAppDir/app.yaml"
& $AdbPath push "$AppRoot\sketch" "$RemoteAppDir/"
& $AdbPath push "$AppRoot\python" "$RemoteAppDir/"
& $AdbPath shell "rm -f $RemoteAppDir/python/agnirakshak_logs.db"

Write-Host "=== 4. Compiling & Starting App on UNO Q ===" -ForegroundColor Cyan
& $AdbPath shell "arduino-app-cli app stop user:agnirakshak 2>/dev/null || true"
& $AdbPath shell "arduino-app-cli app restart user:agnirakshak"

if ($SetDefault) {
    Write-Host "=== 5. Enabling Auto-Start Default App on UNO Q Boot ===" -ForegroundColor Cyan
    & $AdbPath shell "arduino-app-cli properties set default user:agnirakshak"
}

Write-Host "=== Done! Checking status & UNO Q LAN IP ===" -ForegroundColor Green
& $AdbPath shell "arduino-app-cli app list | grep agnirakshak || true; ip -4 addr show wlan0 | grep inet || true"
