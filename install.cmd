@echo off
setlocal
cd /d "%~dp0" || exit /b 1

set "STEP=Python 3.12 x64 check"
py -3.12 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.12 x64 with the Windows Python Launcher from python.org.
    goto :failed
)

set "STEP=Virtual environment setup"
py -3.12 -m venv .venv
if errorlevel 1 goto :failed
set "PYTHON=%CD%\.venv\Scripts\python.exe"

set "STEP=Dependency installation"
"%PYTHON%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :failed

set "STEP=Acceptance tests"
"%PYTHON%" -m unittest discover -s tests
if errorlevel 1 goto :failed

set "STEP=Database initialization"
"%PYTHON%" -m quantdesk init
if errorlevel 1 goto :failed

echo Installation complete. Run launch.cmd to open QuantDesk.
exit /b 0

:failed
echo QuantDesk installation failed at: %STEP% 1>&2
exit /b 1
