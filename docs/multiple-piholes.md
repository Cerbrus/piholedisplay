# Multiple Pi-holes and summed statistics

Planned on 2026-12-01.

## Goal

Two Pi-holes, numbered by priority. Pi-hole 1, a Raspberry Pi 3B+, is wired, the primary DNS server, and the source the other syncs from. Pi-hole 2, the desk Pi Zero W, is the backup and keeps this display, which shows the numbers of all Pi-holes together.

| | Pi-hole 1 | Pi-hole 2 |
|---|---|---|
| Board | Raspberry Pi 3B+, wired | Raspberry Pi Zero W, WiFi, this display |
| Hostname | `pihole1` | `pihole2` (was `Pi-Hole`) |
| Address | 192.168.1.103 (`eth0` MAC `b8:27:eb:ef:9c:dd`) | 192.168.1.104 |
| Role | primary DNS, sync source | backup DNS, synced from Pi-hole 1 |
| Admin URL | `pihole.cerbrus.nl`, `pihole1.cerbrus.nl` | `pihole2.cerbrus.nl` |
| Home Assistant | `pi_hole_1_*` | `pi_hole_2_*` (was `pi_hole_pi_*`) |

## Storage

Pi-hole 1 runs from a 16 GB SD card. On either Pi-hole, `database.DBinterval` 300 and `database.maxDBdays` 30 cut the writes to the card.

## Pi-hole 1

- Raspberry Pi OS Lite, user `admin` with key login only, modem reservation on its `eth0` MAC.
- Modem DHCP: primary DNS 192.168.1.103, secondary 192.168.1.104. IPv6 DNS: preferred Pi-hole 1's link-local address, alternate Pi-hole 2's. Switch only once Pi-hole 1 answers.
- [nebula-sync](https://github.com/lovelaze/nebula-sync) copies Pi-hole 1's settings to Pi-hole 2, including the `cerbrus.nl` split-horizon lines in `misc.dnsmasq_lines`. Move the settings from Pi-hole 2 to Pi-hole 1 once, with a Teleporter export, before the sync starts.
- Home Assistant: `pi/setup.sh install` from the HomeAssistant repo and a pi-state entry for Pi-hole 1.
- The network setup guide and the "Netwerk" tab of the house sheet list both Pi-holes.

## Any number of Pi-holes on the display

Clients do not always stick to the primary DNS server, so one Pi-hole shows only part of the traffic.

- **Config**: a list of Pi-hole instances instead of one `pihole` block, one or more. The local one keeps `/etc/pihole/cli_pw`; a remote one needs an app password, kept in `config.local.json` or a file next to it. Documented in `docs/configuration.md`.
- **Client**: one `PiholeClient` session per instance.
- **Summed**: total and blocked queries, queries per minute, the history buckets for the chart, message counts.
- **Per instance**: blocking state ("Blocking off" when any is off), version and update notice, "Starting".
- **Count**: the screen shows how many Pi-holes answered out of how many are configured, for example `1/2`.
- **Demo data**: `demo.py` uses host `pihole2`.

Decided on 2026-12-01:

1. **One instance down**: the others' numbers are shown, and the count shows the gap (`1/2`). "No data" only when none answers.
2. **One instance starting**: show whatever data there is. A starting instance is left out of the sums and the count until its history is in. "Starting" only when no instance is ready yet.
3. **Count placement**: bottom center of the footer, where the update notice sits now (x 88). The update notice takes that spot when an update is available, and the count is not shown then.
4. **Count look**: the `servers` icon (two slots in one box) with `2/2`, picked from a mockup round of two server icons, a raspberry, one dot per Pi-hole and plain text. Black when every Pi-hole has its numbers in, red on a gap (`1/2`). Shown only with two or more Pi-holes configured, also when all answer.
5. **Clients**: the union of the client addresses from each Pi-hole's `stats/top_clients` (asked with a count of 10,000, so every client comes back). With one Pi-hole ready, its own `clients.active` is shown. `top_clients` leaves out clients in `webserver.api.excludeClients` and clients merged into an alias, so the union can be a little lower than the sum of the active counts.
6. **Password**: each Pi-hole takes `password` (inline, in `config.local.json`) or `password_file`.
7. **Blocklist**: size and age from the first ready Pi-hole in config order; the Pi-holes are synced from Pi-hole 1.
8. **Blocking off**: with several Pi-holes off, "until" the latest timer when every one that is off has a timer, otherwise "since".
9. **History**: buckets are added up by timestamp, so a Pi-hole with a shorter history lines up with the others.
10. **Reloading after an FTL restart**: a Pi-hole that was ready and answers again while it reloads its history keeps its last ready numbers, so the count does not drop to `1/2`. nebula-sync restarts FTL on Pi-hole 2 at every run. A failed fetch drops the kept numbers.

## Implemented

2026-12-01: config, clients, sums, count and demo frame `one-down`. Running on Pi-hole 2 with Pi-hole 1 since 2026-12-01 22:32.

2026-12-01: decision 10, after the count showed `1/2` for the 2 minutes after each nebula-sync run (then every 15 minutes, since moved to 04:00 nightly).
