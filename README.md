# Pi-FIDS V2 — ROR Render demo

Separate Linux demo only. Do not deploy this as a Windows update, reuse production credentials, or point production displays at it. Shares the common Pi-FIDS V2 application synchronized from the 19 December field baseline (4e4b66c), with a demo-specific entry point and controls. The default demo arrivals board shows baggage belt instead of gate. Credential-free Windows manager/display and Ubuntu display kits are built separately for download.

Create a separate Render Blueprint from this directory as the repository root. It requests a paid single-instance Python web service and a dedicated persistent disk. Set DEMO_ORIGIN to the final HTTPS service origin; set a demo-admin password of at least 12 characters and a distinct random URL-safe display token (32–128 characters). Configure ROR_FDD_ORIGIN and the ROR organization/airport UUIDs. Set ROR_FDD_TOKEN to a separately issued, ROR-only, pi-fids read-only token. Enter secrets in Render; do not commit them. Production schedules are fetched read-only; preview releases are rejected.

Sign in as demo-admin. In the flight management screen select an operating date in the published ROR schedule and use check → import → publish. Open /demo to switch between Departures, Check-in and Gate. The two included images are test artwork. The demo opens on an empty departures board until data is published. After the initial import and publication, the Windows V2 daily rollover projects and publishes each Palau local day from the saved schedule. Flight Web checks still require an explicit operator action.

For a demo display PC, use the existing HTTPS receiver with a locally created private connection.json containing source (DEMO_ORIGIN), airport (ROR), timezone (Pacific/Palau), displayId (ror-demo) and token (DEMO_DISPLAY_TOKEN). Use a distinct receiver database and browser profile; the receiver listens on localhost and Edge Kiosk opens its local /display?airport=ROR&displayId=ror-demo&kiosk=1. Never transfer ROR_FDD_TOKEN to the display PC.

Render readiness endpoint: /healthz. Writes require a matching HTTPS Origin and an authenticated manager, except login. Setup, Windows clock changes and automatic upstream mode are disabled. The terminal token only grants the published feed and its referenced assets. Keep this service and its credentials separate from the Windows deployment.

## Render acceptance record — 2026-11-15

- Runtime: demo commit `8f2f8a2`, based on Windows V2 `b01ef1c`.
- ROR publication version 3: imported and published HB8235 and HB8236 for 2026-11-16. Verified departures, check-in and boarding gate on the demo. The check-in and gate previews were reloaded to verify the selected artwork.
- On the previous demo runtime `e0cc14f`, Chrome network emulation showed yellow Off-Line while HB8235 remained visible, then green On-Line after restoring the network without reloading.
- On the synchronized runtime, edited HB8235 to baggage belt 1 and published the demo draft. The Japanese arrivals preview showed 1 under 手荷物受取. The separate `ror-arrival-preview` terminal uses an arrival display lead time of 2040 minutes to show the next-day flight during verification.

## Shared update — 2026-12-01

Synchronized common display retry/recovery, localized file/date controls, seasonal tab highlighting, production console text and backup handling from Windows commit `2a4d1c9`. Saved demo seasonal edits remain in their existing table and take effect on the next Palau daily rollout; Flight Web reception remains manual. The accepted Japanese arrival label remains 手荷物受取. No production database, credentials, topology or SSH keys are copied.

The hosted wrapper explicitly rejects handover, peer control, SSH/Tailscale and OS clock changes. It does not load the Windows handover/remote-support scripts. Common Windows helper code is present only as shared/package source, with no provisioned peer or background task. This update targets only `pi-fids-ror-demo` on `demo/ror-render`; existing Windows machines and Pi-Access services are unchanged.

December 7 distribution version: `v2-20261207.1`, with Japanese and English guides in all kits and the Windows clock helper in the manager kit. The existing official Python 3.13.17 runtime is retained for the Render-built Windows kits. Physical installation acceptance is separate from download verification.


## Shared update — 2026-12-07

Synchronized the common application from V2 commit `c60cda9`: ROR six-row boards, centered/scrolling destinations, lower-left airport logo, 100-image limit, HTTP-safe preview recovery and current Windows/Ubuntu USB entry points. Separate Japanese and English operator Quick Guides are included in the source and download kits. The existing hosted database, upstream settings, demo credentials and seasonal edits are retained. The HTTPS wrapper continues to block OS/remote-support/handover routes, including the new worker diagnostic route. The update does not provision airport peers or alter airport PCs.

The retained paired-control implementation is explicitly lab-provisioned and does not automatically configure the airport 01/02 addresses. See [release boundaries](docs/release-20261207.md) and the [Japanese](docs/operator-quick-guide-ja.md) or [English](docs/operator-quick-guide-en.md) operator guide.

Public download instructions use installer-supplied console URLs rather than customer network assignments. Site-addressed Quick Guides are distributed separately through the customer handover folder.

## Purpose and records

This Render service is exclusively for MKM internal development, demonstrations and preparation of User Guides and other documents. It is not a production airport manager or airport display source. Site-specific IP assignments, terminal connections and operating credentials are managed separately in Google Drive; the hosted application and generic download kits contain no customer operating database or provisioned airport access.

## December 19 shared application

Hosted build `v2-20261219.1` uses the [December field baseline](docs/release-20261219.md). The common editor handles monthly imports, planned gates and date-range removal. Existing hosted seasonal overrides are migrated on first startup. The operator console shows Daily flights and administrators also have Seasonal schedules. The health endpoint reports the release and deployed Git revision.

## December 24 Palau baseline

Hosted release `v2-20261224.1` uses the shared application from MKM-Airworks/pi-fids@72d6bff (PR #9). The ROR Daily horizon is 48 hours. Passenger preview timing continues to follow demo display settings. Includes seasonal Excel and CSV import, directory deletion previews, optional Japanese airline names and landscape board logo fixes.

The Render wrapper keeps the existing demo data and accounts. It denies field manuals, remote support and switchover operations. No site inventory, host keys, private artwork configuration or live airport database is installed. The downloadable generic Windows and Ubuntu kits use the same shared source.
