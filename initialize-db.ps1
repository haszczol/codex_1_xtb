param([string]$Database)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$Python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if ($Database) { & $Python -m quantdesk --db $Database init }
else { & $Python -m quantdesk init }
if ($LASTEXITCODE -ne 0) { throw 'Database initialization failed.' }
