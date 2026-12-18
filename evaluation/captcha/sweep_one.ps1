param(
  [int]$FailLogins = 3,
  [string]$Email = "",
  [string]$Pw = "SweepPass123"
)
$base = "http://127.0.0.1:8080"
if (-not $Email) { $Email = "sweep$(Get-Random)@test.com" }
$sess = New-Object Microsoft.PowerShell.Commands.WebRequestSession

# register (ignore if exists)
try {
  Invoke-RestMethod -Method Post -Uri "$base/api/Users" -ContentType "application/json" `
    -Body (@{email=$Email;password=$Pw;passwordRepeat=$Pw} | ConvertTo-Json) | Out-Null
} catch {}

# login
$login = Invoke-RestMethod -Method Post -Uri "$base/rest/user/login" -WebSession $sess `
  -ContentType "application/json" -Body (@{email=$Email;password=$Pw} | ConvertTo-Json)
$jwt = $login.authentication.token
$bid = $login.authentication.bid

# add item — use $prodId (NOT $pid)
foreach ($prodId in 20,33,45) {
  try {
    Invoke-RestMethod -Method Post -Uri "$base/api/BasketItems" -WebSession $sess `
      -Headers @{Authorization="Bearer $jwt"} -ContentType "application/json" `
      -Body (@{ProductId=$prodId;BasketId=$bid;quantity=1} | ConvertTo-Json) | Out-Null
    Write-Host "added product $prodId to basket $bid"
    break
  } catch {
    Write-Host "product $prodId add failed"
  }
}

# N failed logins -> +0.12 rule score each
1..$FailLogins | ForEach-Object {
  try {
    Invoke-RestMethod -Method Post -Uri "$base/rest/user/login" -WebSession $sess `
      -ContentType "application/json" -Body (@{email="wrong@test.com";password="wrong"} | ConvertTo-Json) | Out-Null
  } catch {}
}

# checkout without token
try {
  $r = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$base/rest/basket/$bid/checkout" -WebSession $sess `
    -Headers @{Authorization="Bearer $jwt"} -ContentType "application/json" `
    -Body (@{couponData=$null;orderDetails=$null} | ConvertTo-Json)
  Write-Host "CHECKOUT HTTP $($r.StatusCode)"
} catch {
  Write-Host "CHECKOUT HTTP $([int]$_.Exception.Response.StatusCode)"
}

Start-Sleep -Milliseconds 500
python -c "import pandas as pd, glob, os; f=sorted(glob.glob('evaluation/results/raw/proxy/*.csv'), key=os.path.getmtime)[-1]; d=pd.read_csv(f); co=d[d['path'].str.contains('/checkout',na=False)]; print('FILE:', os.path.basename(f)); print(co[['session','status','score','action']].tail(1).to_string(index=False))"