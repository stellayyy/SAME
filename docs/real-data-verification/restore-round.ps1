[CmdletBinding()]
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
$taskRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$baseline = Join-Path $PSScriptRoot 'diagnosis\baseline'
$relativePaths = @('client_bridge.py','core\io\readers.py','wwwroot\preview.js','core\algorithms\scripts\attribute\gwr_attribute.R','core\algorithms\scripts\attribute\gwr_bandwidth.R','SAME.Client.exe')
$plans = foreach ($relative in $relativePaths) {
    $target = [IO.Path]::GetFullPath((Join-Path $taskRoot $relative))
    if (-not $target.StartsWith($taskRoot + [IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) { throw "Outside SAME-main: $target" }
    $source = if ($relative -eq 'SAME.Client.exe') { Join-Path $PSScriptRoot 'diagnosis\before-build\SAME.Client.exe' } else { Join-Path $baseline $relative }
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "Missing backup: $source" }
    [PSCustomObject]@{ Relative=$relative; Source=$source; Target=$target }
}
$plans | Select-Object Relative,Target | Format-Table -AutoSize
if (-not $Apply) { Write-Output 'Preview only. Close SAME.Client.exe, then add -Apply to restore this round. User projects and client-host.json are excluded.'; return }
$archive = Join-Path $PSScriptRoot ('diagnosis\before-restore-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Path $archive | Out-Null
foreach ($plan in $plans) {
    if (Test-Path -LiteralPath $plan.Target -PathType Leaf) {
        $saved = Join-Path $archive $plan.Relative
        New-Item -ItemType Directory -Path (Split-Path -Parent $saved) -Force | Out-Null
        Copy-Item -LiteralPath $plan.Target -Destination $saved
    }
}
foreach ($plan in $plans) { Copy-Item -LiteralPath $plan.Source -Destination $plan.Target -Force }
$newHelper = [IO.Path]::GetFullPath((Join-Path $taskRoot 'core\io\excel.py'))
if (-not $newHelper.StartsWith($taskRoot + [IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid helper path' }
if (Test-Path -LiteralPath $newHelper -PathType Leaf) {
    $helperArchive = Join-Path $archive 'core\io\excel.py'
    New-Item -ItemType Directory -Path (Split-Path -Parent $helperArchive) -Force | Out-Null
    Move-Item -LiteralPath $newHelper -Destination $helperArchive
}
Write-Output "Restored. Current versions were preserved at: $archive"
