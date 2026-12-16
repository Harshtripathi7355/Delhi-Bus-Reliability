# Start the raw GTFS-RT recorder in the background (hidden window). Survives closing the terminal,
# not a reboot or sleep. Stop it with scripts/stop_recorder.ps1.
# Prometheus metrics are served on http://localhost:9108/metrics.
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$pidFile = Join-Path $root "data\recorder.pid"
if ((Test-Path $pidFile) -and (Get-Process -Id (Get-Content $pidFile) -ErrorAction SilentlyContinue)) {
    Write-Output "recorder already running, pid $(Get-Content $pidFile)"; exit 0
}
New-Item -ItemType Directory -Force (Join-Path $root "data\logs") | Out-Null
$p = Start-Process -FilePath (Join-Path $root ".venv\Scripts\python.exe") `
    -ArgumentList "-m","ingest.recorder","--log-file","data\logs\recorder.log","--metrics-port","9108" `
    -WorkingDirectory $root -WindowStyle Hidden -PassThru `
    -RedirectStandardError (Join-Path $root "data\logs\recorder.stderr.log")
$p.Id | Out-File -Encoding ascii $pidFile
Write-Output "recorder started, pid $($p.Id)"
