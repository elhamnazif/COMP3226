param(
    [string]$Python = ".\.venv-rate-limit\Scripts\python.exe",
    [int]$Repeats = 5,
    [double]$PolicyRate = 5,
    [int]$BurstSize = 20,
    [string[]]$Modes = @("baseline", "rate_only"),
    [switch]$IncludeCaptchaModes,
    [int]$Seed = 3226
)
$ErrorActionPreference = "Stop"
if ($IncludeCaptchaModes) { $Modes=@("baseline", "rate_only", "captcha_only", "combined") }
if (!(Test-Path "docker-compose.yml") -or !(Test-Path "compose.rate-limit.yml")) {
    throw "Run this script from the COMP3226 repository root."
}
if (!(Test-Path $Python)) { throw "Create the .venv-rate-limit environment first." }
if ($Repeats -lt 1 -or $PolicyRate -le 0 -or $BurstSize -lt 1) { throw "Invalid study parameters." }
$Python = (Resolve-Path $Python).Path
$composeArgs = @("compose", "-f", "docker-compose.yml", "-f", "compose.rate-limit.yml")
function Invoke-Compose {
    & docker @composeArgs @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose command failed." }
}
$study = "study_" + (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssfffZ") + "_r$PolicyRate" + "_b$BurstSize"
$output = Join-Path "evaluation/results/rate_limit" $study
New-Item -ItemType Directory -Force $output | Out-Null
# Save only explicit non-secret metadata. Never dump docker inspect/config/env.
& docker version --format '{{.Client.Version}} / {{.Server.Version}}' | Set-Content "$output/docker_version.txt"
& git rev-parse HEAD | Set-Content "$output/git_commit.txt"
& git status --short | Set-Content "$output/git_status.txt"
Get-FileHash src/*.py, src/Dockerfile, docker-compose.yml, compose.rate-limit.yml, evaluation/rate_limit/*.py, evaluation/rate_limit/*.ps1 -Algorithm SHA256 |
    Select-Object Path, Hash | Export-Csv -NoTypeInformation "$output/file_hashes.csv"
& $Python -m pip freeze | Set-Content "$output/evaluation_dependencies.txt"
$studyConfig = @{ repeats=$Repeats; policy_rate=$PolicyRate; burst=$BurstSize; modes=$Modes; seed=$Seed;
    read_only=$true; scoring=0; adaptive=0; block=0; checkout_guard=0; normal_requests=30;
    normal_rps=1; burst_requests=200; burst_rps=50; workers=20 }
$studyConfig | ConvertTo-Json | Set-Content "$output/study.json"
$names = @("CAPTCHA_ALWAYS","RATE_LIMIT", "CAPTCHA", "SCORING", "BLOCK", "CHECKOUT_GUARD", "RATE", "MIN_RATE", "BURST", "RL_ADAPTIVE", "EVIDENCE_RUN_ID", "RL_IDLE_TTL", "RL_MAX_KEYS")
$saved = @{}
foreach ($name in $names) { $saved[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
try {
    $env:SCORING="0"; $env:BLOCK="0"; $env:CHECKOUT_GUARD="0"; $env:RL_ADAPTIVE="0"
    $env:RATE=$PolicyRate.ToString([Globalization.CultureInfo]::InvariantCulture)
    $minimum=[Math]::Min(0.5, $PolicyRate)
    $env:MIN_RATE=$minimum.ToString([Globalization.CultureInfo]::InvariantCulture)
    $env:BURST="$BurstSize"
    $env:RL_IDLE_TTL=([Math]::Max(600,[Math]::Ceiling($BurstSize/$minimum))).ToString([Globalization.CultureInfo]::InvariantCulture)
    $env:RL_MAX_KEYS="10000"
    Invoke-Compose up -d --build --wait
    # Deterministic random order reduces mode/order bias. Repeat index is a block.
    $random = New-Object System.Random($Seed)
    for ($rep=1; $rep -le $Repeats; $rep++) {
        $conditions = @()
        foreach ($mode in $Modes) {
            if ($mode -notin @("baseline", "rate_only", "captcha_only", "combined")) { throw "Unknown mode: $mode" }
            foreach ($workload in @("normal", "burst")) {
                $conditions += [pscustomobject]@{ mode=$mode; workload=$workload; sort=$random.Next() }
            }
        }
        foreach ($condition in ($conditions | Sort-Object sort)) {
            $mode=$condition.mode; $workload=$condition.workload
            $env:RATE_LIMIT = if ($mode -in @("rate_only", "combined")) { "1" } else { "0" }
            $env:CAPTCHA = if ($mode -in @("captcha_only", "combined")) { "1" } else { "0" }
            $env:CAPTCHA_ALWAYS=$env:CAPTCHA
            $runId = "$study" + "_${mode}_${workload}_rep$rep"
            $env:EVIDENCE_RUN_ID=$runId
            $runOutput=Join-Path $output $runId
            New-Item -ItemType Directory -Force $runOutput | Out-Null
            # Only recreate proxy: clear its rate/scoring state without reseeding Juice Shop.
            Invoke-Compose up -d --force-recreate --no-deps --wait proxy
            $count=if ($workload -eq "normal") { 30 } else { 200 }
            $offered=if ($workload -eq "normal") { 1 } else { 50 }
            & $Python evaluation/rate_limit/benchmark.py --mode $mode --workload $workload --repeat $rep --run-id $runId --requests $count --rps $offered --workers 20 --policy-rate $PolicyRate --burst $BurstSize --output $runOutput
            if ($LASTEXITCODE -ne 0) { throw "Benchmark failed; preserve partial evidence and inspect logs." }
            & docker @composeArgs logs --no-color --tail 1000 proxy | Set-Content "$runOutput/proxy_console.txt"
            # Capture the actual selected settings and image identity, excluding all secrets.
            Get-Content -Raw evaluation/rate_limit/snapshot_policy.py | & docker @composeArgs exec -T proxy python - | Set-Content "$runOutput/server_policy.json"
            if ($LASTEXITCODE -ne 0) { throw "Could not capture actual server settings." }
            $containerId = & docker @composeArgs ps -q proxy
            & docker inspect --format '{{.Image}}' $containerId | Set-Content "$runOutput/proxy_image_id.txt"
            $juiceId = & docker @composeArgs ps -q juice-shop
            & docker inspect --format '{{.Image}}' $juiceId | Set-Content "$runOutput/juice_shop_image_id.txt"
            # Select this run's flushed CSV by exact run ID, not modification time.
            & $Python evaluation/rate_limit/collect_server_log.py --run-id $runId --output "$runOutput/server_requests.csv"
            if ($LASTEXITCODE -ne 0) { throw "Server evidence capture failed." }
        }
    }
    & $Python evaluation/rate_limit/analyse.py --input $output
    if ($LASTEXITCODE -ne 0) { throw "Analysis failed; raw results have been preserved." }
} finally {
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $saved[$name], "Process") }
    Write-Host "Evidence directory: $output"
    Write-Host "Containers keep the last study condition. Restore interactive settings using the README command."
}
