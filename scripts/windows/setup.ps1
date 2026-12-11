<#
.SYNOPSIS
  One-time local setup on Windows: virtual environment, packages, database and demo data.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1 -SkipDemo
#>
param(
    [switch]$SkipDemo,       # create an empty store (no demo catalogue, staff or orders)
    [string]$AdminPassword   # password for admin@example.com and the demo staff; asked for if left out
)
. (Join-Path $PSScriptRoot "common.ps1")

function Find-Python {
    # Prefer the "py" launcher from python.org; "python" may be the Microsoft Store shortcut.
    $candidates = @(@("py", "-3.13"), @("py", "-3.12"), @("py", "-3.14"), @("py", "-3"), @("python"), @("python3"))
    foreach ($c in $candidates) {
        if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
        $extra = @($c | Select-Object -Skip 1)
        try {
            $ok = & $c[0] @extra -c "import sys; print(sys.version_info >= (3, 12))" 2>$null
            if ($LASTEXITCODE -eq 0 -and "$ok".Trim() -eq "True") { return ,$c }
        } catch { }
    }
    throw "Python 3.12 or newer was not found. Install it from https://www.python.org/downloads/windows/ (tick 'Add python.exe to PATH'), then run this again."
}

Write-Host "== Andhra Online Store: Windows setup ==" -ForegroundColor Cyan

if (-not (Test-Path $VenvPython)) {
    $py = Find-Python
    Write-Host "Creating .venv with: $($py -join ' ')"
    $extra = @($py | Select-Object -Skip 1)
    Invoke-Native $py[0] (@($extra) + @("-m", "venv", ".venv"))
}

Write-Host "Installing packages (first time takes a minute)..."
Invoke-Native $VenvPython -m pip install --upgrade pip --quiet --disable-pip-version-check
Invoke-Native $VenvPython -m pip install -r requirements.txt --quiet --disable-pip-version-check

$envFile = Join-Path $Root ".env"
if (-not (Test-Path $envFile)) {
    Write-Host "Writing a local .env (development settings, SQLite database)."
    $bytes = New-Object byte[] 48
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secret = [Convert]::ToBase64String($bytes)
    $lines = @(
        "# Local development settings written by scripts\windows\setup.ps1. Never commit this file.",
        "DEBUG=true",
        "SECRET_KEY=$secret",
        "ALLOWED_HOSTS=localhost,127.0.0.1",
        "SITE_URL=http://localhost:8000",
        "PAYMENT_GATEWAY=mock",
        "SMS_BACKEND=console",
        "# Leave DATABASE_URL unset to use db.sqlite3, or point it at PostgreSQL:",
        "# DATABASE_URL=postgres://user:password@localhost:5432/andhra"
    )
    # UTF-8 without a byte order mark, so python-dotenv reads the first line correctly
    [System.IO.File]::WriteAllLines($envFile, $lines, (New-Object System.Text.UTF8Encoding($false)))
} else {
    Write-Host ".env already exists, leaving it as it is."
}

Write-Host "Creating database tables and staff roles..."
Invoke-Manage migrate --noinput -v 0
Invoke-Manage setup_roles

if (-not $SkipDemo) {
    if (-not $AdminPassword) {
        $secure = Read-Host "Choose a password for admin@example.com and the demo staff logins" -AsSecureString
        $AdminPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    }
    if (-not $AdminPassword) { throw "A password is needed for the demo logins." }
    $env:ADMIN_PASSWORD = $AdminPassword
    try {
        Invoke-Manage seed_demo
        Invoke-Manage seed_demo_orders
    } finally {
        Remove-Item Env:ADMIN_PASSWORD -ErrorAction SilentlyContinue
    }
} else {
    Write-Host "Skipping demo data. Create your admin login with: .venv\Scripts\python.exe manage.py createsuperuser"
}

Write-Host ""
Write-Host "Setup complete. Start the site with:  scripts\windows\run.ps1   (or double-click run-windows.bat)" -ForegroundColor Green
