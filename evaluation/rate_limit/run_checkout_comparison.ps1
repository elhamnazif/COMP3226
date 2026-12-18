param(
    [int]$Repeats = 5,
    [int]$Seed = 3226,
    [string]$Python = ".\.venv-rate-limit\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
foreach ($required in @("docker-compose.yml", "compose.rate-limit.yml", "evaluation/rate_limit/start_proxy.ps1", "evaluation/rate_limit/purchase_jobs.py", "target/reset.py", $Python)) {
    if (!(Test-Path $required)) { throw "Missing $required. Run from your existing COMP3226 root." }
}
if ($Repeats -lt 1) { throw "Repeats must be positive." }
$Python = (Resolve-Path $Python).Path
$composeArgs = @("compose", "-f", "docker-compose.yml", "-f", "compose.rate-limit.yml")
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssfffZ")
$study = Join-Path "evaluation/results/checkout_comparison" $stamp
New-Item -ItemType Directory -Force $study | Out-Null
$absoluteStudy = (Resolve-Path $study).Path
$plan = @()
$random = New-Object System.Random($Seed)
for ($rep = 1; $rep -le $Repeats; $rep++) {
    $block = @("baseline", "rate_only", "captcha_only", "combined") | ForEach-Object {
        [pscustomobject]@{ repeat=$rep; condition=$_; random_order=$random.Next() }
    }
    $plan += $block | Sort-Object random_order
}
$plan | Export-Csv (Join-Path $study "trial_plan.csv") -NoTypeInformation -Encoding UTF8
@{ repeats=$Repeats; jobs_per_trial=10; product_ids="30,2"; rate=5; burst=20; seed=$Seed; workload="fresh-account sequential purchase jobs" } |
    ConvertTo-Json | Set-Content (Join-Path $study "study.json") -Encoding UTF8
& git status --short --branch | Out-File (Join-Path $study "git_status_before.txt") -Encoding utf8
& git rev-parse HEAD | Out-File (Join-Path $study "git_commit.txt") -Encoding utf8
Get-FileHash evaluation/rate_limit/purchase_jobs.py, evaluation/rate_limit/start_proxy.ps1, evaluation/bots/direct_api_purchase_bot.py, docker-compose.yml, compose.rate-limit.yml -Algorithm SHA256 |
    Select-Object Path, Hash | Export-Csv (Join-Path $study "evaluation_file_hashes.csv") -NoTypeInformation -Encoding UTF8
function Get-ProtectedHashes {
    Get-ChildItem .\src, .\evaluation\bot_detector -Recurse -File |
        Where-Object { $_.Extension -ne ".pyc" -and $_.FullName -notmatch '[\\/]__pycache__[\\/]' } |
        Get-FileHash -Algorithm SHA256 | Select-Object Path, Hash
}
$before = @(Get-ProtectedHashes)
$before | Export-Csv (Join-Path $study "protected_before.csv") -NoTypeInformation -Encoding UTF8
$results = @()
try {
    foreach ($trial in $plan) {
        $mode = $trial.condition
        $rep = $trial.repeat
        $trialParent = Join-Path $study ("rep_{0:D2}_{1}" -f $rep, $mode)
        New-Item -ItemType Directory $trialParent | Out-Null
        Write-Host "Starting repetition $rep, condition $mode"
        & powershell -NoProfile -ExecutionPolicy Bypass -File evaluation/rate_limit/start_proxy.ps1 -Mode $mode -PolicyRate 5 -BurstSize 20
        if ($LASTEXITCODE -ne 0) { throw "Mode startup failed. No automatic replacement trial." }
        & $Python target/reset.py
        if ($LASTEXITCODE -ne 0) { throw "Testbed readiness/reset failed. Inspect preserved evidence." }
        & $Python evaluation/rate_limit/purchase_jobs.py --condition $mode --jobs 10 --product-ids "30,2" --output $trialParent
        $runnerExit = $LASTEXITCODE
        $runDirs = @(Get-ChildItem $trialParent -Directory)
        if ($runDirs.Count -ne 1) { throw "Expected one evidence directory under $trialParent; inspect partial results." }
        $runPath = $runDirs[0].FullName
        & docker @composeArgs logs --no-color proxy | Out-File (Join-Path $runPath "proxy_console.txt") -Encoding utf8
        if ($LASTEXITCODE -ne 0) { throw "Could not capture proxy console." }
        $serverLog = Get-ChildItem evaluation/results/raw/proxy -Filter *.csv | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (!$serverLog) { throw "No proxy request CSV found." }
        Copy-Item $serverLog.FullName (Join-Path $runPath "server_requests.csv")
        $proxyId = & docker @composeArgs ps -q proxy
        if (!$proxyId) { throw "Could not identify proxy container." }
        & docker inspect --format '{{.Image}}' $proxyId | Set-Content (Join-Path $runPath "proxy_image_id.txt") -Encoding UTF8
        $juiceId = & docker @composeArgs ps -q juice-shop
        & docker inspect --format '{{.Image}}' $juiceId | Set-Content (Join-Path $runPath "juice_shop_image_id.txt") -Encoding UTF8
        if ($runnerExit -ne 0) { throw "Evaluator did not complete. Inspect $runPath before continuing." }
        $summary = Get-Content -Raw (Join-Path $runPath "summary.json") | ConvertFrom-Json
        if ($summary.condition -ne $mode -or $summary.jobs_started -ne 10 -or $summary.jobs_not_started -ne 0) { throw "Unexpected condition or incomplete job count." }
        if ($summary.protected_files_unchanged -ne $true) { throw "Protected file changes were detected. Stop and inspect." }
        $results += [pscustomobject]@{
            repeat=$rep; condition=$mode; planned_jobs=$summary.planned_jobs;
            jobs_started=$summary.jobs_started; verified_orders=$summary.verified_orders;
            confirmed_orders=$summary.confirmed_orders; checkout_posts=$summary.checkout_posts;
            setup_failed=[int]$summary.outcomes.setup_failed;
            purchase_preparation_failed=[int]$summary.outcomes.purchase_preparation_failed;
            checkout_http_rejected=[int]$summary.outcomes.checkout_http_rejected;
            confirmed_order_unverified=[int]$summary.outcomes.confirmed_order_unverified;
            checkout_outcome_unknown=[int]$summary.outcomes.checkout_outcome_unknown;
            checkout_2xx_unverified=[int]$summary.outcomes.checkout_2xx_unverified;
            job_timeout=[int]$summary.outcomes.job_timeout;
            http_429_responses=$summary.http_429_responses;
            http_403_responses=$summary.http_403_responses;
            elapsed_seconds=$summary.elapsed_seconds; evidence_directory=$runPath
        }
        $results | Export-Csv (Join-Path $study "trial_summary.csv") -NoTypeInformation -Encoding UTF8
    }
    Write-Host "Completed $($results.Count) trials. Evidence: $absoluteStudy"
} finally {
    $after = @(Get-ProtectedHashes)
    $after | Export-Csv (Join-Path $study "protected_after.csv") -NoTypeInformation -Encoding UTF8
    $differences = @(Compare-Object $before $after -Property Path, Hash)
    $differences | Export-Csv (Join-Path $study "protected_differences.csv") -NoTypeInformation -Encoding UTF8
    Write-Host "Protected source/detector files unchanged: $($differences.Count -eq 0)"
    Write-Host "Evidence: $absoluteStudy"
    Write-Host "Containers remain in the last trial condition; no source files or detector datasets were replaced."
}
