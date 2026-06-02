#!/usr/bin/env python3
"""One-time credential setup for the Dyson menu bar app.

Logs in to your MyDyson account (email + OTP + password), fetches the device's
local MQTT credentials, and saves them to ~/.dyson-menubar/config.json.

The cloud is only contacted here. Normal control via menubar_app.py is local.
"""

import getpass
import sys

from libdyson import get_device
from libdyson.cloud import DysonAccount, DysonAccountCN
from libdyson.exceptions import (
    DysonInvalidAccountStatus,
    DysonInvalidAuth,
    DysonLoginFailure,
    DysonNetworkError,
    DysonOTPTooFrequently,
)

from dyson_client import CONFIG_PATH, discover_host, save_config


def _choose_device(devices):
    """Pick a device, preferring a Hot+Cool model, prompting if ambiguous."""
    if len(devices) == 1:
        return devices[0]

    print("\nDevices found on your account:")
    for i, dev in enumerate(devices):
        print(f"  [{i}] {dev.name}  (type {dev.product_type}, serial {dev.serial})")
    while True:
        raw = input("Choose a device number: ").strip()
        try:
            idx = int(raw)
            return devices[idx]
        except (ValueError, IndexError):
            print("Invalid selection, try again.")


def _resolve_device_type(info) -> str:
    """Pick the device-type code that yields the correct local MQTT topics.

    Newer variants (e.g. 527K/438M/358E) talk on variant-specific topics
    ("527K/<serial>/..."), but libdyson's get_device_type() collapses them to
    the base code ("527"), which the device rejects. Prefer the most specific
    code that get_device() still understands.
    """
    candidates = [
        info.product_type,           # e.g. "527K" - variant-specific topic
        info.get_device_type(),      # e.g. "527" - base mapping
    ]
    for candidate in candidates:
        if candidate and get_device(info.serial, info.credential, candidate) is not None:
            return candidate
    return info.product_type


def main() -> int:
    print("=== Dyson menu bar setup ===\n")
    print("This logs in to your MyDyson account once to fetch local credentials.\n")

    email = input("MyDyson email: ").strip()
    region = (input("Region / country code [AU]: ").strip() or "AU").upper()

    account = DysonAccountCN() if region == "CN" else DysonAccount()

    try:
        verify = account.login_email_otp(email, region)
    except DysonInvalidAccountStatus:
        print(f"\nThis account is not active in region '{region}'. "
              "Check the email/region and try again.")
        return 1
    except DysonOTPTooFrequently:
        print("\nToo many OTP requests. Wait a few minutes and try again.")
        return 1
    except DysonNetworkError:
        print("\nNetwork error contacting the Dyson API. Check your connection.")
        return 1

    print("\nAn OTP code has been emailed to you.")
    otp = input("OTP code: ").strip()
    password = getpass.getpass("MyDyson password: ")

    try:
        verify(otp, password)
    except (DysonLoginFailure, DysonInvalidAuth):
        print("\nLogin failed. The OTP or password was incorrect "
              "(OTP codes expire quickly - re-run to get a fresh one).")
        return 1
    except DysonNetworkError:
        print("\nNetwork error during verification. Try again.")
        return 1

    try:
        devices = account.devices()
    except DysonNetworkError:
        print("\nNetwork error fetching devices. Try again.")
        return 1

    if not devices:
        print("\nNo controllable devices found on this account.")
        return 1

    info = _choose_device(devices)
    device_type = _resolve_device_type(info)

    print(f"\nSelected: {info.name} (type {device_type})")
    print("Looking for the device on your local network (mDNS)...")
    host = None
    try:
        host = discover_host(info.serial, info.credential, device_type, timeout=8.0)
    except Exception:
        host = None
    if host:
        print(f"Found device at {host}.")
    else:
        print("Could not auto-discover the device now; the app will retry on launch.")

    config = {
        "serial": info.serial,
        "credential": info.credential,
        "device_type": device_type,
        "product_type": info.product_type,
        "name": info.name,
        "host": host,
    }
    save_config(config)

    print(f"\nSaved credentials to {CONFIG_PATH}")
    print("You can now run:  python menubar_app.py")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(130)
