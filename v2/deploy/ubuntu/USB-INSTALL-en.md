# Pi-FIDS USB display application setup (2026-12-05)

Fresh installations after OS setup. One kit supports signage, departures and arrivals. Register the purpose/image on the manager and issue a separate terminal connection JSON for each PC. No credentials are included in the public kit.

## Windows 10 Pro / 11, 64-bit
1. Sign in as the display account, with administrator rights. Microsoft Edge is required.
2. Extract the entire ZIP onto USB or a local folder. Do not run inside the ZIP.
3. Right-click `Install-Display.cmd` and select Run as administrator. Cancel if elevation asks for a different user's credentials; use the display administrator account.
4. Select the terminal connection JSON. Setup verifies its feed identity before installation.
5. Answer `y` to disable AC display-off, sleep, hibernation and this user's screen saver. Battery settings are preserved.
6. Configure Windows automatic sign-in separately on the PC, for example with Microsoft Sysinternals Autologon. Never store a Windows password in a batch file or connection JSON. Check organizational lock policies, sign-in requirements and Dynamic lock separately.
7. Reboot and verify unattended login, full-screen display and On-Line status.

Check only, from administrator PowerShell:
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Install-Display.ps1 -ConnectionFile "terminal.connection.json" -CheckOnly`

## Ubuntu 24.04 LTS Desktop, 64-bit
1. Extract the tar.gz and open a terminal as the display desktop account. Do not run the whole installer with sudo.
2. From the extracted folder run `bash ./Install-Display.sh`.
3. Enter or drag the terminal connection JSON path. Confirm the airport, terminal ID and manager address, then answer `y`.
4. If needed, choose Chromium installation. Internet access is required for this download; with a browser already installed, application setup only needs LAN access to the manager.
5. Choose screen blank/automatic lock/AC sleep settings, automatic desktop login and manager time synchronization. The last two require administrator authentication.
6. Reboot and verify unattended login, full-screen display and On-Line status. Saved Wi-Fi secrets may require a separate keyring unlock; verify the physical screen without interaction.

Connection check without changes:
`bash ./Install-Display.sh --connection /path/to/terminal.connection.json --check-only`

## Scope and recovery
Existing installations are preserved. If a later configuration step fails, inspect the installed service and finish the remaining settings instead of deleting or reinstalling it. The scripts do not set airport IPs, register terminals, upload images, reinstall the OS or change BIOS. Applications and credentials are copied locally, so USB is removable afterwards. Protect and remove temporary USB copies of terminal credentials. Startup runs after the display account logs in.

The manager must have correct time. Ubuntu's 30-second root-distance limit accommodates the Windows LAN clock; it is not a guarantee of clock accuracy. BIOS power-on after power loss must be configured and tested separately.

Windows backs up power schemes and screen-saver values under `%LOCALAPPDATA%\MKM\PiFidsDisplay\data\power-before-*`; original time settings are also in data. To restore a plan, use `powercfg /import` on the saved .pow and `powercfg /setactive` with the returned GUID. Restore screen-saver values recorded in settings.json.

Ubuntu saves prior desktop values in `~/.local/share/pi-fids-display/data/desktop-before.json`; restore each schema/key/value with `gsettings set`. Dated root-only backups of GDM and timesyncd are in `/var/backups/mkm-pifids-display/`. Restore the corresponding files with administrator permission and restart timesyncd. A `90-pifids.conf.did-not-exist` marker means the added drop-in should be removed to restore the original state.
