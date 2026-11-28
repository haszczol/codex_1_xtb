[CmdletBinding()]
param([switch]$EnableStartup)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw 'Install Python 3.12 x64 with the Windows Python Launcher from python.org.'
}
py -3.12 -c "import struct; assert struct.calcsize('P') == 8"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 x64 is required.' }
py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment setup failed.' }
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $Python -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $Python -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw 'Acceptance tests failed.' }
& $Python -m quantdesk init
if ($LASTEXITCODE -ne 0) { throw 'Database initialization failed.' }
if ($EnableStartup) {
    $Shell = New-Object -ComObject WScript.Shell
    $Startup = [Environment]::GetFolderPath('Startup')
    $Link = $Shell.CreateShortcut((Join-Path $Startup 'QuantDesk.lnk'))
    $Link.TargetPath = Join-Path $PSScriptRoot 'launch.cmd'
    $Link.WorkingDirectory = $PSScriptRoot
    $Link.Save()
}
