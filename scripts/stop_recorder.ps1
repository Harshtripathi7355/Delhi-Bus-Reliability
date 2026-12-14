$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root "data\recorder.pid"
if (-not (Test-Path $pidFile)) { Write-Output "no pid file"; exit 0 }
$id = Get-Content $pidFile
Stop-Process -Id $id -ErrorAction SilentlyContinue
Remove-Item $pidFile
Write-Output "stopped recorder pid $id"
