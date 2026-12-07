param([Parameter(Mandatory=$true)][string]$BackupDirectory)
$ErrorActionPreference='Stop'
# Record the active scheme and current-user screen settings before modification.
$active=(& powercfg.exe /getactivescheme | Out-String)
if($LASTEXITCODE -ne 0){throw 'Cannot identify the active power scheme'}
$match=[regex]::Match($active,'[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}')
if(-not $match.Success){throw 'Cannot identify the active power scheme GUID'}
$scheme=$match.Value
$stamp=Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$folder=Join-Path $BackupDirectory ('power-before-'+$stamp)
New-Item -ItemType Directory -Path $folder | Out-Null
& powercfg.exe /export (Join-Path $folder 'active-scheme.pow') $scheme
if($LASTEXITCODE -ne 0){throw 'Cannot back up the active power scheme'}
$screen='HKCU:\Control Panel\Desktop'
$item=Get-ItemProperty -LiteralPath $screen
$values=@{}
foreach($key in @('ScreenSaveActive','ScreenSaverIsSecure','ScreenSaveTimeOut')){
 $property=$item.PSObject.Properties[$key]
 $values[$key]=@{exists=($null -ne $property);value=$(if($property){$property.Value}else{$null})}
}
@{scheme=$scheme;desktop=$values} | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $folder 'settings.json') -Encoding UTF8
foreach($option in @('monitor-timeout-ac','standby-timeout-ac','hibernate-timeout-ac')){
 & powercfg.exe /change $option 0
 if($LASTEXITCODE -ne 0){throw ('Cannot configure '+$option)}
}
Set-ItemProperty -LiteralPath $screen -Name ScreenSaveActive -Value '0'
Write-Host ('AC display-off/sleep and current-user screen saver disabled. Backup: '+$folder)
Write-Host 'Battery power settings and organization lock policies are unchanged. Verify Windows Sign-in options and Dynamic lock on the PC.'
