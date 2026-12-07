param([Parameter(Mandatory=$true)][string]$LanAddress)
$ErrorActionPreference='Stop'
for($i=0;$i -lt 90;$i++){
 try{
  $ip=Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LanAddress -ErrorAction SilentlyContinue|Select-Object -First 1
  if($ip){
   $p=Get-NetConnectionProfile -InterfaceIndex $ip.InterfaceIndex -ErrorAction SilentlyContinue
   if($p){
    if($p.NetworkCategory -eq 'DomainAuthenticated'){exit 0}
    if($p.NetworkCategory -ne 'Private'){$p|Set-NetConnectionProfile -NetworkCategory Private -ErrorAction Stop}
    exit 0
   }
  }
 }catch{ }
 Start-Sleep -Seconds 2
}
throw 'Airport LAN profile did not become available within 180 seconds'
