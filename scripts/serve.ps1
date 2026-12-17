# Chạy FastAPI + UI trên Windows (UTF-8 BOM)
# .\scripts\serve.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (Get-Command uv -ErrorAction SilentlyContinue) {
  uv run cuong-agent serve
} else {
  python -m cuong_agent.cli serve
}
