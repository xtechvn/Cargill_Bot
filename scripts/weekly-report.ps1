# Báo cáo tuần câu hỏi chưa trả lời (markdown tiếng Việt) — UTF-8 BOM
# Usage:
#   .\scripts\weekly-report.ps1 -From 2026-12-01T00:00:00+00:00 -To 2026-12-08T00:00:00+00:00
#   .\scripts\weekly-report.ps1 -From ... -To ... -Out report.md

param(
    [Parameter(Mandatory = $true)][string]$From,
    [Parameter(Mandatory = $true)][string]$To,
    [string]$Db = "data/unanswered.sqlite",
    [string]$Out = ""
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$argsList = @(
    "run", "python", "-m", "cuong_agent.unanswered",
    "--from", $From,
    "--to", $To,
    "--db", $Db
)
if ($Out) {
    $argsList += @("-o", $Out)
}

& uv @argsList
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
