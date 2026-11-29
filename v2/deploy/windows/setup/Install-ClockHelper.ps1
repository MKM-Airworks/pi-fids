param([string]$ManagerRoot="$env:LOCALAPPDATA\MKM\PiFidsManager")
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new()
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
$principal=New-Object Security.Principal.WindowsPrincipal($identity)
if(-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Run as administrator'}
$helper=Join-Path $env:ProgramFiles 'MKM\PiFidsClockService'
$managerConfig=Join-Path $ManagerRoot 'data\clock-service.json'
if(!(Test-Path "$ManagerRoot\Run-Manager.pyw")){throw 'Install Pi-FIDS Manager first'}
if(Get-NetTCPConnection -LocalPort 8801 -State Listen -ErrorAction SilentlyContinue){throw 'Port 8801 is already occupied'}
New-Item -ItemType Directory -Force $helper | Out-Null
& icacls.exe $helper /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' | Out-Null
if($LASTEXITCODE -ne 0){throw 'Failed to protect clock helper directory'}
Copy-Item "$ManagerRoot\runtime" $helper -Recurse -Force
Copy-Item "$PSScriptRoot\clock_helper.py" $helper -Force
$signature=Get-AuthenticodeSignature "$helper\runtime\pythonw.exe"
if($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation'){throw 'Python runtime signature invalid'}
$bytes=New-Object byte[] 32
$rng=[Security.Cryptography.RandomNumberGenerator]::Create()
try {$rng.GetBytes($bytes)}finally{$rng.Dispose()}
$token=[BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()
$config=@{baseUrl='http://127.0.0.1:8801';token=$token} | ConvertTo-Json
$utf8=New-Object Text.UTF8Encoding($false)
[IO.File]::WriteAllText("$helper\clock-service.json",$config,$utf8)
& icacls.exe "$helper\clock-service.json" /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
if($LASTEXITCODE -ne 0){throw 'Failed to protect helper credential'}
& icacls.exe $helper /setowner '*S-1-5-32-544' /T /C | Out-Null
if($LASTEXITCODE -ne 0){throw 'Failed to set protected owner'}
[IO.File]::WriteAllText($managerConfig,$config,$utf8)
& icacls.exe $managerConfig /inheritance:r /grant:r ($identity.Name+':R') '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
if($LASTEXITCODE -ne 0){throw 'Failed to protect manager credential'}
$launcher=Join-Path $ManagerRoot 'Run-Manager.pyw'
$text=[IO.File]::ReadAllText($launcher)
if($text -notmatch '--clock-service'){
 Copy-Item $launcher "$ManagerRoot\data\Run-Manager.before-clock.pyw" -Force
 $anchor="runpy.run_module('pifids', run_name='__main__')"
 if(-not $text.Contains($anchor)){throw 'Unexpected manager launcher'}
 $addition="if (root / 'data' / 'clock-service.json').exists():`n    sys.argv += ['--clock-service', str(root / 'data' / 'clock-service.json')]`n"
 [IO.File]::WriteAllText($launcher,$text.Replace($anchor,$addition+$anchor),$utf8)
}
$action=New-ScheduledTaskAction -Execute "$helper\runtime\pythonw.exe" -Argument ('-I "'+$helper+'\clock_helper.py" --config "'+$helper+'\clock-service.json"') -WorkingDirectory $helper
$settings=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName MKM-PiFidsClock-Service -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) -User SYSTEM -RunLevel Highest -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName MKM-PiFidsClock-Service
$status=$null
for($i=0;$i -lt 20;$i++){
 try {$status=Invoke-RestMethod 'http://127.0.0.1:8801/status' -Headers @{Authorization="Bearer $token"};break}catch{Start-Sleep -Seconds 1}
}
if(-not $status.canSetSystemTime){throw 'Clock helper health check failed'}
$status | ConvertTo-Json
if((Get-ScheduledTask -TaskName MKM-PiFidsManager-Service).State -eq 'Running'){
 Stop-ScheduledTask -TaskName MKM-PiFidsManager-Service
}
for($i=0;$i -lt 20;$i++){
 if(!(Get-NetTCPConnection -LocalPort 8800 -State Listen -ErrorAction SilentlyContinue)){break}
 Start-Sleep -Milliseconds 250
}
Start-ScheduledTask -TaskName MKM-PiFidsManager-Service
'Clock helper installed; sign in again to the manager'
