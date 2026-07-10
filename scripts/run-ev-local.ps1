# run-ev-local.ps1 - hands-off local DK-enriched EV publish (run by the
# TheEdge-EV-Local Scheduled Task, hourly, while the user is logged on).
#
# Builds ev_board.json with all 5 sources INCLUDING DraftKings (Camoufox stealth
# browser on this residential IP - the only thing GitHub CI can't do), then
# publishes it to Vercel Blob so the deployed dashboard shows DK without any
# manual step. Free: no proxies, no paid APIs. See edge/ev_run_local.py.
#
# Safety: the BLOB token is read from dashboard/.env.local and never printed or
# logged. TLS verification is never disabled.
$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent $PSScriptRoot          # scripts\.. = repo root
Set-Location $repo

$logDir = Join-Path $env:LOCALAPPDATA 'TheEdge'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir 'ev-local.log'
function Log($m) { "$(Get-Date -Format o)  $m" | Add-Content -Path $log -Encoding utf8 }

# --- load BLOB_READ_WRITE_TOKEN from dashboard/.env.local (never echo it) ---
$envFile = Join-Path $repo 'dashboard\.env.local'
$token = $null
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile) {
        if ($line -match '^\s*BLOB_READ_WRITE_TOKEN\s*=\s*(.+?)\s*$') {
            $token = $Matches[1].Trim().Trim('"').Trim("'")
        }
    }
}
if (-not $token) { Log 'ERROR: BLOB_READ_WRITE_TOKEN not found in dashboard/.env.local; aborting.'; exit 1 }
$env:BLOB_READ_WRITE_TOKEN = $token

$py = 'C:\Users\Alex\AppData\Local\Python\pythoncore-3.14-64\python.exe'
if (-not (Test-Path $py)) { $py = (Get-Command python).Source }

Log '=== run start ==='

# 1) Build the DK-enriched board (Camoufox fetch ~45s). Its match-failure guardrail
#    exits nonzero on key drift; in that case do NOT publish a broken board.
& $py -m edge.ev_run_local *>> $log
$buildCode = $LASTEXITCODE
if ($buildCode -ne 0) { Log "ev_run_local exited $buildCode; NOT publishing."; exit $buildCode }

# 2) Publish ev_board.json to Vercel Blob (same path CI uses; local board is the
#    5-source superset, CI stays the fallback when this PC is off).
& node scripts\publish-ev-blob.mjs *>> $log
$pubCode = $LASTEXITCODE
Log "publish exit $pubCode"
Log '=== run end ==='
exit $pubCode
