# Desktop widgets on a hidden desktop (:87): the real add-on over a stand-in wallpaper window (desktop kind) and
# under an app window, the forecast from a local stand-in for Open-Meteo, every corner, dragging them, clicks going
# through, parts, colours, the overview and Alt+F2 r. Run: suite.py widgets
def run():
    import http.server, threading
    forecast = {"current": {"temperature_2m": 23.6, "weather_code": 61, "is_day": 1},
                "daily": {"temperature_2m_max": [27.2], "temperature_2m_min": [11.4], "sunrise": ["2026-12-23T07:12"], "sunset": ["2026-12-23T17:21"]}}
    asked = []
    class Forecast(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            body = json.dumps(forecast).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
        def log_message(self, *a): pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Forecast)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["EXTRAS_WEATHER_URL"] = f"http://127.0.0.1:{server.server_address[1]}/v1/forecast"  # never the internet
    WX = 'Main.extensionManager.lookup("widgets@deskbond")'
    A = f"{WX}?.stateObj?._widgets?.actor"
    PLACE = f"{HOME}/.local/state/deskbond/widgets-place.json"
    setup()  # (after the desktop icons, so the stand-in lies over them, as Hidamari's video does)
    desk_win = spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/desktopwin.py", "#1e5a8a", log=f"{D}/desktopwin.log")
    until(lambda: ev("global.get_window_actors().some(a=>a.meta_window.title==='desktop stand-in')"), 6)

    def wx(js): return ev(js.replace("$", A))
    def presses(): return [tuple(map(int, l.split()[1:])) for l in open(f"{D}/desktopwin.log") if l.startswith("PRESS")]
    def order():
        return ev(f"(()=>{{const c=global.window_group.get_children();const i=t=>c.findIndex(a=>a.meta_window?.title===t);"
                  f"const top=Math.max(...c.map((a,n)=>a.meta_window?.get_window_type()===1?n:-1));"
                  f"return [top, c.indexOf({A}), i('behind')]}})()")  # [the topmost desktop-kind window, ours, an app window]
    def cards(): return wx("$ ? $.get_children().flatMap(r=>r.get_children()).map(c=>c.style_class.split(' ')[1].slice(4)) : []") or []
    def pos(): return wx("$ ? [$.x, $.y, $.width, $.height] : null")
    def area(): return ev("(a=>[a.x,a.y,a.width,a.height])(Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex))")
    def text(kind): return wx(f"(()=>{{const c=$.get_children().flatMap(r=>r.get_children()).find(c=>c.style_class.includes('dfw-{kind}'));"
                             "const out=[];const w=a=>{if(a instanceof imports.gi.St.Label)out.push(a.text);a.get_children().forEach(w)};w(c);return out})()") or []

    switch(widgets=True)
    check("on: the add-on starts with four widgets: clock, weather, calendar, batteries",
          until(lambda: ev(f"{WX}?.state ?? 0") == 1 and set(cards()) == {"clock", "weather", "calendar", "battery"}, 10), cards())
    check("the forecast came from our stand-in (Testville's position), never the internet",
          until(lambda: asked and "latitude=30.0" in asked[0] and any("24°" in t for t in text("weather")), 8), (asked[:1], text("weather")))
    check("…with words, the high and low, and the next sunrise or sunset", until(lambda: {"Light rain" in text("weather"), "H:27°  L:11°" in text("weather")} == {True}, 3)
          and any(t in ("Sunrise 07:12", "Sunset 17:21") for t in text("weather")), text("weather"))
    clock = ev("imports.gi.GLib.DateTime.new_now_local().format('%H:%M')")
    check("the clock shows the time", any(clock[:4] in t for t in text("clock")), (clock, text("clock")))
    check("the batteries widget shows Studio", any("Studio" in t for t in text("battery")), text("battery"))
    o = order()
    check("stacked over the wallpaper window and under the app window", o[0] >= 0 and o[0] < o[1] < o[2], o)
    ev("(global.get_window_actors().map(a=>a.meta_window).find(w=>w.title==='desktop stand-in').raise(),1)"); time.sleep(0.5)
    tw = text_window("another app", 1100, 600)
    o = order()
    check("after restacking and a new window: still just over the wallpaper", o[1] < o[2] and o[1] == o[0] + 1, o)
    a = area()
    for corner in ("top-right", "bottom-right", "bottom-left", "top-left"):
        switch(widgets_corner=corner); time.sleep(0.8)
        x, y, w, h = pos()
        want_x = a[0] + (a[2] - w - 28 if corner.endswith("right") else 28)
        want_y = a[1] + (a[3] - h - 28 if corner.startswith("bottom") else 28)
        check(f"{corner}: there, clear of the top bar and the dock", abs(x - want_x) <= 1 and abs(y - want_y) <= 1, (pos(), want_x, want_y, a))

    # clicks: through to the desktop with moving off, to the widgets while it's on
    ev("(global.get_window_actors().map(a=>a.meta_window).filter(w=>['behind','another app'].includes(w.title)).forEach(w=>w.minimize()),1)"); time.sleep(0.6)
    x, y, w, h = pos(); n = len(presses())
    move(x + 40, y + 40); time.sleep(0.1); xdo("click", 1); time.sleep(0.5)
    check("moving off: a click on a widget goes through to the desktop under it", len(presses()) == n + 1, presses()[-1:])
    check("…and the widgets don't take clicks", not wx("$.reactive"))
    switch(widgets_move=True); time.sleep(0.8)
    check("'move them by dragging' on: they take the pointer, with a light edge", wx("$.reactive && $.has_style_class_name('dfw-moving')"))
    x, y, w, h = pos(); n = len(presses())
    move(x + 40, y + 40); time.sleep(0.1); xdo("mousedown", 1)
    for i in range(1, 11): move(x + 40 + 50 * i, y + 40 + 30 * i); time.sleep(0.04)
    xdo("mouseup", 1); time.sleep(0.6)
    nx, ny, _, _ = pos()
    check("dragged 500 right and 300 down: they follow, and the desktop got no click", abs(nx - (x + 500)) <= 3 and abs(ny - (y + 300)) <= 3 and len(presses()) == n, (x, y, nx, ny))
    check("…and the spot is kept", os.path.exists(PLACE) and abs(json.load(open(PLACE))["x"] - nx) <= 1, open(PLACE).read() if os.path.exists(PLACE) else None)
    move(nx + 40, ny + 40); time.sleep(0.15); xdo("mousedown", 1)
    for i in range(1, 11): move(nx + 40 + 300 * i, ny + 40 + 200 * i); time.sleep(0.03)
    xdo("mouseup", 1); time.sleep(0.6)
    fx, fy, fw, fh = pos()
    check("dragged off the screen: held on the work area", fx + fw <= a[0] + a[2] and fy + fh <= a[1] + a[3], (pos(), a))
    move(fx + 40, fy + 40); time.sleep(0.15); xdo("mousedown", 1)
    for i in range(1, 11): move(fx + 40 - (fx - nx) * i // 10, fy + 40 - (fy - ny) * i // 10); time.sleep(0.03)
    xdo("mouseup", 1); time.sleep(0.6)
    switch(widgets_move=False); time.sleep(0.8)
    kept = pos()
    check("moving off again: they stay there, and let clicks through", not wx("$.reactive") and abs(kept[0] - nx) <= 3, (kept, nx))
    ev("(imports.gi.Meta.restart('Restarting…', global.context),1)"); time.sleep(4); animate()
    check("after Alt+F2 r: back, in the same spot", until(lambda: ev(f"{WX}?.state ?? 0") == 1 and pos() and abs(pos()[0] - kept[0]) <= 3 and abs(pos()[1] - kept[1]) <= 3, 15), (pos(), kept))
    o = order()
    check("…and still just over the wallpaper", o[1] == o[0] + 1, o)
    switch(widgets_corner="top-right"); time.sleep(0.8)
    x, y, w, h = pos()
    check("a corner picked: the dragged spot is forgotten, and they go there", not os.path.exists(PLACE) and abs(x - (a[0] + a[2] - w - 28)) <= 1, (pos(), os.path.exists(PLACE)))
    switch(widgets_corner="top-left"); time.sleep(0.5)

    switch(widgets_weather=False); time.sleep(0.8)
    check("weather off: its widget goes", "weather" not in cards() and "clock" in cards(), cards())
    switch(widgets_clock=False, widgets_calendar=False, widgets_battery=False); time.sleep(0.8)
    check("every widget off: nothing shows", not wx("$.visible"), cards())
    switch(widgets_clock=True, widgets_calendar=True, widgets_battery=True, widgets_weather=True); time.sleep(0.8)
    check("all back", set(cards()) == {"clock", "weather", "calendar", "battery"}, cards())

    bg = lambda: wx("(c=>[c.red,c.green,c.blue,c.alpha])($.get_children()[0].get_children()[0].get_theme_node().get_background_color())")
    own = bg()
    switch(look=True, look_shell=True, look_island=False, look_extras=False, look_style="light", look_glass="solid", look_bar="solid")
    check("desktop colours on, Light: the widgets turn light, still see-through", until(lambda: bg()[0] > 200 and bg()[3] < 255, 8), (own, bg()))
    switch(look_style="dark"); time.sleep(1.5)
    check("Dark: dark again, see-through", bg()[0] < 80 and bg()[3] < 255, bg())
    switch(look=False); time.sleep(1.5)
    check("desktop colours off: their own glass", bg() == own, (bg(), own))

    ev("(Main.overview.show(),1)"); time.sleep(1.5)
    check("in the overview: hidden with the windows", not ev("global.window_group.visible") and until(lambda: ev("Main.overview.visible"), 3))
    ev("(Main.overview.hide(),1)"); time.sleep(1.5)
    check("…back after it", ev("global.window_group.visible") and wx("$.visible"))
    switch(widgets=False)
    check("off: the add-on stops and the widgets go", until(lambda: ev(f"{WX}?.state ?? 0") != 1 and not ev(f"!!{A}"), 8))
    server.shutdown()
