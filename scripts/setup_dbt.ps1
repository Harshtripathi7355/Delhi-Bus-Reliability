# dbt lives in its own environment: dbt-core needs protobuf 4.x/6.x while
# gtfs-realtime-bindings needs 7.x, so the two cannot share a venv. duckdb is pinned to
# the same major version on both sides, so they read the same warehouse file.
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:UV_CACHE_DIR = "D:/Harsh Tripathi/.uv-cache"
uv venv .venv-dbt --python 3.12
uv pip install --python .venv-dbt -r analytics/dbt/requirements.txt
Push-Location analytics/dbt
$env:DBT_TARGET_PATH = "../../data/dbt_target"
& "$root\.venv-dbt\Scripts\dbt.exe" deps --profiles-dir .
Pop-Location
Write-Output "dbt ready. Build with: scripts\run_dbt.ps1 build"
