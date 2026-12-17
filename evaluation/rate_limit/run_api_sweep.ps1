param(
    [Parameter(Mandatory=$true)][string]$Python,
    [ValidateRange(2,100)][int]$Repeats=5,
    [int]$Seed=3226
)
$ErrorActionPreference='Stop'
foreach ($name in @('docker-compose.yml','compose.rate-limit.yml','evaluation/rate_limit/run_evaluation.ps1','evaluation/rate_limit/plot_api_sweep.py',$Python)) {
    if (!(Test-Path $name)) { throw "Missing $name. Run from the integrated repository root." }
}
$Python=(Resolve-Path $Python).Path
$root=Join-Path (Get-Location).Path ('evaluation/results/api_sweep_'+(Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ'))
New-Item -ItemType Directory -Path "$root/campaigns" -Force | Out-Null
$studies='evaluation/results/rate_limit'
New-Item -ItemType Directory -Path $studies -Force | Out-Null
$random=New-Object System.Random($Seed)
$plan=foreach ($rate in @(1,5,10)) {
    foreach ($burst in @(5,20)) {
        [pscustomobject]@{rate=$rate;burst=$burst;random_order=$random.Next()}
    }
}
$plan=@($plan | Sort-Object random_order)
$plan | Export-Csv "$root/sweep_plan.csv" -NoTypeInformation -Encoding UTF8
@{repeats=$Repeats;seed=$Seed;conditions=@('baseline','rate_only');rates=@(1,5,10);bursts=@(5,20);normal_requests=30;normal_rps=1;burst_requests=200;burst_rps=50;workers=20;path='/rest/admin/application-version';adaptive=0;scoring=0;purpose='Read-only API enforcement and latency; not checkout or human fairness'} |
    ConvertTo-Json | Set-Content "$root/protocol.json" -Encoding UTF8
git rev-parse HEAD | Set-Content "$root/git_commit.txt"
git status --short | Set-Content "$root/git_status_before.txt"
$files=@(Get-ChildItem src,evaluation/bot_detector,evaluation/rate_limit -Recurse -File |
    Where-Object {$_.Extension -ne '.pyc' -and $_.FullName -notmatch '[\\/]__pycache__[\\/]'} |
    Select-Object -ExpandProperty FullName)
$before=@($files | Get-FileHash -Algorithm SHA256 | Select-Object Path,Hash)
$before | Export-Csv "$root/protected_before.csv" -NoTypeInformation -Encoding UTF8
$groups=@();$runs=@();$audit=@();$map=@();$order=0
Start-Transcript -Path "$root/console_transcript.txt" | Out-Null
try {
    foreach ($cell in $plan) {
        $order++
        $known=@(Get-ChildItem $studies -Directory | Select-Object -ExpandProperty FullName)
        $cellSeed=$Seed+$order
        & powershell -NoProfile -ExecutionPolicy Bypass -File evaluation/rate_limit/run_evaluation.ps1 -Python $Python -Repeats $Repeats -PolicyRate $cell.rate -BurstSize $cell.burst -Seed $cellSeed
        if ($LASTEXITCODE -ne 0) { throw 'Campaign failed. Preserve all evidence; inspect the error before rerunning.' }
        $created=@(Get-ChildItem $studies -Directory | Where-Object {$_.FullName -notin $known})
        if ($created.Count -ne 1) { throw 'Expected one new study directory. Do not run another evaluator concurrently.' }
        $study=$created[0]
        $a=@(Import-Csv (Join-Path $study.FullName 'evidence_audit.csv'))
        $r=@(Import-Csv (Join-Path $study.FullName 'run_summary.csv'))
        $g=@(Import-Csv (Join-Path $study.FullName 'group_summary.csv'))
        if ($r.Count -ne (4*$Repeats) -or $a.Count -ne $r.Count -or $g.Count -ne 4) { throw 'Unexpected campaign result counts.' }
        if (@($a | Where-Object {$_.policy_matches -ne 'True' -or [int]$_.missing_server_response_records -ne 0 -or [int]$_.status_or_id_mismatches -ne 0}).Count) { throw 'Evidence audit failed.' }
        Copy-Item $study.FullName -Destination "$root/campaigns" -Recurse
        $groups+=$g;$runs+=$r;$audit+=$a
        $map+=[pscustomobject]@{order=$order;rate=$cell.rate;burst=$cell.burst;seed=$cellSeed;original_directory=$study.FullName;copied_directory=('campaigns/'+$study.Name)}
        $groups | Export-Csv "$root/sweep_group_summary.csv" -NoTypeInformation -Encoding UTF8
        $runs | Export-Csv "$root/sweep_run_summary.csv" -NoTypeInformation -Encoding UTF8
        $audit | Export-Csv "$root/sweep_evidence_audit.csv" -NoTypeInformation -Encoding UTF8
        $map | Export-Csv "$root/campaign_index.csv" -NoTypeInformation -Encoding UTF8
    }
    & $Python evaluation/rate_limit/plot_api_sweep.py --input $root
    if ($LASTEXITCODE -ne 0) { throw 'Sweep plotting failed; raw results are retained.' }
    $runs | Where-Object {[double]$_.start_lateness_p95_ms -gt 20 -or [int]$_.transport_errors -gt 0 -or [int]$_.server_5xx -gt 0} |
        Export-Csv "$root/runs_to_review.csv" -NoTypeInformation -Encoding UTF8
    $imageValues=@(Get-ChildItem "$root/campaigns" -Recurse -Filter proxy_image_id.txt | ForEach-Object {(Get-Content $_.FullName -Raw).Trim()} | Sort-Object -Unique)
    $juiceValues=@(Get-ChildItem "$root/campaigns" -Recurse -Filter juice_shop_image_id.txt | ForEach-Object {(Get-Content $_.FullName -Raw).Trim()} | Sort-Object -Unique)
    @{expected_runs=24*$Repeats;actual_runs=$runs.Count;proxy_image_ids=$imageValues;juice_shop_image_ids=$juiceValues;images_consistent=($imageValues.Count -eq 1 -and $juiceValues.Count -eq 1)} |
        ConvertTo-Json | Set-Content "$root/validation.json" -Encoding UTF8
    Write-Host "Completed $($runs.Count) runs. Inspect validation.json and runs_to_review.csv before reporting results."
} finally {
    $after=@($files | Get-FileHash -Algorithm SHA256 | Select-Object Path,Hash)
    $after | Export-Csv "$root/protected_after.csv" -NoTypeInformation -Encoding UTF8
    $differences=@(Compare-Object $before $after -Property Path,Hash)
    $differences | Export-Csv "$root/protected_differences.csv" -NoTypeInformation -Encoding UTF8
    Write-Host "Existing source/model/evaluation file contents unchanged: $($differences.Count -eq 0)"
    Write-Host "Evidence directory: $root"
    Write-Host 'Container retains the last condition. Restore full mode after saving evidence.'
    Stop-Transcript | Out-Null
}
