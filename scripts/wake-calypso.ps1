# Wake the laptop (Calypso) from this PC with Wake-on-LAN. Needs no Argus: use it when Argus doesn't answer.
# Reads power.laptop_macs / power.laptop_ip from argus.yaml; or pass MACs: .\scripts\wake-calypso.ps1 34:73:5A:C1:29:3B
# The laptop needs its cable plugged in and Wake-on-LAN on (deploy/linux/laptop-wol-setup.sh, then the BIOS).
param([string[]]$Mac, [string]$Ip, [switch]$NoPause)
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
$args2 = @("-m", "argus.devices.wake_laptop")
foreach ($m in $Mac) { $args2 += @("--mac", $m) }
if ($Ip) { $args2 += @("--ip", $Ip) }
Push-Location $root
try { & $py @args2 } finally { Pop-Location }
if (-not $NoPause) { Read-Host "Press Enter to close" | Out-Null }  # double-clicked: keep the window open
