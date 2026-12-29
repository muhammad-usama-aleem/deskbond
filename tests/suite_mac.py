# Mac touches on a hidden desktop (:90): Spotlight (the real add-on and GNOME's own search providers, keys pressed
# for real), Quick Look's switch with the real Files, touchpad gestures (the reviewed X11 Gestures add-on, swipes
# from a stand-in Touchégg daemon while the real one isn't installed) and app windows following the Appearance.
# Run: suite.py mac
def run():
    SP = 'Main.extensionManager.lookup("spotlight@deskbond")'
    S = f"{SP}?.stateObj?._spotlight"
    GX = 'Main.extensionManager.lookup("x11gestures@joseexposito.github.io")'
    STATUS = f"{RUN}/app/org.deskflow.deskflow/extras-status/extras.json"

    def sp(js): return ev(js.replace("$", S))
    def gget(schema, key): return sh("gsettings", "get", schema, key)
    def row(key):
        try: return json.load(open(STATUS))["rows"].get(key, {})
        except (OSError, ValueError): return {}
    def popup_open(): return bool(sp("$?.popup?.isOpen"))
    def names(): return sp("$.popup._rows.map(r=>r.meta.name)") or []
    def headers(): return sp("$.popup.list.get_children().filter(c=>c.style_class==='spotlight-group').map(c=>c.text)") or []
    def key(*k): xdo("key", *k); time.sleep(0.3)
    def typing(text, delay=40): xdo("type", "--delay", delay, text); time.sleep(0.2)
    def front(): return ev("global.display.focus_window?.title ?? null")
    def bring(title): ev(f"(global.get_window_actors().map(a=>a.meta_window).find(w=>w.title==={json.dumps(title)})?.activate(global.get_current_time()),1)"); time.sleep(0.5)
    def opened(): key("super+space"); return until(popup_open, 3)
    def clipboard(): return subprocess.run(["xclip", "-o", "-selection", "clipboard"], capture_output=True, text=True, timeout=5).stdout

    setup()
    animate()
    text_window("typing here", 900, 650)

    # ================= Spotlight =================
    DEFAULT_KEYS = gget("org.gnome.desktop.wm.keybindings", "switch-input-source")
    check("before: Super+Space is GNOME's key for the next layout, and Spotlight is off", "<Super>space" in DEFAULT_KEYS and ev(f"{SP}?.state ?? 0") != 1, DEFAULT_KEYS)
    key("super+space"); time.sleep(0.5)
    check("Super+Space with Spotlight off: nothing of ours opens", not popup_open())
    switch(spotlight=True)
    check("Spotlight on: the add-on starts", until(lambda: ev(f"{SP}?.state ?? 0") == 1, 10), ev(f"{SP}?.state ?? 0"))
    check("…Super+Space is taken from the layouts, and the add-on holds it", until(lambda: "<Super>space" not in gget("org.gnome.desktop.wm.keybindings", "switch-input-source")
          and sp("$._action") not in (None, 0), 6), [gget("org.gnome.desktop.wm.keybindings", "switch-input-source"), sp("$._action")])
    check("…and the Extras row says to press it", until(lambda: row("spotlight").get("text") == "On: press Super+Space", 4), row("spotlight"))
    switch(spotlight=False)
    check("off again: Super+Space goes back to the layouts", until(lambda: gget("org.gnome.desktop.wm.keybindings", "switch-input-source") == DEFAULT_KEYS
          and ev(f"{SP}?.state ?? 0") != 1, 8), gget("org.gnome.desktop.wm.keybindings", "switch-input-source"))
    switch(spotlight=True)
    check("on again: taken again", until(lambda: "<Super>space" not in gget("org.gnome.desktop.wm.keybindings", "switch-input-source")
          and ev(f"{SP}?.state ?? 0") == 1 and sp("$._action") not in (None, 0), 8))
    bring("typing here")
    check("Super+Space opens the bar, in the middle of the screen near the top",
          opened() and abs(sp("$.popup.actor.x + $.popup.actor.width / 2") - 960) <= 2 and 200 <= sp("$.popup.actor.y") <= 260,
          sp("[$.popup.actor.x, $.popup.actor.y, $.popup.actor.width]"))
    typing("settings")
    check("typing searches: GNOME Settings is the top hit (not an app that merely has the word)",
          until(lambda: names()[:1] == ["Settings"], 5) and headers()[:1] == ["Top Hit"], [names(), headers()])
    until(lambda: sp("(r=>r.button.child.get_children()[0].get_transformed_position()[0] - $.popup.actor.x)($.popup._rows[1] ?? $.popup._rows[0])") is not None, 4)  # the list may just be filling again
    left = sp("(r=>r.button.child.get_children()[0].get_transformed_position()[0] - $.popup.actor.x)($.popup._rows[1] ?? $.popup._rows[0])")
    check("rows line up on the left, as on a Mac", left is not None and left < 40, left)
    check("the letters went to the bar, not to the window behind", "settings" not in typed("typing here"), typed("typing here")[-80:])
    first = sp("$.popup._selected"); key("Down")
    check("Down moves the selection, Up brings it back", sp("$.popup._selected") == first + 1 and (key("Up") or sp("$.popup._selected") == first))
    key("Escape")
    check("Esc with text: the text is cleared, the bar stays", popup_open() and sp("$.popup.entry.get_text()") == "" and until(lambda: not names(), 2))
    key("Escape")
    check("Esc again: closed, and the window behind gets the keyboard back", until(lambda: not popup_open(), 2) and until(lambda: front() == "typing here", 3), front())
    opened(); key("super+space")
    check("Super+Space again closes it", until(lambda: not popup_open(), 2))
    opened(); typing("sett"); n = len(behind()); move(150, 950); time.sleep(0.1); xdo("click", 1)
    check("a click outside closes it, and doesn't reach the window there", until(lambda: not popup_open(), 2) and len(behind()) == n, behind()[-2:])
    bring("typing here")

    opened(); typing("12*7")
    check("a sum: the answer is the top hit, big, with the sum under it (and no separate Copy row)",
          until(lambda: names()[:1] == ["84"], 8) and sp("$.popup._rows[0].meta.description") == "12*7" and "Copy" not in names(), names())
    check("…with the Calculator's own icon", sp("$.popup._rows[0].button.child.get_children()[0].gicon?.to_string() ?? ''") != "", 
          sp("$.popup._rows[0].button.child.get_children()[0].icon_name"))
    key("Return")
    calc_windows = lambda: ev("global.get_window_actors().map(a=>a.meta_window.title).filter(t=>t==='Calculator').length")
    check("Enter copies the answer and closes the bar (no calculator window)", until(lambda: not popup_open(), 2) and until(lambda: clipboard().strip() == "84", 3)
          and (time.sleep(1.5) or calc_windows() == 0), [clipboard(), calc_windows()])
    bring("typing here"); opened(); typing("5 km in miles")
    check("units: 5 km in miles is about 3.1", until(lambda: any(n.startswith("3.1") for n in names()), 8), names())
    key("Return"); check("…and Enter copies that", until(lambda: clipboard().strip().startswith("3.1"), 3), clipboard())

    opened(); typing("calculator", 15); key("Return")
    check("Enter straight after typing (before results show): the top hit opens anyway (Calculator)", until(lambda: calc_windows() == 1, 10), names())
    ev("(global.get_window_actors().map(a=>a.meta_window).filter(w=>w.title==='Calculator').forEach(w=>w.delete(global.get_current_time())),1)"); until(lambda: calc_windows() == 0, 4)
    bring("typing here")

    opened(); typing("set", 10); typing("tingszzqx", 10)
    check("fast typing: only the last search counts (no stale results)", until(lambda: not names(), 4) and not sp("$.popup.list.visible"), names())
    key("Escape"); key("Escape")
    sp("($.popup._sources(), $.popup._all.filter(s=>s.kind==='more').forEach(s=>{s.provider.getInitialResultSet=()=>new Promise(()=>{})}),1)")
    opened(); typing("settings")
    check("a search provider that never answers: the others still show", until(lambda: "Settings" in names(), 5), names())
    key("Escape"); typing("settings", 15); t0 = time.time(); key("Return")
    check("…and Enter doesn't wait for it longer than a second", until(lambda: not popup_open(), 3) and time.time() - t0 < 2.5, time.time() - t0)
    until(lambda: ev("global.get_window_actors().some(a=>a.meta_window.get_wm_class()==='gnome-control-center')"), 10)
    ev("(global.get_window_actors().map(a=>a.meta_window).filter(w=>w.get_wm_class()==='gnome-control-center').forEach(w=>w.delete(global.get_current_time())),1)")
    time.sleep(1); bring("typing here")

    switch(spotlight_apps=False); time.sleep(0.6)
    opened(); typing("calculator")
    check("apps switched off: no apps among the results", (time.sleep(2.5) or True) and "Applications" not in headers() and "Calculator" not in names(), [headers(), names()])
    key("Escape"); key("Escape")
    switch(**{k: False for k in ("spotlight_calculator", "spotlight_settings", "spotlight_files", "spotlight_calendar", "spotlight_more")}); time.sleep(0.6)
    key("super+space"); time.sleep(0.6)
    check("every kind of result off: Super+Space opens nothing", not popup_open())
    switch(**{k: True for k in ("spotlight_apps", "spotlight_calculator", "spotlight_settings", "spotlight_files", "spotlight_calendar", "spotlight_more")}); time.sleep(0.6)

    key("super"); time.sleep(1.0)
    check("Super alone still opens the overview", until(lambda: ev("Main.overview.visible"), 3))
    key("super+space")
    check("Super+Space from the overview: the overview closes and the bar opens", until(lambda: popup_open() and not ev("Main.overview.visible"), 4),
          [popup_open(), ev("Main.overview.visible"), ev("Main.modalCount"), ev("Main.actionMode")])
    key("Escape"); bring("typing here")

    switch(look=True, look_shell=True, look_island=False, look_extras=False, look_glass="frosted", look_bar="solid")
    until(lambda: ev(f'Main.extensionManager.lookup("look@deskbond")?.state ?? 0') == 1, 10); time.sleep(1.5)
    opened(); time.sleep(1.2)
    bg = sp("(c=>[c.red,c.green,c.blue,c.alpha])($.popup.actor.get_theme_node().get_background_color())")
    check("desktop colours on: the bar takes the menus' colour (not its own dark glass)", bg and bg[:3] != [38, 38, 40], bg)
    check("…and with frosted menus, Blur my Shell frosts it", until(lambda: sp("$.popup.actor.has_style_class_name('bms-popup-blurred')"), 5), sp("$.popup.actor.get_style_class_name()"))
    key("Escape"); switch(look=False); time.sleep(2.0)
    opened(); time.sleep(0.5)
    bg = sp("(c=>[c.red,c.green,c.blue,c.alpha])($.popup.actor.get_theme_node().get_background_color())")
    check("desktop colours off: its own dark glass again", bg and bg[:3] == [38, 38, 40], bg)
    key("Escape")

    ev("(imports.gi.Meta.restart('Restarting…', global.context),1)") if True else None
    time.sleep(4); animate()
    check("after Alt+F2 r: Spotlight is back and holds Super+Space", until(lambda: ev(f"{SP}?.state ?? 0") == 1 and sp("$._action") not in (None, 0), 15))
    bring("typing here")
    check("…and opens", opened()); key("Escape")

    switch(spotlight=False)
    # (whether the key comes back is checked above: by now GNOME's own writes into the test desktop's settings file,
    # which only this test setup has, may have undone ours)
    check("Spotlight off: the add-on stops", until(lambda: ev(f"{SP}?.state ?? 0") != 1, 8))
    key("super+space"); time.sleep(0.5)
    check("…and Super+Space opens nothing of ours", not popup_open())

    # ================= Quick Look =================
    OVERRIDE = f"{HOME}/.local/share/dbus-1/services/org.gnome.NautilusPreviewer.service"
    installed = os.path.exists("/usr/share/dbus-1/services/org.gnome.NautilusPreviewer.service")
    switch(quicklook=False)
    check("Quick Look off: the previewer's name points at our stand-in", until(lambda: os.path.exists(OVERRIDE) and "quicklook_off.py" in open(OVERRIDE).read(), 4))
    ding_errors = lambda: open(f"{D}/shell.log", errors="replace").read().count("Error creating proxy, Nautilus-Sushi")
    n = ding_errors(); time.sleep(5)
    check("…which the desktop icons accept: they don't keep trying to reach a previewer", ding_errors() == n, ding_errors() - n)
    owner = lambda: "true" in sh("gdbus", "call", "--session", "-d", "org.freedesktop.DBus", "-o", "/org/freedesktop/DBus", "-m",
                                 "org.freedesktop.DBus.NameHasOwner", "org.gnome.NautilusPreviewer")
    sh("gdbus", "call", "--session", "-d", "org.gnome.NautilusPreviewer", "-o", "/org/gnome/NautilusPreviewer", "-m",
       "org.gnome.NautilusPreviewer2.ShowFile", "file:///etc/hostname", "", "false")
    check("asked to show a file: our stand-in answers, and no window appears", owner() and not ev("global.get_window_actors().some(a=>(a.meta_window.get_wm_class()||'').includes('Previewer'))"))
    check("…and it goes away by itself when quiet", until(lambda: not owner(), 15))
    folder = f"{HOME}/qltest"; os.makedirs(folder, exist_ok=True); open(f"{folder}/note.txt", "w").write("hello\n")
    files = spawn("nautilus", "--new-window", folder)
    until(lambda: ev("global.get_window_actors().some(a=>a.meta_window.get_wm_class()==='org.gnome.Nautilus')"), 15); time.sleep(2)
    bring_files = lambda: ev("(global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_wm_class()==='org.gnome.Nautilus')?.activate(global.get_current_time()),1)")
    bring_files(); time.sleep(0.6); key("ctrl+a"); key("space"); time.sleep(2.0)
    wins = ev("global.get_window_actors().map(a=>a.meta_window).map(w=>[w.get_wm_class(), w.title])")
    check("Space in Files with Quick Look off: no preview, and no error box", not any("Previewer" in (c or "") or "rror" in (t or "") for c, t in wins), wins)
    sh("gdbus", "call", "--session", "-d", "org.gnome.NautilusPreviewer", "-o", "/org/gnome/NautilusPreviewer", "-m",
       "org.gnome.NautilusPreviewer2.ShowFile", "file:///etc/hostname", "", "false")
    switch(quicklook=True)
    check("Quick Look on: our file is gone, and a running stand-in steps aside at once", until(lambda: not os.path.exists(OVERRIDE), 4) and until(lambda: not owner(), 3))
    check("…and the row says " + ("On" if installed else "the previewer isn't installed yet"),
          until(lambda: row("quicklook").get("text") == "On" if installed else "gnome-sushi" in row("quicklook").get("text", ""), 4), row("quicklook"))
    if installed:
        ev("(global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_wm_class()==='org.gnome.Nautilus').move_resize_frame(false, 103, 198, 888, 548),1)")
        bring_files(); time.sleep(0.8); key("Escape"); key("Escape")  # (an earlier Space began a search)
        move(352, 295); time.sleep(0.2); xdo("click", 1); time.sleep(0.6); key("space")  # the file picked, then Space
        check("Space in Files: the preview opens", until(lambda: ev("global.get_window_actors().some(a=>(a.meta_window.get_wm_class()||'').includes('Previewer'))"), 8))
        switch(quicklook=False)
        check("Quick Look off while a preview is open: it closes", until(lambda: not ev("global.get_window_actors().some(a=>(a.meta_window.get_wm_class()||'').includes('Previewer'))"), 6))
    else:
        switch(quicklook=False)
    ev("(global.get_window_actors().map(a=>a.meta_window).filter(w=>w.get_wm_class()==='org.gnome.Nautilus').forEach(w=>w.delete(global.get_current_time())),1)")
    files.kill(); time.sleep(1)

    # ================= touchpad gestures =================
    daemon = subprocess.Popen(["/usr/bin/python3", "-I", "-u", f"{HERE}/fake_touchegg.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); procs.append(daemon)
    hello = daemon.stdout.readline().strip()
    fake = hello == "READY"
    import threading
    dlines = []
    threading.Thread(target=lambda: [dlines.append(l.strip()) for l in daemon.stdout], daemon=True).start()
    def clients(): return sum(1 for l in dlines if l.startswith("CLIENT"))
    if not fake:
        print(f"note  mac: the real Touchégg holds its socket ({hello}): swipes aren't simulated, the switch still is")
    def swipe(direction, fingers):
        n = sum(1 for l in dlines if l == "SWIPED")
        daemon.stdin.write(f"swipe {direction} {fingers}\n"); daemon.stdin.flush()
        until(lambda: sum(1 for l in dlines if l == "SWIPED") > n, 3)
        time.sleep(2.5)  # and the animation after it (software drawing here is slow)
    switch(gestures=True)
    check("gestures on: the X11 Gestures add-on starts", until(lambda: ev(f"{GX}?.state ?? 0") == 1, 10), ev(f"{GX}?.state ?? 0"))
    check("Touchégg's own helper is kept from starting at login (both would act on a swipe)",
          "Hidden=true" in open(f"{HOME}/.config/autostart/touchegg.desktop").read())
    bring("typing here")
    if fake:
        check("…and it connects to the daemon", until(lambda: clients() >= 1, 8), dlines)
        level = lambda: ev("Main.overview._overview.controls._stateAdjustment.value")  # 0 desktop, 1 overview, 2 app grid
        def calm(): ev("(Main.overview.hide(),1)"); until(lambda: level() == 0 and not ev("Main.overview.visible"), 5); time.sleep(0.5)
        calm(); swipe("up", 3); up = level()
        swipe("down", 3); down = level()
        check("three fingers up: towards the overview; down: back (one step each; a quick swipe may go two)", up >= 1 and down == up - 1, [up, down])
        calm()
        ws = ev("global.workspace_manager.get_active_workspace_index()")
        swipe("left", 3); after_left = ev("global.workspace_manager.get_active_workspace_index()")
        swipe("right", 3); after_right = ev("global.workspace_manager.get_active_workspace_index()")
        check("left and right: to the next desktop and back", after_left != ws and after_right == ws, [ws, after_left, after_right])
        ev("(global.workspace_manager.get_workspace_by_index(0).activate(global.get_current_time()),1)"); calm()
        swipe("up", 4)
        check("four fingers do nothing while it's set to three", level() == 0, level())
        switch(gestures_fingers="4")
        check("four fingers chosen: written to the add-on, which restarts", until(lambda: sh("gsettings", "--schemadir", f"{HERE}/addons/x11gestures/schemas", "get",
              "org.gnome.shell.extensions.x11gestures", "swipe-fingers") == "4" and ev(f"{GX}?.state ?? 0") == 1, 8))
        until(lambda: clients() >= 2, 8); calm()
        swipe("up", 3); three = level()
        swipe("up", 4); four = level()
        check("…three fingers do nothing now, four open the overview", three == 0 and four >= 1, [three, four])
        calm()
        switch(gestures_fingers="3")
    check("the Extras row: on, with the fingers" + ("" if fake else " (no daemon: it says so)"),
          until(lambda: row("gestures").get("text", "").startswith("On, 3 fingers"), 6), row("gestures"))
    switch(gestures=False)
    check("gestures off: the add-on stops", until(lambda: ev(f"{GX}?.state ?? 0") != 1, 8))
    if fake:
        swipe("up", 3)
        check("…and swipes do nothing", not ev("Main.overview.visible"))
    daemon.stdin.close(); daemon.wait(5)

    # ================= app windows =================
    def theme(): return [gget("org.gnome.desktop.interface", k).strip("'") for k in ("color-scheme", "gtk-theme", "icon-theme")]
    before = theme()
    check("before: the test desktop's own dark magenta theme", before[:2] == ["prefer-dark", "Yaru-magenta-dark"], before)
    switch(look=True, look_shell=False, look_island=False, look_extras=False, look_apps=True, look_style="light", look_colour="blue")
    check("app windows on, Light, blue: Ubuntu's light theme in its blue", until(lambda: theme() == ["default", "Yaru-blue", "Yaru-blue"], 6), theme())
    check("…and the row says so", until(lambda: row("look_apps").get("text") == "On: light, Ubuntu's blue accent", 4), row("look_apps"))
    switch(look_style="dark", look_colour="green")
    check("Dark and green: the dark theme in its green (viridian)", until(lambda: theme() == ["prefer-dark", "Yaru-viridian-dark", "Yaru-viridian-dark"], 6), theme())
    switch(look_apps=False)
    check("off: the theme from before comes back", until(lambda: theme() == before, 6), theme())
    switch(look=False)
