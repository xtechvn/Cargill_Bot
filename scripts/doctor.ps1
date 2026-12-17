# Kiểm tra môi trường / CMS / LLM (không sửa file) — UTF-8 BOM
# .\scripts\doctor.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (Get-Command uv -ErrorAction SilentlyContinue) {
  uv run cuong-agent doctor @args
} else {
  python -m cuong_agent.cli doctor @args
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
