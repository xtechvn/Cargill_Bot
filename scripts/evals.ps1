# Chạy evals (UTF-8 BOM)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (Get-Command uv -ErrorAction SilentlyContinue) {
  uv run python evals/run_evals.py
} else {
  python evals/run_evals.py
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
