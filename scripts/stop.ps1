# Stops the arcade that scripts\start.ps1 started: exactly the process ids listed in var\arcade.pids, with their
# child processes, and then removes that file. It never stops any other process.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root "var\arcade.pids"

if (-not (Test-Path $pidFile)) { Write-Host "var\arcade.pids not found: nothing to stop."; exit 0 }
foreach ($line in Get-Content $pidFile) {
    $id = $line.Trim()
    if ($id -notmatch '^\d+$') { continue }
    & taskkill /PID $id /T /F 2>$null | Out-Null
    Write-Host "Stopped process $id and its children (if it was still running)."
}
Remove-Item $pidFile
Write-Host "Done. Containers, if any, keep running: docker compose down stops them."
