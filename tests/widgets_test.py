#!/usr/bin/python3
"""The desktop widgets' hub half (widgets.py), without a desktop: Open-Meteo's answers (good, odd, missing,
offline), every weather code, the batteries, what is written for the add-on, and that parts off fetch nothing.
Run: widgets_test.py"""
import io, json, os, shutil, sys, tempfile, time, types
HERE = os.path.dirname(os.path.abspath(__file__)); W = tempfile.mkdtemp(prefix="widgets-")
os.environ.update(XDG_STATE_HOME=f"{W}/state", HOME=f"{W}/home", EXTRAS_SYS=f"{W}/sys", EXTRAS_PROC=f"{W}/proc",
                  DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", GSETTINGS_BACKEND="memory")
os.environ.pop("DISPLAY", None)
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hub")); sys.dont_write_bytecode = True
import gi; gi.require_version("Gtk", "3.0")
import widgets, desktop
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  widgets: {name}" + (f"   [{detail}]" if not good else ""))
def put(path, text): os.makedirs(os.path.dirname(f"{W}/{path}"), exist_ok=True); open(f"{W}/{path}", "w").write(str(text))
GOOD = {"current": {"temperature_2m": 23.6, "weather_code": 2, "is_day": 1},
        "daily": {"temperature_2m_max": [27.2], "temperature_2m_min": [11.4], "sunrise": ["2026-12-23T07:12"], "sunset": ["2026-12-23T17:21"]}}

url = widgets.weather_url()
check("the forecast is asked for Testville's position only (no key, nothing about you)",
      url.startswith("https://api.open-meteo.com/v1/forecast?") and f"latitude={desktop.CFG['latitude']}" in url and f"longitude={desktop.CFG['longitude']}" in url
      and all(w not in url.lower() for w in ("key", "user", "email", "id=")), url)
w = widgets.parse_weather(GOOD, 1000.0)
check("a good answer: rounded temperatures, words, a day icon, sunrise and sunset", w == {"place": "Testville", "temp": 24, "high": 27, "low": 11,
      "words": "Partly cloudy", "icon": "weather-few-clouds-symbolic", "sunrise": "07:12", "sunset": "17:21", "updated": 1000.0}, w)
night = json.loads(json.dumps(GOOD)); night["current"]["is_day"] = 0; night["current"]["weather_code"] = 0
check("at night: the night icon", widgets.parse_weather(night, 0)["icon"] == "weather-clear-night-symbolic")
codes_ok = all(widgets.parse_weather({**GOOD, "current": {**GOOD["current"], "weather_code": c}}, 0)["icon"].startswith("weather-") for c in list(widgets.CODES) + [42, 1000])
check("every weather code (and unknown ones) has an icon and words", codes_ok and all(v[0] for v in widgets.CODES.values()))
icons = {f"{v[1]}-symbolic" for v in widgets.CODES.values()} | {f"{v[2]}-symbolic" for v in widgets.CODES.values()} | {"weather-severe-alert-symbolic"}
missing = [i for i in icons if not any(os.path.exists(f"/usr/share/icons/{t}/symbolic/status/{i}.svg") for t in ("Adwaita",))]
check("…and each icon exists in the theme", not missing, missing)
for bad, name in (({}, "empty"), ({"current": {}, "daily": {}}, "fields missing"), ({"current": {"temperature_2m": "warm", "weather_code": 1}, "daily": GOOD["daily"]}, "words for numbers"),
                  ({"current": GOOD["current"], "daily": {"temperature_2m_max": [], "temperature_2m_min": [], "sunrise": [], "sunset": []}}, "empty lists"), ([1, 2], "a list")):
    try:
        widgets.parse_weather(bad, 0); check(f"an odd answer ({name}) is refused", False)
    except ValueError:
        pass
check("odd answers (empty, missing fields, words for numbers, empty lists, a list) are refused, not shown", True)

class Answer(io.BytesIO):
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False
calls = []
def opener_with(result):
    def opener(u, timeout):
        calls.append((u, timeout))
        if isinstance(result, Exception): raise result
        return Answer(result if isinstance(result, bytes) else json.dumps(result).encode())
    return opener
class Desk:
    session = system = None
    def __init__(self): self.lines, self.changes = [], 0
    def log(self, m): self.lines.append(m)
    def changed(self): self.changes += 1
class FakeAddOn:
    def __init__(self, desk): self.on, self.status = None, desktop.ok("On")
    def apply(self, on): self.on = on
    def stop(self): pass
widgets.AddOn = FakeAddOn
written = {}
def write_file(path, text): os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text); written[path] = text; return True
phone = types.SimpleNamespace(report=lambda: {"name": "Test Phone", "connected": True, "battery": 64, "charging": True, "problem": ""})
put("sys/class/power_supply/BAT1/capacity", "71"); put("sys/class/power_supply/BAT1/status", "Discharging"); put("sys/class/power_supply/BAT1/power_now", "12000000")
desk = Desk(); wd = widgets.Widgets(desk, write_file, phone)
wd.run_later = lambda work: work(); wd.deliver = lambda fn, *a: fn(*a)
state = {"widgets": False}
def go(**kw): state.update(kw); wd.apply(lambda k: state.get(k, k != "widgets" and k.startswith("widgets_")))
def data(): return json.load(open(widgets.WIDGETS_FILE)) if os.path.exists(widgets.WIDGETS_FILE) else None
wd.opener = opener_with(GOOD)
go()
check("off from the start: nothing fetched, nothing written", not calls and data() is None and wd.addon.on is False)
go(widgets=True)
check("on: the add-on on, the forecast fetched once (10 s timeout), and written with both batteries",
      wd.addon.on and len(calls) == 1 and calls[0][1] == 10 and data()["weather"]["temp"] == 24 and data()["battery"]["percent"] == 71
      and data()["phone"] == {"name": "Test Phone", "percent": 64, "charging": True}, data())
go(); check("a change of switches meanwhile: no second fetch within the half hour", len(calls) == 1)
wd.opener = opener_with(OSError("Network is unreachable")); wd.fetch()
check("offline: the last forecast stays, marked as old, and the row says why",
      data()["weather"]["temp"] == 24 and data()["weather"]["stale"] and "no new weather" in wd.status_rows()["widgets"]["text"], (data()["weather"], wd.status_rows()["widgets"]))
wd.opener = opener_with(b"<html>oops</html>"); wd.fetch()
check("a page that isn't a forecast: the same", data()["weather"]["temp"] == 24 and wd.weather_error)
wd.opener = opener_with(TimeoutError("timed out")); wd.fetch()
check("a timeout: the same, nothing stuck", data()["weather"]["temp"] == 24 and not wd.fetching)
wd.opener = opener_with({**GOOD, "current": {**GOOD["current"], "temperature_2m": 30}}); wd.fetch()
check("back online: the new forecast, no longer marked old", data()["weather"]["temp"] == 30 and not data()["weather"]["stale"] and not wd.weather_error)
n = len(calls); go(widgets_weather=False)
check("weather off: no weather written, no more fetching", data()["weather"] is None and wd.weather_timer == 0 and (wd.fetch() and len(calls) == n))
go(widgets_weather=True)
check("weather on again: a fresh forecast isn't fetched while the last is under half an hour old", len(calls) == n and data()["weather"]["temp"] == 30)
go(widgets_battery=False)
check("batteries off: neither battery written", data()["battery"] is None and data()["phone"] is None and wd.battery_timer == 0)
go(widgets_battery=True)
phone.report = lambda: {"name": "Test Phone", "connected": False, "battery": None, "charging": False, "problem": "away"}; wd.phone_changed()
check("the phone out of reach: only Studio's battery", data()["phone"] is None and data()["battery"]["percent"] == 71)
shutil.rmtree(f"{W}/sys"); wd.write()
check("no battery found: none written, no crash", data()["battery"] is None)
before = dict(written); wd.write(); check("nothing changed: nothing written again", written == before)
old_file = json.load(open(widgets.WIDGETS_FILE)); old_file["weather"]["updated"] = time.time() - 3600
open(widgets.WIDGETS_FILE, "w").write(json.dumps(old_file))  # an hour old: due for a new one
wd2 = widgets.Widgets(desk, write_file, None); wd2.run_later = lambda work: work(); wd2.deliver = lambda fn, *a: fn(*a); calls.clear()
wd2.opener = opener_with(OSError("offline"))
check("the service restarts: the last forecast is remembered", wd2.weather and wd2.weather["temp"] == 30)
wd2.apply(lambda k: state.get(k, True))
check("…an hour old, so a new one is asked for; offline, the old one shows, marked old", len(calls) == 1 and data()["weather"]["temp"] == 30 and data()["weather"]["stale"], data())
state["widgets"] = False; wd2.apply(lambda k: state.get(k, True))
r = wd2.status_rows()
check("master off: each part on says it waits for the widgets", r["widgets"]["text"] == "Off" and r["widgets_clock"]["text"] == "On, but desktop widgets are off", r)
open(widgets.WIDGETS_FILE, "w").write("{broken"); wd3 = widgets.Widgets(desk, write_file, None)
check("a damaged file: no forecast remembered, no crash", wd3.weather is None)
wd.stop(); wd2.stop()
check("stop: no timers left", wd.weather_timer == 0 and wd.battery_timer == 0)
shutil.rmtree(W, ignore_errors=True)
print(f"widgets: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
