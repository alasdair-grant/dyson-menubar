# Dyson HP09 Menu Bar Controller

A small macOS menu bar app to control a **Dyson Purifier Hot+Cool Formaldehyde (HP09)**
from your Mac, over the device's local MQTT interface.

After a one-time login to your MyDyson account (to fetch the device's local
credentials), all control happens directly on your Wi-Fi network. No cloud is
used during normal operation.

## Requirements

- macOS
- Python 3.9+
- Your Mac and the Dyson fan on the **same Wi-Fi network**
- A MyDyson account that the fan is registered to

## Install

```bash
cd dyson-menubar
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## One-time setup (fetch credentials)

```bash
python setup.py
```

This will:

1. Ask for your MyDyson account email and region (country code, e.g. `AU`).
2. Send a one-time passcode (OTP) to your email.
3. Ask for that OTP and your MyDyson password.
4. Fetch your device's local MQTT credentials and save them to
   `~/.dyson-menubar/config.json` (readable only by you).

The cloud is only contacted during this step. You can re-run it any time the
credentials change.

## Run the menu bar app

```bash
python menubar_app.py
```

A fan icon appears in the macOS menu bar. Click it to:

- Toggle power on/off
- Set fan speed (Auto, or 1-10)
- Toggle oscillation
- Toggle heat mode and set a target temperature
- Toggle night mode
- See live temperature, humidity, and formaldehyde readings

The app polls the device every 30 seconds and refreshes immediately after you
send a command.

> **Note:** The fan only accepts **one** local MQTT connection at a time. Run a
> single instance of the app, and quit it before running `setup.py` or any other
> tool that connects to the device.

## How it works

- `setup.py` - uses `libdyson` cloud API (`DysonAccount`) to log in and fetch
  local credentials.
- `dyson_client.py` - discovers the fan on the LAN via mDNS (zeroconf), connects
  over local MQTT, and exposes simple control/read helpers.
- `menubar_app.py` - the `rumps`-based menu bar UI.

### Device type and MQTT topics

The device communicates over MQTT topics prefixed with its device-type code
(e.g. `527K/<serial>/command`). Newer model variants (the `K`/`E`/`M` suffix,
such as the HP09 / `527K`) use that **variant-specific** prefix, but `libdyson`
maps them down to the base code (`527`) internally. Using the base code makes
the device **reject the subscription and silently ignore commands**.

`setup.py` therefore stores the most specific device-type code the library still
understands (e.g. `527K`) as `device_type` in `config.json`, so the topics match
what the fan expects. If you ever edit `config.json` by hand and commands stop
working, check that `device_type` includes the variant suffix.

## Troubleshooting

- **"Not configured"**: run `python setup.py` first.
- **Can't connect / "offline"**: make sure your Mac is on the same Wi-Fi/subnet
  as the fan. If mDNS discovery fails, set a static IP for the fan in your router
  and add `"host": "192.168.x.y"` to `~/.dyson-menubar/config.json`.
- **Login fails**: OTP codes expire quickly; re-run `setup.py` to get a fresh one.
- **Connects but no readings / commands do nothing**: this usually means the
  `device_type` in `~/.dyson-menubar/config.json` is missing its variant suffix
  (e.g. `527` instead of `527K`). Re-run `setup.py`, or add the suffix manually.
- **"Failed to receive first data" / connection keeps dropping**: another client
  is using the fan's single MQTT slot. Quit other instances of this app and
  fully close the MyDyson phone app, then retry.

Built on [libdyson-neon](https://github.com/libdyson-wg/libdyson-neon).
