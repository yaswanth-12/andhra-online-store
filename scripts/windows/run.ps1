<#
.SYNOPSIS
  Start the store on http://localhost:8000 (store) and http://localhost:8000/staff/ (back office).
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\windows\run.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\windows\run.ps1 -Port 8080 -Jobs
#>
param(
    [int]$Port = 8000,
    [switch]$Jobs,      # also run the periodic jobs (expire unpaid orders, refresh priorities) in the background
    [switch]$Waitress   # serve with waitress instead of the development server (for a Windows test server)
)
. (Join-Path $PSScriptRoot "common.ps1")
Assert-Setup
Invoke-Manage migrate --noinput -v 0

$jobProcess = $null
if ($Jobs) {
    $shell = (Get-Process -Id $PID).Path
    $jobProcess = Start-Process -FilePath $shell -PassThru -NoNewWindow -ArgumentList @(
        "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $PSScriptRoot "jobs.ps1"))
    Write-Host "Periodic jobs running in the background (process $($jobProcess.Id))."
}

try {
    Write-Host "Store:       http://localhost:$Port/" -ForegroundColor Green
    Write-Host "Back office: http://localhost:$Port/staff/" -ForegroundColor Green
    Write-Host "Press Ctrl+C to stop."
    if ($Waitress) {
        Invoke-Manage collectstatic --noinput -v 0
        Invoke-Native $VenvPython -m waitress "--listen=127.0.0.1:$Port" config.wsgi:application
    } else {
        Invoke-Manage runserver "127.0.0.1:$Port"
    }
} finally {
    if ($jobProcess -and -not $jobProcess.HasExited) { Stop-Process -Id $jobProcess.Id -Force }
}
