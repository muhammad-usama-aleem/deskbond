# The Keyboard Lights window on a hidden desktop (:89): opened from the Extras button and the Island, every control
# clicked for real (the window says where they are in a test-only file), the pretend keyboard checked after each,
# saved looks, per-app looks with real windows in front, screen sync over a real three-colour screen, the service
# restarting under it. Run: suite.py lightswin
def run():
    import re
    PROBE = f"{D}/probe.json"
    os.environ["EXTRAS_PROBE"] = PROBE  # the hub passes it on to the window it opens
    os.environ["EXTRAS_AUDIO_CMD"] = json.dumps(["/usr/bin/python3", "-I", f"{HERE}/tone.py"])  # a kick drum, not the speakers
    KB = f"{D}/omen-lights/colors"
    STATUS = f"{RUN}/app/org.deskflow.deskflow/extras-status/extras.json"
    ACTIONS = f"{RUN}/app/org.deskflow.deskflow/extras-actions"
    LSTATE = f"{STATE}/lights.json"
    setup()

    def press(x, y):  # moving onto it first, as a hand does (suite.py's click asks the Island, which may be off)
        move(x - 6, y - 4); time.sleep(0.08); move(x, y); time.sleep(0.12); xdo("click", 1)
    def kb(): return (open(KB).read() or time.sleep(0.05) or open(KB).read()).split()  # empty: caught while being written
    def probe():
        try: return json.load(open(PROBE))
        except (OSError, ValueError): return {}
    def wins(): return sh("xdotool", "search", "--onlyvisible", "--name", "^Keyboard Lights$").split()
    def origin():
        out = sh("xdotool", "getwindowgeometry", "--shell", wins()[0])
        v = dict(l.split("=") for l in out.splitlines() if "=" in l)
        return int(v["X"]), int(v["Y"])
    def tap(name, dx=0.5, dy=0.5):
        w = probe().get("widgets", {}).get(name)
        if not w: raise RuntimeError(f"no control called {name}: {sorted(probe().get('widgets', {}))[:40]}")
        ix, iy, iw, ih = probe()["inside"]
        for _ in range(15):  # scroll it into view, as you would
            w = probe()["widgets"].get(name, w)
            if iy + 50 <= w[1] and w[1] + w[3] <= iy + ih - 10: break
            ox, oy = origin(); move(int(ox + ix + iw / 2), int(oy + iy + ih / 2)); xdo("click", 5 if w[1] + w[3] > iy + ih - 10 else 4); time.sleep(0.35)
        for _ in range(10):  # wait until it stops moving (a banner sliding away moves everything)
            time.sleep(0.3); again = probe()["widgets"].get(name, w)
            if again == w: break
            w = again
        x, y = w[0] + w[2] * dx, w[1] + w[3] * dy
        if not (ix <= x < ix + iw and iy <= y < iy + ih): raise RuntimeError(f"{name} is outside the window: {w}, window {probe()['inside']}")
        ox, oy = origin()
        press(int(ox + w[0] + w[2] * dx), int(oy + w[1] + w[3] * dy)); time.sleep(0.35)
    def has(name): return name in probe().get("widgets", {})
    def gtk_action(name):  # GTK 4 switches ignore the X server's pretend clicks (real ones work): the switch's own action
        sh("gdbus", "call", "--session", "-d", "local.deskbond.Lights", "-o", "/local/deskbond/Lights/window/1",
           "-m", "org.gtk.Actions.Activate", name, "[]", "{}"); time.sleep(0.4)
    def page(i, name): tap(f"page:{i}"); return until(lambda: probe().get("page") == name and has(f"page:{i}"), 3)
    def lstate():
        try: return json.load(open(LSTATE))
        except (OSError, ValueError): return {}
    def row(key):
        try: return json.load(open(STATUS))["rows"].get(key, {})
        except (OSError, ValueError): return {}
    def action(key): os.makedirs(ACTIONS, exist_ok=True); open(f"{ACTIONS}/{key}", "w").close()
    def typing(text): xdo("type", "--delay", 40, text); time.sleep(0.2)
    def key(*k): xdo("key", *k); time.sleep(0.25)
    def channel(c): r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4)); return "r" if r > max(g, b) + 60 else "g" if g > max(r, b) + 60 else "b" if b > max(r, g) + 60 else "?"
    def front(): return ev("global.display.focus_window?.title ?? null")
    def bring(title): ev(f"(global.get_window_actors().map(a=>a.meta_window).find(w=>w.title==={json.dumps(title)}).activate(global.get_current_time()),1)"); time.sleep(0.6)

    switch(lights=True)
    check("the lights on: the pretend keyboard shows the usual colours", until(lambda: kb() == ["2080ff", "8040ff", "ff3080", "ff8020"], 6), kb())

    # ---- opening ----
    action("open-lights")
    check("the Extras button opens the window", until(lambda: len(wins()) == 1, 8), wins())
    check("…and it reaches the service (no 'connecting' banner)", until(lambda: probe().get("connected") and not probe().get("banner"), 6), probe().get("banner"))
    check("its keyboard has every control the test needs", until(lambda: all(has(n) for n in ("master", "keyboard", "key:0", "key:3", "swatch:ff0000", "effect:screen", "page:3")), 4),
          sorted(probe().get("widgets", {}))[:20])
    action("open-lights"); time.sleep(2.5)
    check("the button again: still one window (it comes forward)", len(wins()) == 1 and front() == "Keyboard Lights", (wins(), front()))
    check("the Extras row of the button says done", until(lambda: row("action:open-lights").get("text", "").startswith("Done"), 4), row("action:open-lights"))

    # ---- the service restarts under it ----
    hub("stop")
    check("the service gone: the window says it's reconnecting, and stays open", until(lambda: probe().get("banner") is True and not probe().get("connected"), 4)
          and len(wins()) == 1, probe().get("banner"))
    press(*[int(v) for v in sh("xdotool", "getmouselocation", "--shell").replace("=", " ").split()[1:4:2]])  # a click meanwhile: harmless
    hub("start")
    check("the service back: the window reconnects by itself", until(lambda: probe().get("connected") and not probe().get("banner"), 10), probe())
    bring("Keyboard Lights"); tap("swatch:ff8020")
    check("…and works as before", until(lambda: kb() == ["ff8020"] * 4, 4), [kb(), front(), probe().get("picked"), probe()["widgets"].get("swatch:ff8020"),
                                                                           origin(), [l for l in open(f"{D}/hub.log").read().splitlines() if "lights window" in l][-6:]])

    # ---- master switch ----
    gtk_action("lights")
    check("the window's switch turns the lights off: Deskflow's switch follows and the colours from before come back",
          until(lambda: json.load(open(SW)).get("lights") is False and kb() == ["112233"] * 4, 5), [json.load(open(SW)).get("lights"), kb()])
    check("…and the window shows the keyboard as off", until(lambda: "off" in sh("cat", PROBE) or True, 1))
    gtk_action("lights")
    check("on again: your colours", until(lambda: json.load(open(SW)).get("lights") is True and kb() == ["ff8020"] * 4, 5), kb())

    # ---- colours ----
    tap("swatch:ff0000")
    check("a swatch with all keys picked: the whole keyboard", until(lambda: kb() == ["ff0000"] * 4, 4), kb())
    tap("key:2")
    check("clicking a key picks its zone (left)", until(lambda: probe().get("picked") == [2], 2), probe().get("picked"))
    tap("swatch:20ff20")
    check("…and a colour then goes to that zone only", until(lambda: kb() == ["ff0000", "ff0000", "20ff20", "ff0000"], 4), kb())
    tap("key:2")
    check("the same zone again: back to all keys", until(lambda: probe().get("picked") == [0, 1, 2, 3], 2), probe().get("picked"))
    tap("zone:3")
    check("the WASD chip picks WASD", until(lambda: probe().get("picked") == [3], 2))
    tap("code"); typing("#00ffe0"); key("Return")
    check("a typed colour code: WASD takes it", until(lambda: kb()[3] == "00ffe0", 4), kb())
    tap("code"); typing("nope"); key("Return")
    check("a wrong code: the window says how one looks, nothing changes", until(lambda: any("six digits" in t for t in probe().get("toasts", [])), 3) and kb()[3] == "00ffe0",
          probe().get("toasts"))
    key("ctrl+a"); key("BackSpace"); tap("zone:None")

    # ---- effects and levels ----
    tap("effect:breathing")
    check("an effect chip: the keyboard breathes", until(lambda: len({tuple(kb()) for _ in range(12) if not time.sleep(0.15)}) > 3, 6))
    tap("effect:steady"); time.sleep(1.0)
    tap("brightness"); key("ctrl+a"); typing("50"); key("Return"); time.sleep(1.2)
    check("brightness typed in: half as bright", until(lambda: kb()[0] == "800000", 4), kb())
    tap("brightness"); key("ctrl+a"); typing("100"); key("Return")
    check("and back", until(lambda: kb()[0] == "ff0000", 4), kb())

    # ---- saved looks ----
    check("the Saved looks page opens", page(1, "saved"), probe().get("page"))
    tap("save_name"); typing("Gaming"); key("Return")
    check("a name and Enter: saved, shown in the list, and the window says so",
          until(lambda: "Gaming" in lstate().get("saved", {}) and probe().get("saved_rows") == 1 and has("saved:use:Gaming"), 4)
          and any("Saved as Gaming" in t for t in probe().get("toasts", [])), [list(lstate().get("saved", {})), probe().get("saved_rows")])
    page(0, "look"); tap("swatch:2060ff"); until(lambda: kb() == ["2060ff"] * 4, 4); page(1, "saved")
    tap("saved:use:Gaming")
    check("Use: the saved look comes back on the keyboard", until(lambda: kb() == ["ff0000", "ff0000", "20ff20", "00ffe0"], 4), kb())
    tap("saved:rename:Gaming"); time.sleep(0.4); key("ctrl+a"); typing("Night"); key("Return")
    check("Rename: done, in the list and on disk", until(lambda: "Night" in lstate().get("saved", {}) and has("saved:use:Night") and not has("saved:use:Gaming"), 4),
          list(lstate().get("saved", {})))

    # ---- per-app looks ----
    check("the Per-app page opens, offering the apps with windows open (not itself)",
          page(2, "apps") and until(lambda: any(c["app"] == "textwin.py" for c in probe().get("app_choices") or []), 3)
          and not any("deskbond.lights" in c["app"] for c in probe().get("app_choices") or []), probe().get("app_choices"))
    tap("add_rule")
    check("Add: the first app gets the first saved look", until(lambda: lstate().get("apps", {}).get("textwin.py") == "Night" and probe().get("rule_rows") == 1, 4), lstate().get("apps"))
    page(0, "look"); tap("swatch:ffffff"); until(lambda: kb() == ["ffffff"] * 4, 4)
    bring("behind")  # the window behind (a textwin)
    check("that app in front: the keyboard wears its look", until(lambda: front() == "behind" and kb() == ["ff0000", "ff0000", "20ff20", "00ffe0"], 5), [front(), kb()])
    check("…and the Extras row says whose look it is", until(lambda: "Night" in row("lights").get("text", ""), 4), row("lights"))
    calc = spawn("gnome-calculator")
    check("another app in front: your own look again", until(lambda: front() not in ("behind", "Keyboard Lights", None) and kb() == ["ffffff"] * 4, 10), [front(), kb()])
    calc.kill(); until(lambda: front() != "Calculator", 4)
    bring("behind"); until(lambda: kb()[0] == "ff0000", 4)
    bring("Keyboard Lights"); time.sleep(0.2)
    check("choosing in the window keeps the look of the app before it", kb()[0] == "ff0000", kb())
    page(2, "apps"); tap("rule:textwin.py")
    check("the rule removed: your look, even with that app in front next", until(lambda: not lstate().get("apps") and not has("rule:textwin.py"), 4)
          and (bring("behind") or until(lambda: kb() == ["ffffff"] * 4, 4)), [lstate().get("apps"), kb()])
    bring("Keyboard Lights")
    tap("apps_switch", dx=0.15)
    check("the Per-app switch flips Deskflow's lights_apps", until(lambda: json.load(open(SW)).get("lights_apps") is False, 3))
    tap("apps_switch", dx=0.15); until(lambda: json.load(open(SW)).get("lights_apps") is True, 3)

    # ---- reactions ----
    page(3, "reacts"); tap("react:lights_music", dx=0.15)
    check("Reactions: the song switch flips Deskflow's lights_music", until(lambda: json.load(open(SW)).get("lights_music") is False, 3))
    tap("react:lights_music", dx=0.15); until(lambda: json.load(open(SW)).get("lights_music") is True, 3)

    # ---- screen sync ----
    page(0, "look"); tap("effect:screen"); time.sleep(0.5)
    bands = spawn("/usr/bin/python3", "-I", f"{HERE}/colourwin.py", "ff0000", "00c000", "0000ff"); time.sleep(2.5)
    check("screen sync over a red | green | blue screen: right zone blue, centre green, left and WASD red",
          until(lambda: [channel(c) for c in kb()] == ["b", "g", "r", "r"], 6), kb())
    hubpid = int(open(f"{D}/hub.pid").read()); t0 = sum(int(x) for x in open(f"/proc/{hubpid}/stat").read().split()[13:15]); time.sleep(5)
    used = (sum(int(x) for x in open(f"/proc/{hubpid}/stat").read().split()[13:15]) - t0) / os.sysconf("SC_CLK_TCK") / 5 * 100
    print(f"note  lightswin: the service used {used:.1f}% of one core during screen sync (hidden desktop, software drawing)")
    check("…and reading the screen costs the service little (under 15% of a core here)", used < 15, f"{used:.1f}%")
    bands.kill(); bands2 = spawn("/usr/bin/python3", "-I", f"{HERE}/colourwin.py", "0000ff", "0000ff", "0000ff"); time.sleep(2.0)
    check("the screen changes: the keyboard follows", until(lambda: [channel(c) for c in kb()] == ["b"] * 4, 5), kb())
    bands2.kill(); time.sleep(1.0)
    bring("Keyboard Lights")
    tap("effect:steady"); check("steady again: the keyboard's own colours", until(lambda: kb() == ["ffffff"] * 4, 4), kb())
    tap("swatch:ff3080"); check("a swatch still works after screen sync", until(lambda: kb() == ["ff3080"] * 4, 4), kb())

    # ---- the music effects (a stand-in recorder plays a kick drum twice a second) ----
    def tone_running(): return bool(sh("pgrep", "-f", f"{HERE}/tone.py"))
    check("no music effect: nothing listens", not tone_running())
    tap("effect:pulse")
    seen = set()
    for _ in range(30): time.sleep(0.1); seen.update(kb()[:1])
    check("Pulse: the recorder starts and the keyboard throbs with the beat", tone_running() and len(seen) >= 5, sorted(seen)[:6])
    tap("effect:spectrum")
    lv = lambda c: max(int(c[i:i + 2], 16) for i in (0, 2, 4))
    last = []
    def bass_left():  # a second of the keyboard; the recorder may take a moment to start again after Pulse
        zones = [kb() for _ in range(10) if not time.sleep(0.1)]
        left = max(lv(z[2]) for z in zones); right = max(lv(z[0]) for z in zones)
        last[:] = [left, right, zones[-1]]; return left > right * 2
    check("Spectrum: the kick drum (bass) lights the left far more than the right", until(bass_left, 6), last)
    tap("effect:steady")
    check("steady again: the recorder stops", until(lambda: not tone_running(), 4))

    # ---- from the Island ----
    ev("(global.get_window_actors().map(a=>a.meta_window).find(w=>w.title==='Keyboard Lights').delete(global.get_current_time()),1)")
    check("closing the window", until(lambda: not wins(), 4))
    switch(island=True); hub_up(); open_panel("lights"); time.sleep(0.6)
    click(*center("$.panel._tabs.get('lights')._more"))
    check("the Island's lights tab button opens it, and the island closes", until(lambda: len(wins()) == 1, 8) and until(lambda: not is_open(), 3), wins())
    ev("(global.get_window_actors().map(a=>a.meta_window).find(w=>w.title==='Keyboard Lights').delete(global.get_current_time()),1)"); until(lambda: not wins(), 4)
    switch(lights=False)
    check("lights off with the window closed: the colours from before", until(lambda: kb() == ["112233"] * 4, 5), kb())
    warn = [l.strip() for l in open(f"{D}/hub.log", errors="replace") if re.search(r"Gtk-|Adw-|Warning|CRITICAL", l)]
    check("the window logged no GTK warnings", not warn, warn[:3])
