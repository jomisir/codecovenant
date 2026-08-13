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

Set-Location (Join-Path $PSScriptRoot '..')
$Root = Get-Location

# ---------------------------------------------------------------------------
Step '1/3  Supabase database'
# ---------------------------------------------------------------------------
# Where to get the URI:
#   Supabase dashboard -> Project Settings -> Database -> Connection string
#   -> URI tab -> "Session pooler"
#
# Two things about that string trip everyone up, so this handles both:
#
#   1. Supabase prints the password as the literal text [YOUR-PASSWORD]. It is
#      a placeholder, not your password.
#   2. If you substitute a password containing @ : / ? # or %, the URI no
#      longer parses — the authority splits on the wrong character.
#
# So the password is asked for separately and never goes through URI parsing.
Write-Host '  Supabase dashboard -> Project Settings -> Database'
Write-Host '     -> Connection string -> URI tab -> Session pooler' -ForegroundColor DarkGray
Write-Host '  Paste it as shown. Leave [YOUR-PASSWORD] in place; you are asked for it next.' -ForegroundColor DarkGray

$Uri = $env:DATABASE_URL
if (-not $Uri) { $Uri = Read-Host '  URI' }
if (-not $Uri) { Die 'No connection URI given.' }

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
python -m pip install -q -r requirements.txt

$env:DJANGO_SETTINGS_MODULE = 'config.settings.dev'
if (-not $env:DJANGO_SECRET_KEY) {
  $env:DJANGO_SECRET_KEY = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 64 | ForEach-Object { [char]$_ })
}

# `migrate` is what creates the schema. Do not hand-load a SQL dump instead, or
# django_migrations ends up empty and the next migrate rebuilds everything on
# top of existing tables.
python manage.py migrate --noinput
Ok 'Schema applied'

python manage.py seed
Ok 'Seed data loaded'
Set-Location $Root

# ---------------------------------------------------------------------------
Step '2/3  Deploy the frontend to Vercel'
# ---------------------------------------------------------------------------
if (-not (Get-Command vercel -ErrorAction SilentlyContinue)) { npm install -g vercel@latest }

Set-Location (Join-Path $Root 'frontend')
npm install --no-audit --no-fund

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

$Url = (vercel @DeployArgs | Select-Object -Last 1)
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
