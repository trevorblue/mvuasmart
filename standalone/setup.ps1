# Ngao standalone: create the database, apply the schema, load the data.
#
# Run this once, from the repository root, in PowerShell:
#
#   .\standalone\setup.ps1 -Password "the-password-you-want-for-the-ngao-user"
#
# It needs your PostgreSQL superuser password, which it will prompt for. It does not store
# it. The ngao user it creates is the one everything else connects as.
#
# Safe to re-run: every step is idempotent.

param(
  [string]$Password = "",          # left blank on purpose: it is read from .env below
  [string]$DbName   = "",
  [string]$DbUser   = "",
  [string]$PgBin    = "C:\Program Files\PostgreSQL\18\bin",
  [string]$PgHost   = "",
  [int]   $Port     = 0
)

$ErrorActionPreference = "Stop"
$psql = Join-Path $PgBin "psql.exe"

# psql pipes anything longer than a screen through a pager, which stops an unattended
# script dead at a "-- More --" prompt waiting for a keypress. PSQL_PAGER wins over
# PAGER and over the default, so this is the one that matters.
$env:PSQL_PAGER = ""
$env:PAGER = ""
if (-not (Test-Path $psql)) { throw "psql not found at $psql. Pass -PgBin with the right path." }

# ---------------------------------------------------------------------------
# Take the user, password, host, port and database from DATABASE_URL in .env.
#
# This used to default to the password "ngao", which was a trap: the role would be
# created with "ngao" while .env said something else, the setup would report success,
# and then the API and the dashboard would both fail to connect with a password
# authentication error that pointed at nothing. There is now ONE place the password
# lives, and it is .env.
# ---------------------------------------------------------------------------
$envFile = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"
if (-not (Test-Path $envFile)) {
  throw "No .env file at $envFile. Copy standalone\.env.example to .env and set DATABASE_URL."
}

$dbUrl = $null
foreach ($line in Get-Content $envFile) {
  $t = $line.Trim()
  if ($t -match '^\s*#' -or $t -notmatch '=') { continue }
  if ($t -replace '^export\s+','' -match '^DATABASE_URL\s*=\s*(.+)$') {
    $dbUrl = $Matches[1].Trim().Trim('"').Trim("'")
  }
}
if (-not $dbUrl) { throw "DATABASE_URL is not set in $envFile" }

if ($dbUrl -notmatch '^postgres(?:ql)?://([^:@/]+)(?::([^@]*))?@([^:/]+)(?::(\d+))?/(.+)$') {
  throw "DATABASE_URL in .env does not look right. Expected:`n  postgresql://ngao:yourpassword@localhost:5432/ngao"
}
$urlUser = $Matches[1]; $urlPass = $Matches[2]; $urlHost = $Matches[3]
$urlPort = $Matches[4]; $urlDb = $Matches[5]

# Anything passed on the command line still wins, so the defaults stay overridable.
if (-not $DbUser)   { $DbUser   = $urlUser }
if (-not $Password) { $Password = $urlPass }
if (-not $PgHost)   { $PgHost   = $urlHost }
if ($Port -eq 0)    { $Port     = if ($urlPort) { [int]$urlPort } else { 5432 } }
if (-not $DbName)   { $DbName   = $urlDb }

if ($Password -match 'PUT_YOUR_PASSWORD_HERE') {
  throw "DATABASE_URL in .env still has the placeholder. Open .env and replace PUT_YOUR_PASSWORD_HERE with a password you choose."
}
if (-not $Password) {
  throw "DATABASE_URL in .env has no password. It should look like:`n  postgresql://ngao:yourpassword@localhost:5432/ngao"
}

Write-Host "`nUsing .env:" -ForegroundColor Cyan
Write-Host "  user     $DbUser"
Write-Host "  database $DbName"
Write-Host "  server   ${PgHost}:${Port}"
Write-Host "  password $($Password.Length) characters (from .env, not shown)"

Write-Host "`n=== 1. Superuser login ===" -ForegroundColor Cyan
Write-Host "Enter the password for the 'postgres' user (set when you installed PostgreSQL)."
$secure = Read-Host -AsSecureString "postgres password"
$env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
  [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))

& $psql -U postgres -h $PgHost -p $Port -w -P pager=off -c "SELECT version();" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "could not connect as postgres. Wrong password, or the service is not running." }
Write-Host "connected" -ForegroundColor Green

Write-Host "`n=== 2. Role and database ===" -ForegroundColor Cyan
# DO blocks because CREATE ROLE has no IF NOT EXISTS.
$ddl = @"
DO `$`$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$DbUser') THEN
    CREATE ROLE $DbUser LOGIN PASSWORD '$Password';
  ELSE
    ALTER ROLE $DbUser PASSWORD '$Password';
  END IF;
END `$`$;
"@
$ddl | & $psql -U postgres -h $PgHost -p $Port -w -v ON_ERROR_STOP=1 -P pager=off -f -
if ($LASTEXITCODE -ne 0) { throw "could not create the $DbUser role" }

$exists = & $psql -U postgres -h $PgHost -p $Port -w -At -P pager=off -c `
  "SELECT 1 FROM pg_database WHERE datname = '$DbName';"
if (-not $exists) {
  & $psql -U postgres -h $PgHost -p $Port -w -P pager=off -c "CREATE DATABASE $DbName OWNER $DbUser;"
  Write-Host "created database $DbName" -ForegroundColor Green
} else {
  Write-Host "database $DbName already exists" -ForegroundColor Yellow
}

Write-Host "`n=== 3. Schema, alert types, models ===" -ForegroundColor Cyan
$env:PGPASSWORD = $Password
# Reuse the exact string from .env rather than rebuilding it, so what is applied here is
# byte-for-byte what the API and the dashboard will later connect with.
$url = $dbUrl

# Order matters: tables, then the alert types risk_scores references, then the model
# coefficients, then the views that read all three.
foreach ($f in @("01_schema.sql", "02_alert_types.sql", "03_model_scoring.sql", "04_rvf_syndromic.sql")) {
  $path = Join-Path $PSScriptRoot "db\$f"
  if (-not (Test-Path $path)) {
    if ($f -eq "03_model_scoring.sql") {
      Write-Host "generating $f" -ForegroundColor Yellow
      python (Join-Path $PSScriptRoot "db\port_model_scoring.py")
    } else { throw "missing $path" }
  }
  Write-Host "  $f"
  & $psql $url -w -v ON_ERROR_STOP=1 -q -P pager=off -f $path
  if ($LASTEXITCODE -ne 0) { throw "$f failed" }
}
Write-Host "schema applied" -ForegroundColor Green

Write-Host "`n=== 4. Wards and scored rows ===" -ForegroundColor Cyan
$env:DATABASE_URL = $url
python (Join-Path $PSScriptRoot "db\load_data.py")
if ($LASTEXITCODE -ne 0) { throw "data load failed" }

Write-Host "`n=== Done ===" -ForegroundColor Green
Write-Host @"

Nothing to set. Every script reads DATABASE_URL from .env, so just run:

  API        uvicorn standalone.api.main:app --reload --port 8000
             then open http://localhost:8000/docs

  Dashboard  streamlit run standalone/dashboard/app.py
             then open http://localhost:8501

  Daily job  python standalone/jobs/run_daily.py --skip-export

Check what .env holds, without printing the password:

  python -m standalone.config

Sending SMS stays off until AT_API_KEY is set and SEND_ENABLED=true in .env. Until
then the sender returns what it WOULD have sent, and posts nothing. See
standalone/README.md section 5.
"@
