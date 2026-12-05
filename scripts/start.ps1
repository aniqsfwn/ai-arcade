# Starts the whole arcade on Windows: the gateway, the three game services and the web app, each as a background
# process with its output in var\logs\<name>.log (and <name>.err.log). Process ids go to var\arcade.pids.
# Run scripts\setup.ps1 once first. Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1 [-NoBrowser]
# Stop everything it started with scripts\stop.ps1.
param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$logs = Join-Path $root "var\logs"
$pidFile = Join-Path $root "var\arcade.pids"

$services = @(
    @{ Name = "gateway"; Dir = "gateway";       Port = 8300 },
    @{ Name = "mystery"; Dir = "games\mystery"; Port = 8301 },
    @{ Name = "kitchen"; Dir = "games\kitchen"; Port = 8302 },
    @{ Name = "quiz";    Dir = "games\quiz";    Port = 8303 }
)

if (-not (Test-Path (Join-Path $root ".env"))) { Write-Host "No .env file. Run scripts\setup.ps1 first."; exit 1 }
foreach ($s in $services) {
    if (-not (Test-Path (Join-Path $root "$($s.Dir)\.venv\Scripts\python.exe"))) {
        Write-Host "No virtual environment for $($s.Name). Run scripts\setup.ps1 first."; exit 1
    }
}
if (Test-Path $pidFile) { Write-Host "var\arcade.pids exists: the arcade may already be running. Run scripts\stop.ps1 first."; exit 1 }
foreach ($port in (@($services | ForEach-Object { $_.Port }) + 3100)) {
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
        Write-Host "Port $port is already in use. Stop whatever uses it, then try again."; exit 1
    }
}

New-Item -ItemType Directory -Force $logs | Out-Null
$started = @()   # @{ Name; Id }

function Start-Part($name, $file, $arguments, $workDir) {
    $out = Join-Path $logs "$name.log"
    $err = Join-Path $logs "$name.err.log"
    $p = Start-Process -FilePath $file -ArgumentList $arguments -WorkingDirectory $workDir -WindowStyle Hidden `
        -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
    $script:started += @{ Name = $name; Id = $p.Id }
    Add-Content -Path $pidFile -Value $p.Id
}

function Stop-Started {
    foreach ($part in $script:started) { & taskkill /PID $part.Id /T /F 2>$null | Out-Null }
    Remove-Item $pidFile -ErrorAction SilentlyContinue
}

function Show-LogTail($name) {
    foreach ($suffix in @(".log", ".err.log")) {
        $path = Join-Path $logs "$name$suffix"
        if (Test-Path $path) { Write-Host "--- $name$suffix"; Get-Content $path -Tail 15 | ForEach-Object { Write-Host $_ } }
    }
}

function Test-Url($url) {
    try { return ((Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3).StatusCode -lt 500) } catch { return $false }
}

if (Get-Command docker -ErrorAction SilentlyContinue) {
    & docker info *> $null
    if ($LASTEXITCODE -eq 0) { Write-Host "Docker is running. PostgreSQL, Redis and the mailbox come from: docker compose up -d postgres redis mailpit" }
}

New-Item -ItemType File -Force $pidFile | Out-Null
Clear-Content $pidFile
foreach ($s in $services) {
    $dir = Join-Path $root $s.Dir
    Start-Part $s.Name (Join-Path $dir ".venv\Scripts\python.exe") "-m app" $dir
    Write-Host "Started $($s.Name) on port $($s.Port)."
}

# The built web server does not read .env, so pass on the NUXT_ settings that have a value.
Get-Content (Join-Path $root ".env") | ForEach-Object {
    if ($_ -match '^(NUXT_[A-Z_]+)=(.+)$') { Set-Item -Path "Env:$($Matches[1])" -Value $Matches[2].Trim().Trim('"') }
}
$webDir = Join-Path $root "web"
if (Test-Path (Join-Path $webDir ".output\server\index.mjs")) {
    $env:PORT = "3100"; $env:HOST = "127.0.0.1"
    Start-Part "web" "node" ".output/server/index.mjs" $webDir
    $pageUrl = "http://localhost:3100"
    Write-Host "Started web on port 3100 (built server, web\.output)."
} else {
    $npm = (Get-Command npm.cmd).Source
    Start-Part "web" $npm "run dev" $webDir
    $pageUrl = "http://localhost:3100"
    Write-Host "Started web on port 3100 (npm run dev; there is no build in web\.output)."
}

Write-Host "Waiting up to 60 seconds for the gateway and the page..."
$deadline = (Get-Date).AddSeconds(60)
$gatewayUp = $false; $pageUp = $false
while ((Get-Date) -lt $deadline -and -not ($gatewayUp -and $pageUp)) {
    if (-not $gatewayUp) { $gatewayUp = Test-Url "http://127.0.0.1:8300/api/health" }
    if (-not $pageUp) { $pageUp = Test-Url $pageUrl }
    $dead = $started | Where-Object { -not (Get-Process -Id $_.Id -ErrorAction SilentlyContinue) }
    if ($dead) { break }
    Start-Sleep -Seconds 1
}

$failed = @()
foreach ($part in $started) { if (-not (Get-Process -Id $part.Id -ErrorAction SilentlyContinue)) { $failed += $part.Name } }
if (-not $gatewayUp -and $failed -notcontains "gateway") { $failed += "gateway" }
if (-not $pageUp -and $failed -notcontains "web") { $failed += "web" }
if ($failed.Count -gt 0) {
    Write-Host "These parts did not come up: $($failed -join ', ')"
    foreach ($name in $failed) { Show-LogTail $name }
    Stop-Started
    Write-Host "Stopped everything this script started."
    exit 1
}

Write-Host "The arcade is running: $pageUrl"
Write-Host "Logs are in var\logs. Stop it with: powershell -ExecutionPolicy Bypass -File scripts\stop.ps1"
if (-not $NoBrowser) { Start-Process $pageUrl }
