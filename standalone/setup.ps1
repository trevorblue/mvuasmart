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
  [string]$Password = "ngao",
  [string]$DbName   = "ngao",
  [string]$DbUser   = "ngao",
  [string]$PgBin    = "C:\Program Files\PostgreSQL\18\bin",
  [string]$PgHost   = "localhost",
  [int]   $Port     = 5432
)

$ErrorActionPreference = "Stop"
$psql = Join-Path $PgBin "psql.exe"
if (-not (Test-Path $psql)) { throw "psql not found at $psql. Pass -PgBin with the right path." }

Write-Host "`n=== 1. Superuser login ===" -ForegroundColor Cyan
Write-Host "Enter the password for the 'postgres' user (set when you installed PostgreSQL)."
$secure = Read-Host -AsSecureString "postgres password"
$env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
  [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))

& $psql -U postgres -h $PgHost -p $Port -w -c "SELECT version();" | Out-Null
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
$ddl | & $psql -U postgres -h $PgHost -p $Port -w -v ON_ERROR_STOP=1 -f -
if ($LASTEXITCODE -ne 0) { throw "could not create the $DbUser role" }

$exists = & $psql -U postgres -h $PgHost -p $Port -w -At -c `
  "SELECT 1 FROM pg_database WHERE datname = '$DbName';"
if (-not $exists) {
  & $psql -U postgres -h $PgHost -p $Port -w -c "CREATE DATABASE $DbName OWNER $DbUser;"
  Write-Host "created database $DbName" -ForegroundColor Green
} else {
  Write-Host "database $DbName already exists" -ForegroundColor Yellow
}

Write-Host "`n=== 3. Schema, alert types, models ===" -ForegroundColor Cyan
$env:PGPASSWORD = $Password
$url = "postgresql://${DbUser}:${Password}@${PgHost}:${Port}/${DbName}"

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
  & $psql $url -w -v ON_ERROR_STOP=1 -q -f $path
  if ($LASTEXITCODE -ne 0) { throw "$f failed" }
}
Write-Host "schema applied" -ForegroundColor Green

Write-Host "`n=== 4. Wards and scored rows ===" -ForegroundColor Cyan
$env:DATABASE_URL = $url
python (Join-Path $PSScriptRoot "db\load_data.py")
if ($LASTEXITCODE -ne 0) { throw "data load failed" }

Write-Host "`n=== Done ===" -ForegroundColor Green
Write-Host @"

Set this in every shell you work from, or add it to your user environment variables:

  `$env:DATABASE_URL = "$url"

Then:

  API        uvicorn standalone.api.main:app --reload --port 8000
             http://localhost:8000/docs

  Dashboard  streamlit run standalone/dashboard/app.py
             http://localhost:8501

  Daily job  python standalone/jobs/run_daily.py --skip-export

Sending SMS stays off until you set AT_API_KEY and SEND_ENABLED=true. See
standalone/README.md step 5.
"@
