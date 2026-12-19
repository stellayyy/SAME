@echo off
setlocal
cd /d "%~dp0"
set "same_python=%~dp0.venv\Scripts\python.exe"
if not exist "%same_python%" (
  for %%I in (python.exe) do set "same_python=%%~$PATH:I"
)
if not defined same_python (
  echo Python was not found. Run setup_client.bat to create the client environment.
  pause
  exit /b 1
)
"%same_python%" -X utf8 -B -m tools.check_portal_connections
set "check_status=%errorlevel%"
pause
exit /b %check_status%
