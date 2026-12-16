#!/usr/bin/env bash
# See scripts/setup_dbt.ps1 for why dbt gets its own environment.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
uv venv .venv-dbt --python 3.12
uv pip install --python .venv-dbt -r analytics/dbt/requirements.txt
cd analytics/dbt
DBT_TARGET_PATH=../../data/dbt_target "$root/.venv-dbt/bin/dbt" deps --profiles-dir .
echo "dbt ready."
