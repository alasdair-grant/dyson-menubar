#!/usr/bin/env python3
"""macOS menu bar app for controlling a Dyson HP09 over local MQTT."""

import threading

import rumps

from dyson_client import DysonClient, load_config

REFRESH_INTERVAL = 30  # seconds
HEAT_TEMPS_C = list(range(16, 31))  # 16-30 C target options


class DysonMenuBarApp(rumps.App):
    def __init__(self):
        super().__init__("Dyson", title="Dyson", quit_button="Quit")
        self.client = None
        self._lock = threading.Lock()
        self._refresh_timer = rumps.Timer(self._on_refresh_timer, REFRESH_INTERVAL)
        self._oneshot = None

        config = load_config()
        if config is None:
            self.title = "Dyson \u26a0"  # warning sign
            self.menu = [
                rumps.MenuItem("Not configured"),
                rumps.MenuItem("Run 'python setup.py' first"),
            ]
            rumps.Timer(self._show_setup_alert, 1).start()
            return

        try:
            self.client = DysonClient(config)
        except Exception as exc:
            self.title = "Dyson \u26a0"
            self.menu = [rumps.MenuItem(f"Config error: {exc}")]
            return

        self._build_menu()
        # Connect in the background so the menu bar appears immediately.
        threading.Thread(target=self._connect_and_refresh, daemon=True).start()
        self._refresh_timer.start()

    # -- menu construction --------------------------------------------------

    def _build_menu(self):
        self.status_temp = rumps.MenuItem("Temperature: --")
        self.status_humidity = rumps.MenuItem("Humidity: --")
        self.status_hcho = rumps.MenuItem("Formaldehyde: --")
        self.status_conn = rumps.MenuItem("Connecting...")

        self.power_item = rumps.MenuItem("Power", callback=self.toggle_power)

        self.auto_item = rumps.MenuItem("Auto", callback=self.set_auto)
        self.speed_items = [
            rumps.MenuItem(f"Speed {i}", callback=self._make_speed_cb(i))
            for i in range(1, 11)
        ]

        self.osc_item = rumps.MenuItem("Oscillation", callback=self.toggle_oscillation)

        self.heat_item = rumps.MenuItem("Heat Mode", callback=self.toggle_heat)
        self.temp_items = [
            rumps.MenuItem(f"{c} \u00b0C", callback=self._make_temp_cb(c))
            for c in HEAT_TEMPS_C
        ]

        self.night_item = rumps.MenuItem("Night Mode", callback=self.toggle_night)

        self.menu = [
            self.status_temp,
            self.status_humidity,
            self.status_hcho,
            None,
            self.power_item,
            {"Fan Speed": [self.auto_item, None] + self.speed_items},
            self.osc_item,
            {"Heat": [self.heat_item, None] + self.temp_items},
            self.night_item,
            None,
            rumps.MenuItem("Refresh", callback=lambda _: self.refresh()),
            self.status_conn,
        ]

    # -- command callbacks --------------------------------------------------

    def _make_speed_cb(self, speed):
        def _cb(_):
            self._do(lambda: self.client.set_speed(speed))
        return _cb

    def _make_temp_cb(self, celsius):
        def _cb(_):
            self._do(lambda: self.client.set_heat_target_c(celsius))
        return _cb

    def toggle_power(self, _):
        def action():
            if self.client.is_on:
                self.client.turn_off()
            else:
                self.client.turn_on()
        self._do(action)

    def set_auto(self, _):
        self._do(self.client.enable_auto)

    def toggle_oscillation(self, _):
        def action():
            if self.client.oscillation:
                self.client.disable_oscillation()
            else:
                self.client.enable_oscillation()
        self._do(action)

    def toggle_heat(self, _):
        def action():
            if self.client.heat_on:
                self.client.disable_heat()
            else:
                self.client.enable_heat()
        self._do(action)

    def toggle_night(self, _):
        def action():
            if self.client.night_mode:
                self.client.disable_night_mode()
            else:
                self.client.enable_night_mode()
        self._do(action)

    def _do(self, action):
        """Run a command, then refresh the UI shortly after."""
        if self.client is None:
            return
        try:
            if not self.client.is_connected:
                self.client.connect()
            action()
        except Exception as exc:
            rumps.notification("Dyson", "Command failed", str(exc))
            return
        # The device reports new state asynchronously; refresh after a beat.
        self._schedule_oneshot_refresh(2.0)

    # -- refresh ------------------------------------------------------------

    def _connect_and_refresh(self):
        try:
            self.client.connect()
        except Exception:
            pass
        self.refresh()

    def _on_refresh_timer(self, _):
        self.refresh()

    def _schedule_oneshot_refresh(self, delay):
        timer = rumps.Timer(self._oneshot_cb, delay)
        self._oneshot = timer
        timer.start()

    def _oneshot_cb(self, timer):
        timer.stop()
        self.refresh()

    def refresh(self):
        if self.client is None:
            return
        with self._lock:
            try:
                if not self.client.is_connected:
                    self.client.connect()
                self.client.request_update()
                self._update_ui()
            except Exception:
                self._set_disconnected()

    def _set_disconnected(self):
        self.title = "Dyson \u26a0"
        self.status_conn.title = "Offline - check Wi-Fi"
        self.status_temp.title = "Temperature: --"
        self.status_humidity.title = "Humidity: --"
        self.status_hcho.title = "Formaldehyde: --"

    def _update_ui(self):
        c = self.client

        temp = c.temperature_c
        humidity = c.humidity
        hcho = c.formaldehyde
        is_on = c.is_on
        auto = c.auto_mode
        speed = c.speed

        self.status_temp.title = (
            f"Temperature: {temp:.1f} \u00b0C" if temp is not None else "Temperature: --"
        )
        self.status_humidity.title = (
            f"Humidity: {humidity}%" if humidity is not None else "Humidity: --"
        )
        self.status_hcho.title = (
            f"Formaldehyde: {hcho:.3f} mg/m\u00b3" if hcho is not None else "Formaldehyde: --"
        )

        # Menu bar title: temperature plus a power indicator.
        if temp is not None:
            self.title = f"{temp:.0f}\u00b0" + ("" if is_on else " \u23fb")
        else:
            self.title = "Dyson" if is_on else "Dyson \u23fb"

        self.status_conn.title = "Connected" if c.is_connected else "Offline"

        self.power_item.title = "Power: On" if is_on else "Power: Off"
        self.power_item.state = is_on

        self.auto_item.state = auto
        for i, item in enumerate(self.speed_items, start=1):
            item.state = (not auto) and (speed == i)

        self.osc_item.state = c.oscillation

        heat_on = c.heat_on
        target = c.heat_target_c
        self.heat_item.title = "Heat Mode: On" if heat_on else "Heat Mode: Off"
        self.heat_item.state = heat_on
        for c_temp, item in zip(HEAT_TEMPS_C, self.temp_items):
            item.state = heat_on and target is not None and round(target) == c_temp

    # -- alerts -------------------------------------------------------------

    def _show_setup_alert(self, timer):
        timer.stop()
        rumps.alert(
            title="Dyson not configured",
            message="Run 'python setup.py' in the project folder to log in "
                    "and save your device credentials, then relaunch this app.",
        )


if __name__ == "__main__":
    DysonMenuBarApp().run()
