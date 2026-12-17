# Start proxy with adaptive + CAPTCHA (manual: run in terminal 1)
# $env:BLOCK="0"; $env:SCORING="1"; $env:CAPTCHA="1"; $env:RATE_LIMIT="1"; $env:RL_ADAPTIVE="1"
# $env:TURNSTILE_SITE_KEY="0x4AAAAAAGT47T4WytZhNgGO"
# $env:TURNSTILE_SECRET_KEY="0x4AAAAAAGT47X2EMU9yNngFUocLzYT6pus"
# python src\proxy.py

$base = "http://127.0.0.1:8080"
$email = "adaptcap@test.com"; $pw = "AdaptPass123"
$sess = New-Object Microsoft.PowerShell.Commands.WebRequestSession

try { Invoke-RestMethod -Method Post -Uri "$base/api/Users" -ContentType "application/json" `
  -Body (@{email=$email;password=$pw;passwordRepeat=$pw} | ConvertTo-Json) | Out-Null } catch {}

$login = Invoke-RestMethod -Method Post -Uri "$base/rest/user/login" -WebSession $sess `
  -ContentType "application/json" -Body (@{email=$email;password=$pw} | ConvertTo-Json)
$jwt = $login.authentication.token; $bid = $login.authentication.bid

Invoke-RestMethod -Method Post -Uri "$base/api/BasketItems" -WebSession $sess `
  -Headers @{Authorization="Bearer $jwt"} -ContentType "application/json" `
  -Body (@{ProductId=20;BasketId=$bid;quantity=1} | ConvertTo-Json) | Out-Null

# Raise score with 6 failed logins
1..6 | ForEach-Object {
  try { Invoke-RestMethod -Method Post -Uri "$base/rest/user/login" -WebSession $sess `
    -ContentType "application/json" -Body (@{email=$email;password="WRONG"} | ConvertTo-Json) | Out-Null } catch {}
}

# Checkout WITHOUT token → expect 403 captcha_required (and adaptive rate maybe 429 if burst exhausted)
try {
  $r = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$base/rest/basket/$bid/checkout" -WebSession $sess `
    -Headers @{Authorization="Bearer $jwt"} -ContentType "application/json" `
    -Body (@{couponData=$null;orderDetails=$null} | ConvertTo-Json)
  Write-Host "Combined HTTP $($r.StatusCode)"
} catch {
  Write-Host "Combined HTTP $([int]$_.Exception.Response.StatusCode)"
}

# Read latest CSV checkout row
python -c "import pandas as pd, glob, os; f=sorted(glob.glob('results/raw/proxy/*.csv'), key=os.path.getmtime)[-1]; d=pd.read_csv(f); co=d[d['path'].str.contains('/checkout',na=False)]; print('FILE:', os.path.basename(f)); print(co[['session','status','score','action']].tail(1).to_string(index=False))"