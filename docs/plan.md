# Rebuild plan

Decided on 2026-11-27. The display had been dark since 2026-11-21, when Pi-hole was updated to v6 and the v5 API the old Python 2 code called disappeared.

## Decisions

1. **Target**: reinstall the Pi (a Pi Zero W, on end-of-life Raspbian 10) with current Raspberry Pi OS Lite 32-bit. The code targets Python 3.11 and newer only.
2. **Deploy**: no Docker; the board is ARMv6 with 430 MB of memory. A git checkout on the Pi follows the `deploy` branch through a systemd timer.
3. **CI**: GitHub Actions runs `ruff`, `pytest` and a demo render on every push and pull request. A green run on `master` fast-forwards `deploy`.
4. **Authentication**: a Pi-hole v6 API session with the CLI password from `/etc/pihole/cli_pw`. No secret is stored with the display.
5. **Service**: one systemd unit, logging to the journal, an update timer, `install.sh` for a fresh Pi, a "Stopped" frame on shutdown.
6. **Screen**: as much information as fits, icons in place of labels, state overlays on the chart. The layout was settled in eight mockup rounds; `docs/screens` shows the result.

## Deviation

Decision 2 named a Python virtual environment. There is none: Pillow, `spidev` and `rpi-lgpio` come from apt, and nothing else is needed at runtime. That avoids compiling Pillow on a Pi Zero.

## Done

- Python 3 package `piholedisplay` with the v6 API client, system statistics, renderer, refresh loop and PNG output.
- Tests, linter configuration and the GitHub Actions workflow.
- systemd units, `deploy/update.sh` and `install.sh`.
- Icon legend generated from the icon bitmaps.
- The screen as a picture over HTTP, for a camera entity in Home Assistant. Drawn on request with fresh numbers, at most once per 2 minutes.

## Verified on the Pi (2026-11-27)

The Pi was reinstalled with Raspberry Pi OS Lite 32-bit (Debian 13, Python 3.13, Pillow 11.1) on a second SD card; the old card is the rollback. A `dnsmasq` on another Pi stood in on the Pi-hole's addresses meanwhile, so the house lost DNS for under 30 seconds each way.

- `install.sh` ran clean on the fresh system.
- The display draws, and signs in to the live API with the CLI password.
- The `deploy` job moves the `deploy` branch after every green run on `master`, and `deploy/update.sh` on the Pi picked up three deploys by itself.
- The "Stopped", "No data" and "Blocking off" frames show on the panel.
- After a reboot the network settings, Pi-hole, the display and the update timer come back by themselves.
- The query history of the old install was copied over and the queries of the new install merged into it.

Found on the real hardware and fixed:

- `rpi-lgpio` refuses to claim the SPI chip-select pin (GPIO 8) that the vendored `epdif.py` set up as an output, because the kernel's SPI driver owns it. The line is removed; the SPI driver toggles chip select by itself.
- The frame drawn right after a boot showed 0%: FTL answers before it has loaded its history. A frame drawn within 10 minutes after FTL started was redrawn when those 10 minutes were over. That still drew a near-empty chart first (2026-12-01: FTL started 13:00:49, answered from 13:03:54, had the history in at 13:05:39), so the display now shows "Starting" until the history is loaded, and draws the real frame then. The first try read that from `info/database` and drew 30 seconds early after a reboot: FTL fills `queries` and `earliest_timestamp` there when it copies the history into memory, about a minute before the chart is counted. Measured during an FTL restart: the summary total is right from the first second, the chart sums to 85 against 144,599 until the copy is counted, then equals the total. The history buckets adding up to the summary total is the signal now. Verified with a reboot the same day: "Starting" at 14:56:28, history in at 14:58:53, full graph at 14:59:52. The 10-minute redraw that came back as a safety net only redrew the same picture, and twice: FTL's uptime ran 21 seconds behind the wall clock after the boot. It is gone again.
- The CLI password session is not strictly read-only: it can delete diagnostics messages.

## Panel wear

The panel is worn around its edges, most in the bottom-right corner. The damage is physical: it does not go away.

- **The black border is the panel's own.** No layout ever drew it. The controller drives the border on every refresh, with the waveform picked by the top two bits of register `0x50`; the vendored driver writes `0x37`, which is black.
- **A white border makes it worse.** Tried on 2026-11-27 with `0x77`: the border clears, but black blotches bleed in along the edge. The black border hides the worn edge, so it stays.
- **Shifting the picture by a pixel** was rejected: most pixels border one of the same colour, so a shift changes nothing for them.
- **A full clearing cycle** (all white, all black, all red) was tested and does not help.

What is left is keeping ink away from the worst spot and refreshing less: the `corner_padding` setting moves the refresh time out of the bottom-right corner, and the screen refreshes every 30 minutes.
