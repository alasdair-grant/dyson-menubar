"""Local control wrapper for a Dyson HP09 (Purifier Hot+Cool Formaldehyde).

Handles loading saved credentials, discovering the device on the LAN via mDNS,
connecting over local MQTT, and exposing simple control/read helpers used by the
menu bar app.
"""

import json
import os
import threading
from pathlib import Path
from typing import Optional

from libdyson import get_device
from libdyson.const import ENVIRONMENTAL_FAIL, ENVIRONMENTAL_INIT, ENVIRONMENTAL_OFF
from libdyson.discovery import DysonDiscovery

CONFIG_DIR = Path.home() / ".dyson-menubar"
CONFIG_PATH = CONFIG_DIR / "config.json"

KELVIN_OFFSET = 273.15
# Sentinel values libdyson returns for environmental sensors that aren't ready.
_UNAVAILABLE = (None, ENVIRONMENTAL_OFF, ENVIRONMENTAL_INIT, ENVIRONMENTAL_FAIL)


def load_config() -> Optional[dict]:
    """Load saved device config, or None if setup hasn't been run."""
    if not CONFIG_PATH.exists():
        return None
    with open(CONFIG_PATH, "r") as f:
        return json.load(f)


def save_config(config: dict) -> None:
    """Persist device config with owner-only permissions."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)
    os.chmod(CONFIG_PATH, 0o600)


def discover_host(serial: str, credential: str, device_type: str, timeout: float = 10.0) -> Optional[str]:
    """Find the device's IP address on the local network via mDNS."""
    from zeroconf import Zeroconf

    device = get_device(serial, credential, device_type)
    if device is None:
        return None

    found = {}
    event = threading.Event()

    def _callback(address: str) -> None:
        found["host"] = address
        event.set()

    discovery = DysonDiscovery()
    zeroconf = Zeroconf()
    try:
        discovery.start_discovery(zeroconf)
        discovery.register_device(device, _callback)
        event.wait(timeout)
    finally:
        discovery.stop_discovery()
        try:
            zeroconf.close()
        except Exception:
            pass
    return found.get("host")


class DysonClient:
    """Thin wrapper around a libdyson Hot+Cool device."""

    def __init__(self, config: dict):
        self.config = config
        self.serial = config["serial"]
        self.credential = config["credential"]
        self.device_type = config["device_type"]
        self.name = config.get("name", "Dyson")
        self.host = config.get("host")
        self.device = get_device(self.serial, self.credential, self.device_type)
        if self.device is None:
            raise ValueError(f"Unsupported device type: {self.device_type}")

    # -- connection ---------------------------------------------------------

    @property
    def is_connected(self) -> bool:
        return self.device is not None and self.device.is_connected

    def connect(self) -> None:
        """Discover (if needed) and connect to the device over local MQTT."""
        if not self.host:
            self.host = discover_host(self.serial, self.credential, self.device_type)
            if not self.host:
                raise ConnectionError(
                    "Could not find the Dyson on the network. Ensure it is on the "
                    "same Wi-Fi, or set a static 'host' in the config."
                )
            # Cache the discovered host for next time.
            self.config["host"] = self.host
            try:
                save_config(self.config)
            except Exception:
                pass
        self.device.connect(self.host)

    def disconnect(self) -> None:
        if self.is_connected:
            try:
                self.device.disconnect()
            except Exception:
                pass

    def add_message_listener(self, callback) -> None:
        self.device.add_message_listener(callback)

    def request_update(self) -> None:
        """Ask the device to push current state + environmental data."""
        if not self.is_connected:
            return
        try:
            self.device.request_current_status()
            self.device.request_environmental_data()
        except Exception:
            pass

    # -- power / fan --------------------------------------------------------

    @property
    def is_on(self) -> bool:
        return bool(self.device.is_on)

    def turn_on(self) -> None:
        self.device.turn_on()

    def turn_off(self) -> None:
        self.device.turn_off()

    @property
    def auto_mode(self) -> bool:
        return bool(self.device.auto_mode)

    def enable_auto(self) -> None:
        # Make sure the fan is running when switching to auto.
        if not self.is_on:
            self.device.turn_on()
        self.device.enable_auto_mode()

    @property
    def speed(self) -> Optional[int]:
        """Manual fan speed 1-10, or None when in auto mode / not yet known."""
        try:
            return self.device.speed
        except (TypeError, ValueError):
            return None

    def set_speed(self, speed: int) -> None:
        # _set_speed turns the fan on and sets manual speed (disables auto).
        if self.auto_mode:
            self.device.disable_auto_mode()
        self.device.set_speed(speed)

    # -- oscillation --------------------------------------------------------

    @property
    def oscillation(self) -> bool:
        return bool(self.device.oscillation)

    def enable_oscillation(self) -> None:
        self.device.enable_oscillation()

    def disable_oscillation(self) -> None:
        self.device.disable_oscillation()

    # -- heat ---------------------------------------------------------------

    @property
    def heat_on(self) -> bool:
        return bool(self.device.heat_mode_is_on)

    def enable_heat(self) -> None:
        if not self.is_on:
            self.device.turn_on()
        self.device.enable_heat_mode()

    def disable_heat(self) -> None:
        self.device.disable_heat_mode()

    @property
    def heat_target_c(self) -> Optional[float]:
        """Current heat target in degrees Celsius."""
        try:
            return round(self.device.heat_target - KELVIN_OFFSET, 1)
        except Exception:
            return None

    def set_heat_target_c(self, celsius: float) -> None:
        if not self.is_on:
            self.device.turn_on()
        self.device.set_heat_target(celsius + KELVIN_OFFSET)

    # -- night mode ---------------------------------------------------------

    @property
    def night_mode(self) -> bool:
        return bool(self.device.night_mode)

    def enable_night_mode(self) -> None:
        self.device.enable_night_mode()

    def disable_night_mode(self) -> None:
        self.device.disable_night_mode()

    # -- sensors ------------------------------------------------------------

    @property
    def temperature_c(self) -> Optional[float]:
        kelvin = self.device.temperature
        if kelvin in _UNAVAILABLE:
            return None
        return round(kelvin - KELVIN_OFFSET, 1)

    @property
    def humidity(self) -> Optional[int]:
        value = self.device.humidity
        if value in _UNAVAILABLE:
            return None
        return value

    @property
    def formaldehyde(self) -> Optional[float]:
        value = self.device.formaldehyde
        if value in _UNAVAILABLE:
            return None
        return value
