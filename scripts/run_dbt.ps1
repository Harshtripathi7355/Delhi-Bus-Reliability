# Run a dbt command in the dbt environment, e.g. scripts\run_dbt.ps1 build
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path "$root\.venv-dbt")) { & "$PSScriptRoot\setup_dbt.ps1" }
Push-Location "$root\analytics\dbt"
$env:DBT_TARGET_PATH = "../../data/dbt_target"
try { & "$root\.venv-dbt\Scripts\dbt.exe" @args --profiles-dir . } finally { Pop-Location }
