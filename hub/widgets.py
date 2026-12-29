"""widgets.py - desktop widgets (main laptop only): a clock, the calendar, the weather and the batteries over the wallpaper,
drawn by the GNOME add-on widgets@deskbond, which reads its switches from extras.json itself. This switches
the add-on on and off and gives it, in WIDGETS_FILE, what it can't get alone: the weather (from Open-Meteo, for
your city's position only, every 30 minutes, and only while the weather widget is on), the laptop's battery and the
phone's (phone.py). Imported by extras.py."""
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves our own folder out
import desktop  # noqa: E402
import island  # noqa: E402
from desktop import GLib, ok  # noqa: E402

ADDON = "widgets@deskbond"
PARTS = ("widgets_clock", "widgets_calendar", "widgets_weather", "widgets_battery")
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
WIDGETS_FILE = os.path.join(desktop.STATE_DIR, "widgets.json")
PLACE_FILE = os.path.join(desktop.STATE_DIR, "widgets-place.json")  # where the user dragged them (the add-on's)
# The EXTRAS_* variable is only for tests.
WEATHER_URL = os.environ.get("EXTRAS_WEATHER_URL") or "https://api.open-meteo.com/v1/forecast"
WEATHER_EVERY = 1800  # seconds
WEATHER_TIMEOUT = 10
BATTERY_EVERY = 60
# WMO weather codes (what Open-Meteo gives) -> (words, icon by day, icon by night)
CODES = {0: ("Clear", "weather-clear", "weather-clear-night"),
         1: ("Mostly clear", "weather-few-clouds", "weather-few-clouds-night"),
         2: ("Partly cloudy", "weather-few-clouds", "weather-few-clouds-night"),
         3: ("Cloudy", "weather-overcast", "weather-overcast"),
         45: ("Fog", "weather-fog", "weather-fog"), 48: ("Fog", "weather-fog", "weather-fog"),
         51: ("Drizzle", "weather-showers-scattered", "weather-showers-scattered"),
         53: ("Drizzle", "weather-showers-scattered", "weather-showers-scattered"),
         55: ("Drizzle", "weather-showers-scattered", "weather-showers-scattered"),
         56: ("Freezing drizzle", "weather-showers-scattered", "weather-showers-scattered"),
         57: ("Freezing drizzle", "weather-showers-scattered", "weather-showers-scattered"),
         61: ("Light rain", "weather-showers", "weather-showers"), 63: ("Rain", "weather-showers", "weather-showers"),
         65: ("Heavy rain", "weather-showers", "weather-showers"),
         66: ("Freezing rain", "weather-showers", "weather-showers"), 67: ("Freezing rain", "weather-showers", "weather-showers"),
         71: ("Light snow", "weather-snow", "weather-snow"), 73: ("Snow", "weather-snow", "weather-snow"),
         75: ("Heavy snow", "weather-snow", "weather-snow"), 77: ("Snow grains", "weather-snow", "weather-snow"),
         80: ("Showers", "weather-showers", "weather-showers"), 81: ("Showers", "weather-showers", "weather-showers"),
         82: ("Heavy showers", "weather-showers", "weather-showers"),
         85: ("Snow showers", "weather-snow", "weather-snow"), 86: ("Snow showers", "weather-snow", "weather-snow"),
         95: ("Thunderstorm", "weather-storm", "weather-storm"), 96: ("Thunderstorm", "weather-storm", "weather-storm"),
         99: ("Thunderstorm", "weather-storm", "weather-storm")}


def weather_url():
    query = urllib.parse.urlencode({
        "latitude": desktop.CFG["latitude"], "longitude": desktop.CFG["longitude"], "timezone": "auto", "forecast_days": 1,
        "current": "temperature_2m,weather_code,is_day", "daily": "temperature_2m_max,temperature_2m_min,sunrise,sunset"})
    return f"{WEATHER_URL}?{query}"


def parse_weather(data, now):
    """Open-Meteo's answer -> what the widget shows. Raises ValueError if it isn't a forecast."""
    try:
        current, daily = data["current"], data["daily"]
        temp, code = float(current["temperature_2m"]), int(current["weather_code"])
        high, low = float(daily["temperature_2m_max"][0]), float(daily["temperature_2m_min"][0])
        sunrise, sunset = str(daily["sunrise"][0])[-5:], str(daily["sunset"][0])[-5:]
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise ValueError(f"not a forecast ({type(e).__name__})") from None
    words, day_icon, night_icon = CODES.get(code, ("", "weather-severe-alert", "weather-severe-alert"))
    day = bool(current.get("is_day", 1))
    return {"place": desktop.CFG["city"], "temp": round(temp), "high": round(high), "low": round(low), "words": words,
            "icon": f"{day_icon if day else night_icon}-symbolic", "sunrise": sunrise, "sunset": sunset, "updated": now}


def fetch_weather(opener=urllib.request.urlopen):
    with opener(weather_url(), timeout=WEATHER_TIMEOUT) as answer:
        if getattr(answer, "status", 200) != 200:
            raise ValueError(f"the weather service answered {answer.status}")
        return json.loads(answer.read(200_000).decode("utf-8"))


class AddOn(desktop.AddOn):
    uuid, name = ADDON, "desktop widgets"
    missing = "One step left: press Alt+F2, type r and press Enter, so GNOME finds it (or log out and in)"


class Widgets:
    def __init__(self, desk, write_file, phone):
        self.desktop, self.write_file, self.phone = desk, write_file, phone
        self.addon = AddOn(desk)
        self.on = False
        self.parts = dict.fromkeys(PARTS, False)  # really on: the part's switch and the master
        self.wanted = set()
        self.weather = None  # the last forecast (kept when offline), or None
        self.weather_error = ""
        self.fetching = False
        self.weather_timer = self.battery_timer = 0
        self.written = None
        self.run_later = lambda work: threading.Thread(target=work, daemon=True).start()
        self.deliver = GLib.idle_add
        self.opener = urllib.request.urlopen  # the tests swap the internet
        self.load()

    def load(self):
        try:
            with open(WIDGETS_FILE, encoding="utf-8") as f:
                saved = json.load(f).get("weather")
            if isinstance(saved, dict) and "temp" in saved:
                self.weather = saved
        except (OSError, ValueError, AttributeError):
            pass

    def apply(self, is_on):
        self.on = is_on("widgets")
        self.wanted = {p for p in PARTS if is_on(p)}
        self.parts = {p: self.on and p in self.wanted for p in PARTS}
        self.addon.apply(self.on)
        weather, battery = self.parts["widgets_weather"] and desktop.placed(), self.parts["widgets_battery"]
        if weather and not self.weather_timer:
            self.weather_timer = GLib.timeout_add_seconds(WEATHER_EVERY, self.fetch)
            if not self.weather or time.time() - self.weather.get("updated", 0) > WEATHER_EVERY:
                self.fetch()
        elif not weather and self.weather_timer:
            GLib.source_remove(self.weather_timer)
            self.weather_timer = 0
        if battery and not self.battery_timer:
            self.battery_timer = GLib.timeout_add_seconds(BATTERY_EVERY, self.write)
        elif not battery and self.battery_timer:
            GLib.source_remove(self.battery_timer)
            self.battery_timer = 0
        self.write()

    # ---- the weather, read on a thread ----
    def fetch(self):
        if self.fetching or not self.parts["widgets_weather"] or not desktop.placed():
            return True
        self.fetching = True

        def work():
            try:
                result = parse_weather(fetch_weather(self.opener), time.time())
            except Exception as e:  # noqa: BLE001 - offline, a timeout, a strange answer: the last forecast stays
                result = {"error": str(getattr(e, "reason", "") or e)[:120]}
            self.deliver(self.fetched, result)
        self.run_later(work)
        return True

    def fetched(self, result):
        self.fetching = False
        if "error" in result:
            self.weather_error = result["error"]
            self.desktop.log(f"widgets: no new weather: {self.weather_error}")
        else:
            self.weather, self.weather_error = result, ""
        self.write()
        self.desktop.changed()
        return False

    # ---- what the add-on reads ----
    def contents(self):
        out = {"here": desktop.CFG["here"], "weather": None, "battery": None, "phone": None}
        if self.parts["widgets_weather"] and self.weather and desktop.placed():
            out["weather"] = dict(self.weather, stale=bool(self.weather_error))
        if self.parts["widgets_battery"]:
            out["battery"] = island.battery()
            report = self.phone.report() if self.phone is not None else None
            if report and report["connected"] and report["battery"] is not None:
                out["phone"] = {"name": report["name"], "percent": report["battery"], "charging": report["charging"]}
        return out

    def write(self):
        if not self.on:
            return True
        text = json.dumps(self.contents(), sort_keys=True)
        if text != self.written:
            if not self.write_file(WIDGETS_FILE, text):
                self.desktop.log(f"widgets: couldn't write {WIDGETS_FILE}")
                return True
            self.written = text
        return True

    def phone_changed(self):
        if self.parts["widgets_battery"]:
            self.write()

    def status_rows(self):
        rows = {}
        if not self.on:
            rows["widgets"] = ok()
        else:
            live = self.addon.status
            if live["text"] == "On" and self.parts["widgets_weather"] and self.weather_error:
                live = ok(f"On (no new weather: {self.weather_error})" if self.weather else
                          f"On, but the weather can't be read: {self.weather_error}")
            rows["widgets"] = live
        for part in PARTS:
            rows[part] = ok("On" if self.parts[part] else "On, but desktop widgets are off" if part in self.wanted else "Off")
        if self.parts["widgets_weather"] and not desktop.placed():
            rows["widgets_weather"] = ok("On, but it needs your city's latitude and longitude in Deskbond's config.json")
        return rows

    def stop(self):
        self.addon.stop()
        for timer in (self.weather_timer, self.battery_timer):
            if timer:
                GLib.source_remove(timer)
        self.weather_timer = self.battery_timer = 0

