<#
.SYNOPSIS
  Run the automated tests. Pass test labels to run only some, e.g. tests.test_backoffice
#>
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Labels)
. (Join-Path $PSScriptRoot "common.ps1")
Assert-Setup
if (-not $Labels) { $Labels = @("tests") }
Invoke-Manage (@("test") + $Labels)
