# Shared helpers for the Windows scripts. Works in Windows PowerShell 5.1 and PowerShell 7.
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Root
$env:PYTHONUTF8 = "1"

if ($IsLinux -or $IsMacOS) { $VenvPython = Join-Path $Root ".venv/bin/python" }
else { $VenvPython = Join-Path $Root ".venv\Scripts\python.exe" }

# These helpers read $args directly (no param block) so that flags such as -v are passed
# to Python instead of being taken as PowerShell's own -Verbose switch.
function Invoke-Native {
    # Run a program and stop the script if it fails (PowerShell does not do this for .exe files).
    $exe = $args[0]
    $rest = @($args | Select-Object -Skip 1 | ForEach-Object { $_ })
    & $exe @rest
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $exe $($rest -join ' ')" }
}

function Invoke-Manage {
    $rest = @($args | ForEach-Object { $_ })
    Invoke-Native $VenvPython "manage.py" @rest
}

function Assert-Setup {
    if (-not (Test-Path $VenvPython)) {
        throw "Run scripts\windows\setup.ps1 first (no .venv folder found in $Root)."
    }
}
