param([Parameter(Mandatory=$true)][string]$LanAddress,[Parameter(Mandatory=$true)][string]$AllowedSubnet)
$ErrorActionPreference='Stop'
$r="$env:LOCALAPPDATA\MKM\PiFidsManager"
$b="$r\data\network-fix-20261206"
New-Item -ItemType Directory $b -Force|Out-Null
if(!(Test-Path "$b\firewall-before.wfw")){netsh advfirewall export "$b\firewall-before.wfw"|Out-Null;if($LASTEXITCODE -ne 0){throw 'Firewall backup failed'}}
$program="$r\runtime\pythonw.exe"
if(Get-NetFirewallRule -Name MKM-PiFidsManager-Python-LAN -ErrorAction SilentlyContinue){Remove-NetFirewallRule -Name MKM-PiFidsManager-Python-LAN}
New-NetFirewallRule -Name MKM-PiFidsManager-Python-LAN -DisplayName 'Pi-FIDS Python only on trusted airport LAN ports' -Direction Inbound -Action Allow -Protocol TCP -LocalAddress $LanAddress -RemoteAddress $AllowedSubnet -LocalPort 8805,8806 -Program $program -Profile Any|Out-Null
foreach($rule in (Get-NetFirewallRule -Enabled True -Direction Inbound|Where-Object {$_.Name -like '*Query User*'})){
 $app=$rule|Get-NetFirewallApplicationFilter
 if($app.Program -ieq $program){$rule|Disable-NetFirewallRule}
}
foreach($name in @('MKM-PiFidsManager-Feed','MKM-PiFidsManager-NTP')){Get-NetFirewallRule -Name $name|Get-NetFirewallAddressFilter|Set-NetFirewallAddressFilter -LocalAddress $LanAddress -RemoteAddress $AllowedSubnet}
Copy-Item "$PSScriptRoot\Ensure-Airport-LanPrivate.ps1" "$r\Ensure-Airport-LanPrivate.ps1" -Force
& "$PSScriptRoot\Install-Airport-LanProfileTask.ps1" -LanAddress $LanAddress
