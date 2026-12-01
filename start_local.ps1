$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

# Locate uv executable
$uvCmd = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uvCmd) {
    $pkgUv = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv*" -Recurse -Filter "uv.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($pkgUv) { $uvCmd = $pkgUv.FullName }
}
if (-not $uvCmd) {
    Write-Error "未找到 uv，请先确认已安装 astral-sh.uv"
}

# Build frontend static bundle if missing
if (-not (Test-Path "$Root\frontend\dist\index.html")) {
    Write-Host "[1/2] 正在构建前端看板静态资源..." -ForegroundColor Cyan
    Push-Location "$Root\frontend"
    npm run build
    Pop-Location
}

Write-Host "[2/2] 正在启动校园信息聚合助手 -> http://127.0.0.1:8000" -ForegroundColor Green
Start-Job -ScriptBlock { Start-Sleep -Seconds 2; Start-Process "http://127.0.0.1:8000" } | Out-Null

Set-Location "$Root\backend"
& $uvCmd run uvicorn app.main:app --host 127.0.0.1 --port 8000
