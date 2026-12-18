# Pi-FIDS V2 Operator Quick Guide

ROR | English | Public generic edition v1.0 | 7 December 2026

Obtain the site-addressed handout securely from the installer. This public edition excludes site-specific network addresses.

Flight changes reach displays only after Publish draft. Signage changes apply after saving. Always check the intended physical screen after an operation.

## 1  Start work and sign in

- Use Wi-Fi with access to the airport LAN. On an iPad or Mac, open the active manager's URL.

- Operating on 01: use the primary console URL supplied by the installer (TCP 8806).

- Operating on 02: use the standby console URL supplied by the installer (TCP 8806).

- On the manager itself, open Pi-FIDS Management or http://127.0.0.1:8800/ .

- Sign in with the Pi-FIDS ID and password provided by your administrator. This is separate from Windows/Ubuntu sign-in.

- Verify airport ROR, local date/time (Pacific/Palau, UTC+09:00) and today's published flights. Confirm On-Line and check the physical displays.

## 2  Add, change or delete flights, then publish

1. In menu 1, Flight information management, check the service date and flight. Choose Add flight, or Edit in the draft list.

1. Check departure/arrival, destination/origin, scheduled time, estimated/actual times and their dates, gate and remarks. Save the draft. For arrivals, select the origin.

1. To delete a flight, confirm its identity and service date. Deletions also require publication before the display changes.

1. Review the entire draft, then choose Publish draft. Publication includes other pending changes, so check with the relevant operator before publishing.

1. Verify the published list and the intended physical departure/arrival screen.

Delay past midnight: keep the original service date and set the estimated/actual date to the next day. Example: a 7 December 23:55 flight delayed to 8 December 00:30 keeps service date 7 December and estimated date 8 December.

## 3  Change check-in or gate signage

1. In menu 2, Check-in & gate displays, select the terminal and verify its name and ID. Check-in: RORFCA01–14. Gates: RORFGE11/21/31/41/51/61.

1. Select the required registered flight, airline, signage image or other available content, then save the screen selection.

1. Check the intended physical screen. This operation is separate from Publish draft in menu 1.

## 4  When something is wrong

- Off-Line: check manager/display power and LAN. On-Line means communication with the manager, not Internet access. A cached screen alone does not prove current reception.

- Missing flight: check publication, service date, departure/arrival and display start/expiry times. Expired flights disappear even while disconnected. Contact the administrator before creating a duplicate.

- Unchanged signage: match the selected terminal name/ID to the screen's physical location. Uploading an image alone does not assign it to a terminal.

- Cannot open on iPad/Mac: verify Wi-Fi and the active 01/02 URL, including :8806. Guest Wi-Fi may have no route to the airport LAN.

- An administrator performs 01/02 switchover. After confirmation, reopen the target manager's URL. Do not independently change IP addresses, terminal credentials or time sources.

## 5  Handover and support

- Check for unpublished work. Hand over publication/display checks and unresolved issues. Ask the administrator for any required backup.

- Stopping the manager makes displays Off-Line. Follow the administrator's instructions before stopping or restarting it. Sign out on shared iPads/Macs when finished.

- For support, record time, manager 01/02, terminal ID, action, error text and physical-screen status. Do not attach passwords or terminal credentials.

See Pi-FIDS V2 User Guide English v1.2 for detailed operations. Terminal enrollment, image registration, user/time management and recovery are administrator tasks.


For an authenticated LAN console, the site administrator can add routed client networks
to `managementLan.additionalAllowedSubnets` in the manager's `data/site.json`.
Use a JSON array of private IPv4 CIDRs. The existing `allowedSubnet` continues to
cover the local interface. Restart the manager after editing the site configuration.

The terminal ID in display management includes a feed status indicator. On-Line
means the primary manager successfully served an authenticated feed to that
terminal within 60 seconds. Off-Line means no successful feed in the window.
A standby manager, or a newly started manager without a full observation window,
shows Unknown where it cannot confirm the status. The indicator describes feed
delivery; a terminal can continue displaying its cached data offline.

Timed Remote Support also offers 120 minutes when the site Windows support broker
has the matching 120-minute update. The existing expiration and disconnect
behavior applies.
