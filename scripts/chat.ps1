# Chat CLI trên Windows (UTF-8 BOM)
# .\scripts\chat.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (Get-Command uv -ErrorAction SilentlyContinue) {
  uv run cuong-agent chat
} else {
  python -m cuong_agent.cli chat
}
