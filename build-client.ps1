$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) { throw "Python 3 was not found. Install Python 3 or run setup_client.bat first." }
    $python = $pythonCommand.Source
}

& $python tools\client_bundle.py extract
if ($LASTEXITCODE -ne 0) { throw "Could not extract the SAME.Client host references." }

dotnet build host\SAME.Client.csproj --configuration Release --verbosity minimal
if ($LASTEXITCODE -ne 0) { throw "SAME.Client host build failed." }

& $python tools\client_bundle.py package
if ($LASTEXITCODE -ne 0) { throw "Could not package the SAME.Client application." }

$updated = Join-Path $PSScriptRoot "SAME.Client.updated.exe"
$client = Join-Path $PSScriptRoot "SAME.Client.exe"
if (-not (Test-Path -LiteralPath $updated)) { throw "Updated SAME.Client executable was not created." }
try {
    Move-Item -LiteralPath $updated -Destination $client -Force
    Write-Host "SAME.Client.exe updated. Original executable is retained in .runtime\SAME.Client.original.exe."
}
catch {
    $next = Join-Path $PSScriptRoot "SAME.Client.next.exe"
    Move-Item -LiteralPath $updated -Destination $next -Force
    Write-Host "SAME.Client.exe is in use. The rebuilt client is available as SAME.Client.next.exe."
}
