param([Parameter(Mandatory=$true)][string]$LanAddress)
$ErrorActionPreference='Stop'
$r="$env:LOCALAPPDATA\MKM\PiFidsManager"
Start-Transcript -Path "$r\data\network-fix-20261206\task-install.log" -Append
try {
 $helper="$r\Ensure-Airport-LanPrivate.ps1"
 $a=New-ScheduledTaskAction -Execute powershell.exe -Argument ('-NoProfile -ExecutionPolicy Bypass -File "'+$helper+'" -LanAddress "'+$LanAddress+'"')
 $p=New-ScheduledTaskPrincipal -UserId mkmadmin -LogonType Interactive -RunLevel Highest
 $t=New-ScheduledTaskTrigger -AtLogOn -User mkmadmin
 $s=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
 Register-ScheduledTask -TaskName MKM-PiFids-AirportLAN-Private -Action $a -Principal $p -Trigger $t -Settings $s -Force|Out-Null
 [xml]$xml=Export-ScheduledTask -TaskName MKM-PiFids-AirportLAN-Private
 $ns=$xml.DocumentElement.NamespaceURI
 $e=$xml.CreateElement('EventTrigger',$ns)
 $en=$xml.CreateElement('Enabled',$ns);$en.InnerText='true';$e.AppendChild($en)|Out-Null
 $sub=$xml.CreateElement('Subscription',$ns)
 $sub.InnerText='<QueryList><Query Id="0" Path="Microsoft-Windows-NetworkProfile/Operational"><Select Path="Microsoft-Windows-NetworkProfile/Operational">*[System[(EventID=10000)]]</Select></Query></QueryList>'
 $e.AppendChild($sub)|Out-Null
 $xml.Task.Triggers.AppendChild($e)|Out-Null
 Register-ScheduledTask -TaskName MKM-PiFids-AirportLAN-Private -Xml $xml.OuterXml -Force|Out-Null
 Start-ScheduledTask MKM-PiFids-AirportLAN-Private
 'LOGON_AND_NETWORK_EVENT_TASK_INSTALLED'
}finally{Stop-Transcript}
