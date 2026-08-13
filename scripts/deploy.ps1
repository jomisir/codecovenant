<#
.SYNOPSIS
  Jebena Link — one-shot deploy for Windows / PowerShell.

.DESCRIPTION
  Loads the Supabase database and deploys the frontend to Vercel.
  The bash equivalent is scripts/deploy.sh.

.EXAMPLE
  cd scripts
  .\deploy.ps1

  If PowerShell refuses to run it, allow local scripts for this session only:
    Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#>

$ErrorActionPreference = 'Stop'

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "  OK  $m" -ForegroundColor Green }
function Die($m)  { Write-Host "  !!  $m" -ForegroundColor Red; exit 1 }

# Run a native command and stop if it fails.
#
# $ErrorActionPreference only governs cmdlets. A native executable such as
# python.exe that exits non-zero does NOT throw, so without this the script
# happily prints "OK" after a crashed migration — which it did, and which is
# far worse than failing loudly.
function Invoke-Checked {
  param([Parameter(Mandatory)][string]$What, [Parameter(Mandatory)][scriptblock]$Command)
  & $Command
  if ($LASTEXITCODE -ne 0) { Die "$What failed (exit $LASTEXITCODE). Nothing above this line succeeded." }
}

Set-Location (Join-Path $PSScriptRoot '..')
$Root = Get-Location

# ---------------------------------------------------------------------------
Step '1/3  Supabase database'
# ---------------------------------------------------------------------------
# You do not need the connection string. Give the project ref and this works
# out the rest, because the dashboard has moved that string around repeatedly
# (Settings -> Database, then a "Connect" button in the top bar) and the pooler
# hostname carries an `aws-0` / `aws-1` shard prefix that is not derivable from
# the project ref — it has to be probed.
#
# Pasting a full URI still works if you have one.
Write-Host '  Enter your project ref (the id in the dashboard URL), or paste a full'
Write-Host '  connection URI if you have one. Ref for this project: yxjfvuvpbofcyuabfpuh' -ForegroundColor DarkGray

$Uri = $env:DATABASE_URL
if (-not $Uri) { $Uri = Read-Host '  Project ref or URI' }
if (-not $Uri) { Die 'Nothing entered.' }

# A bare ref: probe the pooler shards and build the connection ourselves.
if ($Uri -notmatch '://') {
  $Ref = $Uri.Trim()
  $Region = if ($env:SUPABASE_REGION) { $env:SUPABASE_REGION } else { 'eu-central-1' }
  Write-Host "  Probing pooler hosts for $Region ..." -ForegroundColor DarkGray

  $Found = $null
  foreach ($Shard in @('aws-1', 'aws-0')) {
    $Candidate = "$Shard-$Region.pooler.supabase.com"
    try {
      $Test = Test-NetConnection -ComputerName $Candidate -Port 5432 -InformationLevel Quiet -WarningAction SilentlyContinue
    } catch { $Test = $false }
    if ($Test) { $Found = $Candidate; break }
  }
  if (-not $Found) {
    Die @"
Could not reach either pooler host on port 5432.

  Tried: aws-1-$Region.pooler.supabase.com
         aws-0-$Region.pooler.supabase.com

Usually a firewall or corporate network blocking outbound 5432. Try a phone
hotspot, or get the exact host from the dashboard's Connect button.
"@
  }
  Ok "Pooler reachable at $Found"
  $Uri = "postgresql://postgres.$Ref@$Found:5432/postgres"
}

# Blank out the password before parsing, so a real one cannot break the parse.
# The `.*` is greedy on purpose: it runs to the LAST '@', which is the one
# separating credentials from the host. A lazy match would stop at the first
# '@' inside a password like `1qaz2wsx!QAZ@WSX%` and fold the remainder into
# the username.
$Sanitised = $Uri -replace '://([^:/@]+):.*@', '://$1@'
try { $Parsed = [System.Uri]$Sanitised } catch {
  Die 'Could not parse that. It should look like postgresql://postgres.xxxx:[YOUR-PASSWORD]@aws-0-region.pooler.supabase.com:5432/postgres'
}
if (-not $Parsed.Host) { Die 'That URI has no hostname. Copy the whole line from the dashboard.' }

$env:POSTGRES_HOST = $Parsed.Host
$env:POSTGRES_PORT = if ($Parsed.Port -gt 0) { "$($Parsed.Port)" } else { '5432' }
$env:POSTGRES_DB   = $Parsed.AbsolutePath.TrimStart('/')
if (-not $env:POSTGRES_DB) { $env:POSTGRES_DB = 'postgres' }
$env:POSTGRES_USER = [System.Uri]::UnescapeDataString(($Parsed.UserInfo -split ':', 2)[0])

if ($env:POSTGRES_PORT -eq '6543') {
  Die 'That is the transaction pooler. Django needs the SESSION pooler on port 5432.'
}

# Read as a SecureString so it is not echoed to the terminal or left in history.
$Secure = Read-Host '  Database password' -AsSecureString
$env:POSTGRES_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
  [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure))
if (-not $env:POSTGRES_PASSWORD) { Die 'No password given.' }

Ok "Connecting as $($env:POSTGRES_USER) to $($env:POSTGRES_HOST):$($env:POSTGRES_PORT)"

Set-Location (Join-Path $Root 'backend')
if (-not (Test-Path '.venv')) { python -m venv .venv }
& '.\.venv\Scripts\Activate.ps1'
Invoke-Checked 'pip install' { python -m pip install -q -r requirements.txt }

$env:DJANGO_SETTINGS_MODULE = 'config.settings.dev'
if (-not $env:DJANGO_SECRET_KEY) {
  $env:DJANGO_SECRET_KEY = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 64 | ForEach-Object { [char]$_ })
}

# `migrate` is what creates the schema. Do not hand-load a SQL dump instead, or
# django_migrations ends up empty and the next migrate rebuilds everything on
# top of existing tables.
# Fail fast with a readable message rather than a 60-line traceback when the
# pooler is unreachable or the credentials are wrong.
Write-Host '  Testing the connection ...' -ForegroundColor DarkGray
$Probe = @'
import os, sys, psycopg2
try:
    psycopg2.connect(
        host=os.environ["POSTGRES_HOST"], port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"], connect_timeout=15,
    ).close()
except Exception as exc:
    sys.stderr.write(f"{exc}\n"); sys.exit(1)
'@
$Probe | python -
if ($LASTEXITCODE -ne 0) {
  $Other = if ($env:POSTGRES_HOST -like 'aws-0-*') { $env:POSTGRES_HOST -replace '^aws-0-', 'aws-1-' }
           elseif ($env:POSTGRES_HOST -like 'aws-1-*') { $env:POSTGRES_HOST -replace '^aws-1-', 'aws-0-' }
           else { $null }
  # "server closed the connection unexpectedly" from a pooler that accepted the
  # TCP connection almost always means the tenant lives on the other shard.
  if ($Other) {
    Write-Host "  Retrying on the other pooler shard: $Other" -ForegroundColor DarkGray
    $env:POSTGRES_HOST = $Other
    $Probe | python -
  }
  if ($LASTEXITCODE -ne 0) {
    Die @"
Could not connect to Postgres.

  host $($env:POSTGRES_HOST)  user $($env:POSTGRES_USER)

If it says 'server closed the connection unexpectedly', the host is reachable
but is not the shard your project is on - use the Connect button in the
Supabase dashboard to get the exact host, or re-run and enter just the project
ref so both shards are probed.

If it says 'password authentication failed', reset the password under
Project Settings -> Database.
"@
  }
}
Ok "Connected to $($env:POSTGRES_HOST)"

Invoke-Checked 'migrate' { python manage.py migrate --noinput }
Ok 'Schema applied'

Invoke-Checked 'seed' { python manage.py seed }
Ok 'Seed data loaded'
Set-Location $Root

# ---------------------------------------------------------------------------
Step '2/3  Deploy the frontend to Vercel'
# ---------------------------------------------------------------------------
if (-not (Get-Command vercel -ErrorAction SilentlyContinue)) { npm install -g vercel@latest }

Set-Location (Join-Path $Root 'frontend')
Invoke-Checked 'npm install' { npm install --no-audit --no-fund }

# Keep the upload small. Without this the CLI walks .next and the Playwright
# browsers pulled in during development, and a slow or filtered connection
# gives up with a bare "fetch failed".
@'
node_modules
.next
out
.vercel
*.log
shot.mjs
find-overflow.mjs
'@ | Set-Content -Path '.vercelignore' -Encoding utf8

$ApiBase = $env:API_BASE_URL
if (-not $ApiBase) {
  Write-Host '  Where is the Django API? (blank for now - data pages stay empty until it is hosted)'
  $ApiBase = Read-Host '  API base URL e.g. https://api.example.et/api/v1'
}

$DeployArgs = @('--prod', '--yes')
if ($env:VERCEL_TOKEN) { $DeployArgs += @('--token', $env:VERCEL_TOKEN) }
if ($ApiBase) {
  $DeployArgs += @('--build-env', "API_BASE_URL=$ApiBase", '--env', "API_BASE_URL=$ApiBase")
}

# Retried, because "fetch failed" from the Vercel CLI is usually a transient
# upload error rather than a real rejection.
$Url = $null
foreach ($Attempt in 1..3) {
  $Output = & vercel @DeployArgs 2>&1
  $Output | ForEach-Object { Write-Host "  $_" }
  $Candidate = ($Output | Where-Object { $_ -match '^https://\S+\.vercel\.app' } | Select-Object -Last 1)
  if ($LASTEXITCODE -eq 0 -and $Candidate) { $Url = "$Candidate".Trim(); break }
  if ($Attempt -lt 3) {
    Write-Host "  Attempt $Attempt failed, retrying in 5s ..." -ForegroundColor DarkGray
    Start-Sleep -Seconds 5
  }
}

if (-not $Url) {
  Die @"
Vercel deploy did not return a URL.

The project exists on Vercel, so authentication is fine - the upload failed.
Run it directly to see the real error:

    cd frontend
    vercel --prod

'fetch failed' there is almost always the network. A VPN, a corporate
firewall, or IPv6 trouble will all do it; a phone hotspot is the quickest
test.
"@
}
Ok "Frontend live at $Url"
Set-Location $Root

# ---------------------------------------------------------------------------
Step '3/3  What is left'
# ---------------------------------------------------------------------------
@"

  The Django API still needs a host. Vercel's serverless runtime is a poor fit
  for it (long-lived DB connections, a warm ORM, file uploads). Any container
  host works, and backend/Dockerfile is ready:

    Railway   railway up          (from backend/)
    Render    new Web Service, Docker, root backend/
    Fly.io    fly launch          (from backend/)

  Give it the same POSTGRES_* values used above, plus:

    DJANGO_SETTINGS_MODULE=config.settings.prod
    DJANGO_SECRET_KEY=<64+ random chars>
    DJANGO_ALLOWED_HOSTS=<api hostname>
    FRONTEND_BASE_URL=$Url
    CORS_ALLOWED_ORIGINS=$Url
    CSRF_TRUSTED_ORIGINS=$Url
    TRUSTED_PROXY_HOPS=1          # see docs/DEPLOY.md section 4 before changing
    CONSOLE_ALLOWLIST_FAIL_OPEN=false

  Then re-run this script with API_BASE_URL set to the API's /api/v1 and the
  whole app is live.

"@ | Write-Host

Ok 'Done'
