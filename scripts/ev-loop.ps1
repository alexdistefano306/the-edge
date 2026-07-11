# ev-loop.ps1 - hourly in-session publish loop for the DK-enriched EV board.
#
# WHY THIS EXISTS: a Windows Scheduled Task time-trigger runs in Session 0
# (non-interactive, no desktop), where Camoufox/Firefox hangs on launch and never
# returns. This loop is launched from the Startup folder at login, so it runs in
# the user's INTERACTIVE session (Session 1) where the browser works. It calls
# scripts\run-ev-local.ps1 once, then sleeps an hour, forever. Stops naturally at
# logout/shutdown; GitHub CI is the fallback while the PC is off.
#
# Single-instance: a named mutex prevents a second copy if login fires twice.
$ErrorActionPreference = 'Continue'

$mutex = New-Object System.Threading.Mutex($false, 'Local\TheEdgeEvLoop')
if (-not $mutex.WaitOne(0)) { exit 0 }   # another loop is already running

$repo    = Split-Path -Parent $PSScriptRoot
$wrapper = Join-Path $repo 'scripts\run-ev-local.ps1'
$logDir  = Join-Path $env:LOCALAPPDATA 'TheEdge'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$loopLog = Join-Path $logDir 'ev-loop.log'
function LL($m) { "$(Get-Date -Format o)  $m" | Add-Content -Path $loopLog -Encoding utf8 }

LL ("loop start pid={0} sessionId={1} interactive={2}" -f `
    $PID, (Get-Process -Id $PID).SessionId, [Environment]::UserInteractive)

while ($true) {
    try {
        LL 'iteration: launching run-ev-local.ps1'
        $p = Start-Process -FilePath 'powershell.exe' `
                -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"{0}"' -f $wrapper) `
                -WindowStyle Hidden -Wait -PassThru
        LL ("iteration done exit={0}" -f $p.ExitCode)
    }
    catch {
        LL ("iteration ERROR: {0}" -f $_)
    }
    Start-Sleep -Seconds 3600
}
