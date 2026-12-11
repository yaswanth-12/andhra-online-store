<#
.SYNOPSIS
  Run the store's periodic jobs in a loop (the Windows equivalent of the Linux cron entries).
  Every 5 minutes: expire unpaid orders. Every hour: refresh order priorities.
.PARAMETER Once
  Run each job one time and exit (useful from Windows Task Scheduler).
#>
param([switch]$Once)
. (Join-Path $PSScriptRoot "common.ps1")
Assert-Setup

$lastHour = ""
while ($true) {
    try { Invoke-Manage expire_pending_orders } catch { Write-Warning $_ }
    $hour = (Get-Date).ToString("yyyyMMddHH")
    if ($Once -or $hour -ne $lastHour) {
        try { Invoke-Manage refresh_priorities } catch { Write-Warning $_ }
        $lastHour = $hour
    }
    if ($Once) { break }
    Start-Sleep -Seconds 300
}
