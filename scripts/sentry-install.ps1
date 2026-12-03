# Argus Sentry on this PC: build, install, start at boot as SYSTEM. Run in an administrator PowerShell:
#   G:\Projects\argus\scripts\sentry-install.ps1
# It has no network port: the Argus worker asks it over the local pipe \.\pipe\argus-sentry.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $IsAdmin) { throw "Run this in an administrator PowerShell." }
$Cargo = Join-Path $env:USERPROFILE ".cargo\bin\cargo.exe"
if (-not (Test-Path $Cargo)) { throw "Rust isn't installed (winget install Rustlang.Rustup)." }
$MinGw = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter dlltool.exe -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($MinGw) { $env:Path = "$($MinGw.DirectoryName);$env:Path" }
Push-Location (Join-Path $Root "sentry")
try { & $Cargo build --release; if ($LASTEXITCODE -ne 0) { throw "the build failed" } } finally { Pop-Location }
$Dir = Join-Path $env:ProgramData "Argus\sentry"
New-Item -ItemType Directory -Force $Dir | Out-Null
$Exe = Join-Path $Dir "argus-sentry.exe"
Get-Process argus-sentry -ErrorAction SilentlyContinue | Stop-Process -Force -Confirm:$false
Copy-Item (Join-Path $Root "sentry\target\release\argus-sentry.exe") $Exe -Force
# only SYSTEM and administrators may change the program it runs
icacls $Dir /inheritance:r /grant:r "SYSTEM:(OI)(CI)F" "Administrators:(OI)(CI)F" "Users:(OI)(CI)RX" | Out-Null
$Action = New-ScheduledTaskAction -Execute $Exe -Argument "serve"
$Trigger = New-ScheduledTaskTrigger -AtStartup
$Settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$Principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName "Argus Sentry" -Action $Action -Trigger $Trigger -Settings $Settings `
    -Principal $Principal -Force | Out-Null
Start-ScheduledTask -TaskName "Argus Sentry"
Start-Sleep -Seconds 2
& $Exe --version
Write-Host "Argus Sentry installed and running. Helios > Security shows this PC within a minute." -ForegroundColor Green
