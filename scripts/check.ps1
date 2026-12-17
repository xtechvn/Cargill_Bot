# PowerShell 5: thay cho `make check` (UTF-8 BOM)
# Chạy từ thư mục gốc repo:  .\scripts\check.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (Get-Command uv -ErrorAction SilentlyContinue) {
  uv sync --all-extras
  uv run python scripts/check.py
} else {
  python -m pip install -e ".[dev]"
  python scripts/check.py
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
