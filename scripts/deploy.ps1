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
# Copy the URI from:
#   Supabase dashboard -> Project Settings -> Database -> Connection string -> URI
# Use the SESSION pooler (port 5432). The transaction pooler on 6543 does not
# support the prepared statements Django's ORM relies on.
$Uri = $env:DATABASE_URL
if (-not $Uri) {
  Write-Host '  Paste your Supabase connection URI (session pooler, port 5432).'
  Write-Host '  Paste it exactly as shown - special characters are handled for you.' -ForegroundColor DarkGray
  $Uri = Read-Host '  URI'
}
if (-not $Uri) { Die 'No connection URI given.' }

# Parse with .NET rather than string-splitting, so a password containing
# ! @ % or : survives intact.
try { $Parsed = [System.Uri]$Uri } catch { Die 'Could not parse that URI. It should start with postgresql://' }
$UserInfo = $Parsed.UserInfo -split ':', 2
$env:POSTGRES_HOST     = $Parsed.Host
$env:POSTGRES_PORT     = if ($Parsed.Port -gt 0) { "$($Parsed.Port)" } else { '5432' }
$env:POSTGRES_DB       = $Parsed.AbsolutePath.TrimStart('/')
if (-not $env:POSTGRES_DB) { $env:POSTGRES_DB = 'postgres' }
$env:POSTGRES_USER     = [System.Uri]::UnescapeDataString($UserInfo[0])
$env:POSTGRES_PASSWORD = if ($UserInfo.Count -gt 1) { [System.Uri]::UnescapeDataString($UserInfo[1]) } else { '' }
Ok "Parsed connection for $($env:POSTGRES_HOST):$($env:POSTGRES_PORT)"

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
