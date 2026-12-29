param(
    [string]$AdbPath = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe",
    [string]$RemoteAppDir = "/home/arduino/ArduinoApps/agnirakshak",
    [switch]$SetDefault
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path $AdbPath)) { $AdbPath = "adb" }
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
& $AdbPath shell "mkdir -p $RemoteAppDir $RemoteAppDir/models /home/arduino/.arduino-bricks/ei-models"
& $AdbPath push "$AppRoot\app.yaml" "$RemoteAppDir/app.yaml"
& $AdbPath push "$AppRoot\sketch" "$RemoteAppDir/"
& $AdbPath push "$AppRoot\python" "$RemoteAppDir/"
if (Test-Path "$AppRoot\models\sensors_mlp.json") {
    & $AdbPath push "$AppRoot\models\sensors_mlp.json" "$RemoteAppDir/models/sensors_mlp.json"
}

$VisionEim = Join-Path $AppRoot "models\vision.eim"
if (Test-Path $VisionEim) {
    Write-Host "=== 3b. Deploying vision.eim to UNO Q Edge Impulse Runner (:1338) ===" -ForegroundColor Cyan
    & $AdbPath push $VisionEim "/home/arduino/.arduino-bricks/ei-models/vision.eim"
    & $AdbPath shell "chmod +x /home/arduino/.arduino-bricks/ei-models/vision.eim && docker rm -f agni-ei-vision 2>/dev/null || true && docker run -d --name agni-ei-vision --restart unless-stopped -p 1338:1337 -v /home/arduino/.arduino-bricks/ei-models:/ei-models ghcr.io/arduino/app-bricks/ei-models-runner:0.12.1 --model-file /ei-models/vision.eim --run-http-server 1337 --dont-print-predictions"
}

$SensorsEim = Join-Path $AppRoot "models\sensors.eim"
if (Test-Path $SensorsEim) {
    Write-Host "=== 3c. Deploying sensors.eim to UNO Q Edge Impulse Runner (:1339) ===" -ForegroundColor Cyan
    & $AdbPath push $SensorsEim "/home/arduino/.arduino-bricks/ei-models/sensors.eim"
    & $AdbPath shell "chmod +x /home/arduino/.arduino-bricks/ei-models/sensors.eim && docker rm -f agni-ei-sensors 2>/dev/null || true && docker run -d --name agni-ei-sensors --restart unless-stopped -p 1339:1337 -v /home/arduino/.arduino-bricks/ei-models:/ei-models ghcr.io/arduino/app-bricks/ei-models-runner:0.12.1 --model-file /ei-models/sensors.eim --run-http-server 1337 --dont-print-predictions"
}

Write-Host "=== 4. Compiling & Starting App on UNO Q ===" -ForegroundColor Cyan
& $AdbPath shell "arduino-app-cli app stop user:agnirakshak 2>/dev/null || true"
& $AdbPath shell "arduino-app-cli app restart user:agnirakshak"

if ($SetDefault) {
    Write-Host "=== 5. Enabling Auto-Start Default App on UNO Q Boot ===" -ForegroundColor Cyan
    & $AdbPath shell "arduino-app-cli properties set default user:agnirakshak"
}

Write-Host "=== Done! Checking status & UNO Q LAN IP ===" -ForegroundColor Green
& $AdbPath shell "arduino-app-cli app list | grep agnirakshak || true; ip -4 addr show wlan0 | grep inet || true"
