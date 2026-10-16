# Does your postgres superuser password still work?
#
# There are two different passwords in this project and mixing them up is the usual
# reason setup fails:
#
#   1. the `ngao` password  - you INVENT it, and it goes in .env
#   2. the `postgres` password - you SET it when you installed PostgreSQL 18, and
#      setup.ps1 needs it once, only to create the ngao user
#
# This script tests number 2. You type it; it is not stored, not logged, and not echoed
# to the screen. If it works you can run setup.ps1. If it does not, the bottom of this
# file explains how to reset it.
#
#   .\standalone\check_postgres_password.ps1

param(
  [string]$PgBin  = "C:\Program Files\PostgreSQL\18\bin",
  [string]$PgHost = "localhost",
  [int]   $Port   = 5432
)

$psql = Join-Path $PgBin "psql.exe"
if (-not (Test-Path $psql)) {
  Write-Host "psql not found at $psql" -ForegroundColor Red
  Write-Host "Find it with:  Get-ChildItem 'C:\Program Files\PostgreSQL' -Recurse -Filter psql.exe"
  exit 1
}

Write-Host "`n=== Is the server even running? ===" -ForegroundColor Cyan
$svc = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue
if ($svc) {
  foreach ($s in $svc) { Write-Host ("  {0} : {1}" -f $s.Name, $s.Status) }
  if (($svc | Where-Object Status -ne 'Running')) {
    Write-Host "  A service is not running. Start it with:" -ForegroundColor Yellow
    Write-Host "    Start-Service $($svc[0].Name)"
  }
} else {
  Write-Host "  No postgresql service found. It may be running another way." -ForegroundColor Yellow
}

$listening = Test-NetConnection -ComputerName $PgHost -Port $Port -InformationLevel Quiet -WarningAction SilentlyContinue
Write-Host ("  port {0}: {1}" -f $Port, $(if ($listening) { "listening" } else { "NOT listening" }))
if (-not $listening) {
  Write-Host "`nNothing is listening on $Port, so no password will work yet." -ForegroundColor Red
  Write-Host "Start the service first, then run this again."
  exit 1
}

Write-Host "`n=== Type the postgres password ===" -ForegroundColor Cyan
Write-Host "This is the one you chose when you INSTALLED PostgreSQL 18."
Write-Host "It will not be shown, saved or logged. Press Enter on an empty line to give up."

$secure = Read-Host -AsSecureString "postgres password"
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
  [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))

if ([string]::IsNullOrEmpty($plain)) {
  Write-Host "`nNothing entered. See the reset instructions below." -ForegroundColor Yellow
} else {
  $env:PGPASSWORD = $plain
  $out = & $psql -U postgres -h $PgHost -p $Port -w -At -c "SELECT 'WORKS';" 2>&1
  # Clear it from this session straight away.
  $env:PGPASSWORD = ""
  $plain = $null

  if ($out -match "WORKS") {
    Write-Host "`nThat password WORKS." -ForegroundColor Green
    Write-Host "You are ready. Next:"
    Write-Host "  1. open .env and replace PUT_YOUR_PASSWORD_HERE with a password you invent"
    Write-Host "  2. run  .\standalone\setup.ps1  and type this postgres password when asked"
    exit 0
  }
  Write-Host "`nThat password did NOT work." -ForegroundColor Red
  Write-Host ("  server said: {0}" -f ($out | Select-Object -First 1))
}

Write-Host @"

=== Forgotten it? Reset it. ===

You do not need to reinstall PostgreSQL. The procedure is to let yourself in once
without a password, set a new one, then lock the door again. It needs an ADMIN
PowerShell, because the config file is protected.

  1. Open PowerShell as Administrator.

  2. Find the config file:

       `$conf = "C:\Program Files\PostgreSQL\18\data\pg_hba.conf"

  3. Back it up, so you can always get back:

       Copy-Item `$conf "`$conf.backup"

  4. Change the local login method to `trust`, which means "no password":

       (Get-Content `$conf) -replace '^(host\s+all\s+all\s+127\.0\.0\.1/32\s+)\S+', '`$1trust' ``
         -replace '^(host\s+all\s+all\s+::1/128\s+)\S+', '`$1trust' | Set-Content `$conf -Encoding utf8

  5. Restart the service so it reads the change:

       Restart-Service postgresql-x64-18

  6. Set a new password. Pick one you will keep:

       & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -h localhost ``
         -c "ALTER USER postgres PASSWORD 'your-new-password';"

  7. IMPORTANT - put the lock back. Leaving `trust` on means anyone on this machine
     can log in as the database superuser with no password:

       Copy-Item "`$conf.backup" `$conf -Force
       Restart-Service postgresql-x64-18

  8. Run this script again to confirm the new password works.

Step 7 is not optional. If you stop after step 6 the database is wide open.

=== Or skip the superuser entirely ===

If you would rather not touch any of that, there is another route: run a SECOND
PostgreSQL of your own, in a folder you own, where you are the superuser and no
password is involved at all.

  & "C:\Program Files\PostgreSQL\18\bin\initdb.exe" -D "`$HOME\ngao-db" -U ngao -A trust
  & "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" -D "`$HOME\ngao-db" ``
      -o "-p 5433 -c listen_addresses=localhost" -l "`$HOME\ngao-db\server.log" start
  & "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -h localhost -p 5433 -U ngao ngao

Then in .env use, with no password at all:

  DATABASE_URL=postgresql://ngao@localhost:5433/ngao

This is exactly how the standalone stack was tested. It runs on port 5433, leaves your
existing PostgreSQL on 5432 completely alone, and `trust` is acceptable here because it
only accepts connections from this machine. Start it again after a reboot with the
pg_ctl line above.
"@
