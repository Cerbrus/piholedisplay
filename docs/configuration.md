# Configuration

Settings live in `config.json` at the repository root. The file is read again before every refresh, so a change takes effect without a restart.

`config.json` is tracked and gets replaced by every update. Put your own values in `config.local.json` next to it: it is ignored by git and is laid over `config.json`, key by key. For example, to refresh every 10 minutes and turn the screen around:

```json
{
    "interval_minutes": 10,
    "draw_inverted": false
}
```

## Settings

| Setting | Default | Function |
|---|---|---|
| `interval_minutes` | `30` | Minutes between screen refreshes. A refresh flashes the panel for about 15 seconds and wears it a little, so shorter is not better. `0` draws one frame and exits. |
| `retry_seconds` | `60` | How often the Pi-holes are asked again while one of them does not answer. The screen is redrawn once when a Pi-hole drops out and once when it is back, not on every retry. |
| `draw_inverted` | `true` | `true` or `false` turns the picture upside down, depending on how the Pi is mounted. |
| `corner_padding` | `0` | Pixels the refresh time stays away from the right edge of the panel, for a panel that is worn in its bottom-right corner. `6` moves it one character to the left. The picture served over HTTP is never padded. |
| `log_level` | `"INFO"` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. The log goes to the journal: `journalctl -u pihole-display`. |
| `piholes` | the local Pi-hole | The Pi-holes whose numbers are shown together, one or more, in order of priority. See [Several Pi-holes](#several-pi-holes). |
| `piholes[].api_url` | `"http://localhost/api"` | Address of the Pi-hole v6 API. |
| `piholes[].password_file` | `"/etc/pihole/cli_pw"` | File holding the password for the API. The default is the CLI password Pi-hole writes itself; the user running the display has to be in the `pihole` group to read it. |
| `piholes[].password` | none | The password itself, for a Pi-hole on another machine: an app password made under Settings, Web interface / API. Put it in `config.local.json` only. A Pi-hole with neither `password` nor `password_file` is asked without signing in. |
| `http.port` | `8081` | Port on which the screen is served as a picture, at `/screen.png`. `0` serves nothing. |
| `http.max_age_seconds` | `120` | How long a served picture is reused before the next request draws a new one with fresh numbers. A request for `/screen.png?refresh=1` always draws a new one. |
| `phrases` | about 85 words | Words for the blocked count ("12.431 Yeeted"). One is picked at random on every refresh, from the ones that fit next to the current count. |

## Several Pi-holes

The screen shows the numbers of every Pi-hole in `piholes` added up: the queries, the blocked queries, the queries per minute, the chart and the diagnostics messages. Clients are counted once, also when they ask more than one Pi-hole. The blocklist size and age come from the first Pi-hole that answers, the update notice from the first that has one. "Blocking off" shows when blocking is off on any of them.

A list in `config.local.json` replaces the whole list in `config.json`, so repeat the local Pi-hole in it:

```json
{
    "piholes": [
        {"api_url": "http://192.168.1.103/api", "password": "the app password of Pi-hole 1"},
        {"api_url": "http://localhost/api", "password_file": "/etc/pihole/cli_pw"}
    ]
}
```

With more than one Pi-hole, the footer shows how many have their numbers in, out of how many are listed: `2/2` in black, or `1/2` in red when one did not answer or is still loading its history. A Pi-hole that does not answer, or is starting, is left out of the numbers until it is back. One that was counted and is only reloading its history after an FTL restart keeps its last numbers meanwhile. "No data" and "Starting" show only when no Pi-hole has numbers to show. The update notice takes the place of the count while there is one.

## Phrases

A phrase shares one line of 93 pixels with the blocked count, so how long it may be depends on that count: with a count below 100.000 there is room for 11 characters, below a million for 10, above that for 8. Longer phrases are left out of the draw for as long as they do not fit; when none fits, the screen says "Blocked".
