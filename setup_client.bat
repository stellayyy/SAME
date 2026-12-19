@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Creating project virtual environment...
  python -m venv .venv
  if errorlevel 1 (echo Failed to create .venv.& pause& exit /b 1)
)
echo Installing or updating desktop client dependencies...
set "PIP_NO_INDEX="
set "PIP_CERT="
set "CURL_CA_BUNDLE="
set "REQUESTS_CA_BUNDLE="
set "SSL_CERT_FILE="
".venv\Scripts\python.exe" -m pip install --cert ".venv\Lib\site-packages\pip\_vendor\certifi\cacert.pem" -r requirements.txt
if errorlevel 1 (echo Dependency installation failed.& pause& exit /b 1)
echo Setup complete. You can now double-click SAME.Client.exe.
pause
