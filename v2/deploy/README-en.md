# Pi-FIDS V2 installation and update guide (2026-12-01)

## Fresh installation
1. Extract the ZIP or tar.gz and follow START-HERE.html for your operating system.
2. On Windows, use Install-Manager.cmd or Install-Display.cmd. On Ubuntu follow the documented install.py procedure.
3. Create the administrator on first launch. Public packages contain no shared password or terminal connection credentials.
4. Issue a separate terminal connection file in section 3. Its connection token is separate from SSH keys and does not grant remote OS login.
5. Each manager serves both Windows and Ubuntu display packages at /downloads. Both display operating systems can connect to one manager. Physical mixed-OS acceptance testing remains pending.

## Existing installations
Back up operational data, settings and credentials before an update. Do not overwrite an existing installation with fresh-install scripts. Manager packages include both display packages.
Updating distribution archives does not update an installed application. After an installation update, verify reception, the On-Line indicator and recovery after restart.

## Included functionality and provisioning
Includes receiver retries, daily/seasonal schedules, CSV templates and operating weeks, Japanese/English console controls, arrival baggage collection, primary host identification, the Windows clock helper, display downloads, enrolled remote support and administrator handover controls.
Handover and hourly verified snapshot retrieval require individual Windows peer provisioning, restricted SSH commands and keys, and time-source setup. The tested live topology is specific to the Boso lab; extracting a kit does not provision redundancy. Reconfigure and retest before changing to airport IP addresses.
The authenticated LAN console is opt-in through site.json managementLan.enabled, allowedSubnet and port. An explicit private interface, permitted subnet and corresponding firewall rule are required. It is disabled by default.
Tailscale requires device enrollment and service setup. Device secrets and passwords are not distributed.

## Operational checks
For emergency handover, physically isolate the failed primary and acknowledge the last verified snapshot timestamp and possible lost changes. Promotion is manual. On return, transfer current operational data back and verify display and time-source recovery.
The standby trial PC's manual-only Windows Update policy is a machine-specific setting; these kits do not disable updates. Administrators must schedule manual security maintenance for machines with that policy.
Configure BIOS power-on after power loss separately on each PC. The kit does not alter BIOS settings.
Fresh replacement-PC installation/recovery acceptance and physical Ubuntu mixed-OS tests remain pending.
