param(
    [ValidateSet("baseline", "rate_only", "captcha_only", "combined", "full")]
    [string]$Mode="full",
    [double]$PolicyRate=5,
    [int]$BurstSize=20
)
$ErrorActionPreference="Stop"
if (!(Test-Path "compose.rate-limit.yml")) { throw "Run from the COMP3226 repository root." }
if ($PolicyRate -le 0 -or $BurstSize -lt 1) { throw "Invalid rate/burst." }
$names=@("CAPTCHA_ALWAYS","RATE_LIMIT","CAPTCHA","SCORING","BLOCK","CHECKOUT_GUARD","RATE","MIN_RATE","BURST","RL_ADAPTIVE","RL_IDLE_TTL","RL_MAX_KEYS","EVIDENCE_RUN_ID")
$saved=@{}
foreach ($name in $names) { $saved[$name]=[Environment]::GetEnvironmentVariable($name,"Process") }
try {
    $env:RATE_LIMIT=if ($Mode -in @("rate_only","combined","full")) {"1"} else {"0"}
    $env:CAPTCHA=if ($Mode -in @("captcha_only","combined","full")) {"1"} else {"0"}
    $env:CAPTCHA_ALWAYS=if ($Mode -in @("captcha_only","combined")) {"1"} else {"0"}
    $env:SCORING=if ($Mode -eq "full") {"1"} else {"0"}
    $env:BLOCK=$env:SCORING
    $env:CHECKOUT_GUARD=$env:SCORING
    $env:RL_ADAPTIVE=$env:SCORING
    $env:RATE=$PolicyRate.ToString([Globalization.CultureInfo]::InvariantCulture)
    $minimum=[Math]::Min(0.5,$PolicyRate)
    $env:MIN_RATE=$minimum.ToString([Globalization.CultureInfo]::InvariantCulture)
    $env:BURST="$BurstSize"
    $env:RL_IDLE_TTL=([Math]::Max(600,[Math]::Ceiling($BurstSize/$minimum))).ToString([Globalization.CultureInfo]::InvariantCulture)
    $env:RL_MAX_KEYS="10000"
    $env:EVIDENCE_RUN_ID="interactive_"+$Mode
    & docker compose -f docker-compose.yml -f compose.rate-limit.yml up -d --build --wait
    if ($LASTEXITCODE -ne 0) { throw "Compose startup failed. Inspect its error above." }
    & docker compose -f docker-compose.yml -f compose.rate-limit.yml ps
    Write-Host "Selected mode: $Mode. Open http://127.0.0.1:8080"
} finally {
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name,$saved[$name],"Process") }
}
