# Developer setup on Windows: one Python 3.12 virtual environment per service.
# Run from the repository root:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$services = @(
    @{ Path = "gateway";       Requirements = "requirements-dev.txt" },
    @{ Path = "games\mystery"; Requirements = "requirements.txt" },
    @{ Path = "games\kitchen"; Requirements = "requirements.txt" },
    @{ Path = "games\quiz";    Requirements = "requirements.txt" }
)
$useUv = [bool](Get-Command uv -ErrorAction SilentlyContinue)

foreach ($service in $services) {
    $dir = Join-Path $root $service.Path
    if (-not (Test-Path (Join-Path $dir $service.Requirements))) { continue }
    Write-Host "== $($service.Path)"
    $python = Join-Path $dir ".venv\Scripts\python.exe"
    if ($useUv) {
        uv venv --python 3.12 (Join-Path $dir ".venv") --allow-existing -q
        uv pip install --python $python -r (Join-Path $dir $service.Requirements) -q
    } else {
        if (-not (Test-Path $python)) { py -3.12 -m venv (Join-Path $dir ".venv") }
        & $python -m pip install --quiet --upgrade pip
        & $python -m pip install --quiet -r (Join-Path $dir $service.Requirements)
    }
}

$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) {
    # A new .env gets its own random secrets, so the system can start on the practice model with nothing typed in.
    # 32 random bytes each, written as hex so the database password is safe inside an address.
    function New-Secret {
        $bytes = New-Object byte[] 32
        [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        return -join ($bytes | ForEach-Object { $_.ToString("x2") })
    }
    $lines = Get-Content (Join-Path $root ".env.example") | ForEach-Object {
        if ($_ -match '^(JWT_SECRET|INTERNAL_SECRET|POSTGRES_PASSWORD)=\s*$') { "$($Matches[1])=$(New-Secret)" }
        elseif ($_ -match '^LLM_PROVIDER=\s*$') { "LLM_PROVIDER=fake" }
        elseif ($_ -match '^APP_BASE_URL=\s*$') { "APP_BASE_URL=http://localhost:3100" }
        # A name with no value would replace the code's default with nothing and stop the service at start,
        # so every other empty name is written as a comment: remove the "# " and add a value to set it.
        elseif ($_ -match '^[A-Z0-9_]+=\s*$') { "# $_" }
        else { $_ }
    }
    [System.IO.File]::WriteAllLines($envFile, $lines)
    Write-Host "Created .env from .env.example with new random secrets and LLM_PROVIDER=fake (the practice model)."
    Write-Host "For the real model set LLM_PROVIDER=openai, OPENAI_API_KEY, OPENAI_MODEL and the two prices in .env."
}
Write-Host "Setup done."
