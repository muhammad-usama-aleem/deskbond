import tempfile
# Window effects on a hidden desktop (:85): the reviewed genie (magic lamp) and wobbly add-ons, switched by the hub,
# with the dock at the bottom as on the real laptop. Genie by the title-bar button, Super+H and code, seen on screen
# mid-way; restore from the dock; no dock at all; five at once; closed or switched off mid-way; maximised windows; the
# overview mid-way. Wobbly while dragging, settling square, tiling, maximise, resize, closed mid-wobble, under the
# Island. Together with rounded corners, Blur my Shell, the desktop widgets and a desktop-kind window. GNOME's
# animations off, master and parts off, Alt+F2 r, and gnome-shell's CPU. Run: suite.py effects
from PIL import Image

GENIE_UUID = "compiz-alike-magic-lamp-effect@hermes83.github.com"
WOBBLY_UUID = "compiz-windows-effect@hermes83.github.com"
LAMP_SCHEMA = ("org.gnome.shell.extensions.com.github.hermes83.compiz-alike-magic-lamp-effect", f"{HERE}/addons/magic-lamp/schemas")
BLUE = (0x1e, 0x5a, 0x8a)
errors = errors_noting_known  # (suite.py) Ubuntu Dock's rebuild warning and rounded corners' own errors: noted


def run():
    def state(uuid): return ev(f"Main.extensionManager.lookup('{uuid}')?.state ?? 0")
    def A(title): return f"global.get_window_actors().find(a=>a.meta_window.title==='{title}')"
    def mw(title, js): return ev(f"(w=>{js})({A(title)}?.meta_window)")
    def effects(title): return ev(f"(a=>a?a.get_effects().map(e=>e.get_name()):null)({A(title)})")
    def frame(title): return mw(title, "(r=>[r.x,r.y,r.width,r.height])(w.get_frame_rect())")
    def lamp_duration(ms): sh("gsettings", "--schemadir", LAMP_SCHEMA[1], "set", LAMP_SCHEMA[0], "duration", ms)
    def shot(name="s"):
        p = f"{D}/{name}.png"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-video_size", "1920x1080", "-i", os.environ["DISPLAY"], "-frames:v", "1", p], check=True)
        return Image.open(p).convert("RGB")
    def not_blue(img, box):
        x0, y0, x1, y1 = [int(v) for v in box]
        px = img.crop((max(x0, 0), max(y0, 0), min(x1, 1920), min(y1, 1080))).getdata()
        return sum(1 for p in px if max(abs(a - b) for a, b in zip(p, BLUE)) > 40)
    def window(title, x, y):
        p = spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/textwin.py", title, x, y, log=f"{D}/{title.replace(' ', '-')}.log")
        until(lambda: ev(f"!!{A(title)}"), 6); time.sleep(0.6); return p
    def gone(title): return until(lambda: not ev(f"!!{A(title)}"), 4)
    def settled(title, seconds=4): return until(lambda: effects(title) == [], seconds)
    def deviation(title):  # how far the wobbly effect bends the window from its rest shape, in pixels (-1: no effect)
        return ev(f"(e=>{{if(!e||!e.deformedObjects)return -1;let m=0;for(let y=0;y<=e.Y_TILES;y++)for(let x=0;x<=e.X_TILES;x++){{"
                  f"const p=e.deformedObjects[y][x];m=Math.max(m,Math.abs(p[0]+e.deltaX-x/e.X_TILES*e.width),Math.abs(p[1]+e.deltaY-y/e.Y_TILES*e.height))}}"
                  f"return Math.round(m)}})({A(title)}?.get_effect('wobbly-compiz-effect'))")
    def drag(title, dx, dy, steps=30, release=True, during=None):
        fx, fy, fw, fh = frame(title); x, y = fx + fw // 2, fy + 12
        move(x, y); time.sleep(0.3); xdo("mousedown", 1); time.sleep(0.3)
        most = -1
        for i in range(1, steps + 1):
            move(x + dx * i // steps, y + dy * i // steps); time.sleep(0.03)
            most = max(most, deviation(title))
        if during: during()
        if release: xdo("mouseup", 1)
        return most
    def top_edge_spread(img, title):  # the rows where the window starts, across its middle columns (0: a straight top)
        fx, fy, fw, fh = frame(title)
        rows = []
        for cx in range(fx + fw // 5, fx + fw * 4 // 5, 6):
            col = [img.getpixel((cx, yy)) for yy in range(fy - 30, fy + 30)]
            rows.append(next((n for n, p in enumerate(col) if max(abs(a - b) for a, b in zip(p, BLUE)) > 40), 99))
        return max(rows) - min(rows)
    def cpu(seconds, busy=None):
        pid = open(f"{D}/shell.pid").read().strip()
        def ticks(): f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split(); return int(f[11]) + int(f[12])
        t0, c0 = time.time(), ticks()
        if busy: busy(seconds)
        else: time.sleep(seconds)
        return round(100 * (ticks() - c0) / os.sysconf("SC_CLK_TCK") / (time.time() - t0), 1)
    def alt_f2_r():  # what Alt+F2 r does on the laptop (a cold start, as at login, may open GNOME's startup overview)
        ev("(imports.gi.Meta.restart('Restarting…', global.context),1)"); time.sleep(4); animate()
        return until(lambda: ev("Main.layoutManager._startingUp") is False, 15) and not ev("Main.overview.visible")
    def circles(seconds, title):
        fx, fy, fw, fh = frame(title); x, y = fx + fw // 2, fy + 12
        move(x, y); time.sleep(0.3); xdo("mousedown", 1); time.sleep(0.3)
        import math
        end, n = time.time() + seconds, 0
        while time.time() < end:
            n += 1; move(int(x + 150 * math.cos(n / 6)), int(y + 100 * math.sin(n / 6))); time.sleep(0.016)
        xdo("mouseup", 1)

    setup()
    sh("gsettings", "set", "org.gnome.shell.extensions.dash-to-dock", "dock-position", "BOTTOM")  # as on the real laptop
    ev("(global.get_window_actors().map(a=>a.meta_window).find(w=>w.title==='behind').minimize(),1)"); time.sleep(0.8)
    spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/desktopwin.py", "#1e5a8a", log=f"{D}/desktopwin.log")
    until(lambda: ev(f"!!{A('desktop stand-in')}"), 6); time.sleep(0.5)
    check("installed but off: GNOME knows both add-ons and neither runs", state(GENIE_UUID) in (2, 6) and state(WOBBLY_UUID) in (2, 6),
          (state(GENIE_UUID), state(WOBBLY_UUID)))

    # ---- genie ----
    print(time.strftime('      %H:%M:%S'), 'enie', flush=True)
    switch(effects=True)
    check("Window effects on: both add-ons start", until(lambda: state(GENIE_UUID) == 1 and state(WOBBLY_UUID) == 1, 10),
          (state(GENIE_UUID), state(WOBBLY_UUID)))
    window("victim", 760, 300)
    dock_y = ev("(a=>{const [ok,r]=a.meta_window.get_icon_geometry();return ok?r.y:null})(" + A("victim") + ")")
    check("the dock (at the bottom) gives the window an icon to pour into", dock_y and dock_y > 900, dock_y)
    lamp_duration(2600)  # slowed for the screenshots only
    fx, fy, fw, fh = frame("victim"); R = (fx, fy, fx + fw, fy + fh); Z = (fx - 200, fy + fh + 20, fx + fw + 200, dock_y - 20)
    before = shot("genie-0")
    check("before: the window covers its place, and the way down to the dock is clear", not_blue(before, R) > fw * fh * 0.95 and not_blue(before, Z) < 50,
          (not_blue(before, R), not_blue(before, Z)))
    click(fx + fw - 87, fy + 18)  # the title bar's minimise button
    time.sleep(0.15)
    mid_fx = ev(f"(e=>e?[Math.round(e.progress*100),e.iconPosition]:null)({A('victim')}.get_effect('minimize-magic-lamp-effect'))")
    time.sleep(0.6); mid = shot("genie-1")
    check("the minimise button: the genie effect runs, aimed down at the dock", mid_fx is not None and mid_fx[1] == 2, mid_fx)  # St.Side.BOTTOM
    check("…seen mid-way: the top of the window has left its place and it pours down towards the dock",
          not_blue(mid, (fx, fy, fx + fw, fy + 40)) < fw * 40 * 0.7 and not_blue(mid, Z) > 1500, (not_blue(mid, (fx, fy, fx + fw, fy + 40)), not_blue(mid, Z)))
    check("…then it's minimised and nothing of it is left on screen",
          until(lambda: mw("victim", "w.minimized") and not ev(f"{A('victim')}.visible"), 5) and settled("victim") and not_blue(shot("genie-2"), R) < 50)
    lamp_duration(400)
    xs, ys = ev("(a=>{const [ok,r]=a.meta_window.get_icon_geometry();return [r.x+r.width/2,r.y+r.height/2]})(" + A("victim") + ")")
    click(int(xs), int(ys)); time.sleep(0.12)
    check("the dock icon brings it back, pouring out (the reverse effect)", "unminimize-magic-lamp-effect" in (effects("victim") or []), effects("victim"))
    check("…and it ends where it was, whole", until(lambda: not mw("victim", "w.minimized"), 3) and settled("victim") and frame("victim") == [fx, fy, fw, fh]
          and not_blue(shot("genie-3"), R) > fw * fh * 0.95, frame("victim"))
    xdo("key", "super+h"); time.sleep(0.1)
    check("Super+H: the genie effect runs too", "minimize-magic-lamp-effect" in (effects("victim") or []), effects("victim"))
    check("…and it's minimised", until(lambda: mw("victim", "w.minimized"), 3) and settled("victim"))
    mw("victim", "(w.unminimize(),1)"); settled("victim")
    mw("victim", "(w.maximize(3),1)"); time.sleep(1.2); settled("victim")
    mw("victim", "(w.minimize(),1)"); time.sleep(0.1)
    check("a maximised window: genie too", "minimize-magic-lamp-effect" in (effects("victim") or []), effects("victim"))
    check("…and it comes back maximised", until(lambda: mw("victim", "w.minimized"), 3) and settled("victim") and (mw("victim", "(w.unminimize(),1)") or True)
          and until(lambda: mw("victim", "w.get_maximized()") == 3 and not mw("victim", "w.minimized"), 3) and settled("victim"))
    mw("victim", "(w.unmaximize(3),1)"); time.sleep(1); settled("victim")

    for n in range(5): window(f"many {n}", 300 + 220 * n, 200 + 60 * n)
    ev("(global.get_window_actors().map(a=>a.meta_window).filter(w=>w.title.startsWith('many ')).forEach(w=>w.minimize()),1)"); time.sleep(0.1)
    running = ev("global.get_window_actors().filter(a=>a.meta_window.title.startsWith('many ')&&a.get_effect('minimize-magic-lamp-effect')).length")
    check("five minimised at once: five genies at once", running == 5, running)
    check("…all five end minimised, with no effect left over", until(lambda: ev("global.get_window_actors().filter(a=>a.meta_window.title.startsWith('many ')).every(a=>a.meta_window.minimized&&!a.visible&&a.get_effects().length===0)"), 5))
    ev("(global.get_window_actors().map(a=>a.meta_window).filter(w=>w.title.startsWith('many ')).forEach(w=>w.unminimize()),1)"); time.sleep(1.2)
    check("…and all five come back", ev("global.get_window_actors().filter(a=>a.meta_window.title.startsWith('many ')).every(a=>!a.meta_window.minimized&&a.visible)"))
    ev("(global.get_window_actors().map(a=>a.meta_window).filter(w=>w.title.startsWith('many ')).forEach(w=>w.delete(global.get_current_time())),1)")
    check("…closed", until(lambda: not ev("global.get_window_actors().some(a=>a.meta_window.title.startsWith('many '))"), 4))

    lamp_duration(2600)
    doomed = window("doomed", 900, 350)
    mw("doomed", "(w.minimize(),1)"); time.sleep(0.4)
    check("closed mid-genie: the effect was running", "minimize-magic-lamp-effect" in (effects("doomed") or []), effects("doomed"))
    doomed.kill()
    check("…the window just goes, nothing stuck on screen", gone("doomed"))
    mw("victim", "(w.minimize(),1)"); time.sleep(0.4)
    ev("(Main.overview.show(),1)")
    check("the overview opened mid-genie: the window ends minimised, the effect gone (our fix: no error)",
          until(lambda: mw("victim", "w.minimized") and effects("victim") == [], 4), effects("victim"))
    ev("(Main.overview.hide(),1)"); time.sleep(1.2)
    mw("victim", "(w.unminimize(),1)"); time.sleep(3.2); settled("victim")
    mw("victim", "(w.minimize(),1)"); time.sleep(0.4)
    switch(effects=False)
    check("Window effects switched off mid-genie: the window still ends minimised, no effect stuck",
          until(lambda: state(GENIE_UUID) != 1 and mw("victim", "w.minimized") and effects("victim") == [], 6), (state(GENIE_UUID), effects("victim")))
    check("…and GNOME's own minimise is back (the add-on's changes undone)",
          ev("Main.wm._shellwm.completed_minimize === Object.getPrototypeOf(Main.wm._shellwm).completed_minimize && !Main.wm.original_minimizeMaximizeWindow_shouldAnimateActor"))
    mw("victim", "(w.unminimize(),1)"); time.sleep(1)
    mw("victim", "(w.minimize(),1)"); time.sleep(0.1)
    check("…a minimise now has no genie", "minimize-magic-lamp-effect" not in (effects("victim") or []) and until(lambda: mw("victim", "w.minimized"), 3), effects("victim"))
    mw("victim", "(w.unminimize(),1)"); time.sleep(1)
    lamp_duration(400)

    # ---- wobbly ----
    print(time.strftime('      %H:%M:%S'), 'obbly', flush=True)
    switch(effects=True); until(lambda: state(GENIE_UUID) == 1 and state(WOBBLY_UUID) == 1, 10)
    start = frame("victim")
    most = drag("victim", 360, 140)
    check("dragging by the title bar: the window wobbles (bent several pixels from its shape)", most >= 5, most)
    check("…and it moved with the pointer", abs(frame("victim")[0] - (start[0] + 360)) <= 4 and abs(frame("victim")[1] - (start[1] + 140)) <= 4, (start, frame("victim")))
    check("…let go: it settles and the effect goes (no animation left running)", settled("victim"), effects("victim"))
    check("…and it ends square on screen", top_edge_spread(shot("wobbly-settled"), "victim") <= 1)
    held = drag("victim", -300, -100, release=False)
    cx, cy = ev("global.get_pointer()")[:2]
    grab = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-video_size", "1920x1080", "-framerate", "10",
                             "-i", os.environ["DISPLAY"], "-t", "1.2", f"{D}/held-%02d.png"])
    import math
    n = 0
    while grab.poll() is None:  # small fast circles: the window keeps bending, but stays where the edge is measured
        n += 1; move(int(cx + 22 * math.cos(n / 2)), int(cy + 14 * math.sin(n / 2))); time.sleep(0.012)
    move(cx, cy); time.sleep(0.05)
    frames = sorted(f for f in os.listdir(D) if f.startswith("held-"))
    spread = max((top_edge_spread(Image.open(f"{D}/{f}").convert("RGB"), "victim") for f in frames[2:]), default=0)
    xdo("mouseup", 1)
    check("…held mid-drag: still wobbling, its top edge visibly curved", held >= 5 and spread >= 3, (held, spread))
    settled("victim")
    mw("victim", "(w.move_resize_frame(false, 700, 300, 260, 197),1)"); time.sleep(0.8)
    fx, fy, fw, fh = frame("victim")
    move(fx + fw + 4, fy + fh // 2); time.sleep(0.6); xdo("mousedown", 1); time.sleep(0.3)
    for i in range(1, 16): move(fx + fw + 4 + 10 * i, fy + fh // 2); time.sleep(0.03)
    during = effects("victim"); xdo("mouseup", 1); time.sleep(0.5)
    check("resizing from an edge: wider, with no effect (the authors' resize effect stays off)", frame("victim")[2] >= fw + 120 and not during, (frame("victim"), during))
    mw("victim", "(w.move_resize_frame(false, 700, 300, 260, 197),1)"); time.sleep(0.8)

    mw("victim", "(w.activate(global.get_current_time()),1)"); time.sleep(0.3)
    xdo("key", "super+Left"); time.sleep(1.5)
    work = ev("(a=>[a.x,a.y,a.width,a.height])(Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex))")
    check("Super+Left: tiled to the left half, then square with no effect left", settled("victim") and frame("victim")[0] == work[0] and abs(frame("victim")[2] - work[2] // 2) <= 2,
          (frame("victim"), work))
    xdo("key", "Escape"); time.sleep(0.4)  # Tiling Assistant's "pick a window for the other half" popup, as on the laptop
    mw("victim", "(w.activate(global.get_current_time()),1)"); time.sleep(0.3)
    xdo("key", "super+Right"); time.sleep(1.5); xdo("key", "Escape"); time.sleep(0.4)
    check("Super+Right: the right half, the same", settled("victim") and abs(frame("victim")[0] + frame("victim")[2] - (work[0] + work[2])) <= 2, frame("victim"))
    mw("victim", "(w.unmaximize(3),1)"); time.sleep(1); settled("victim")
    mw("victim", "(w.move_resize_frame(false, 700, 300, 260, 197),1)"); time.sleep(0.8); settled("victim")
    fx, fy, fw, fh = frame("victim")
    move(fx + fw // 2, fy + 12); time.sleep(0.3); xdo("click", "--repeat", 2, "--delay", 80, 1); time.sleep(0.15)
    bounced = effects("victim")
    check("double-clicking the title bar maximises it (with the authors' maximise bounce), then it's square",
          until(lambda: mw("victim", "w.get_maximized()") == 3, 3) and settled("victim"), (bounced, mw("victim", "w.get_maximized()")))
    move(960, 12 + work[1]); time.sleep(0.3); xdo("click", "--repeat", 2, "--delay", 80, 1)
    check("…and again: back to its size", until(lambda: mw("victim", "w.get_maximized()") == 0, 3) and settled("victim"), mw("victim", "w.get_maximized()"))
    doomed = window("doomed", 1000, 400)
    drag("doomed", 200, 80, release=False)
    wob = effects("doomed")
    doomed.kill()
    check("closed mid-wobble: it was wobbling, and it just goes", "wobbly-compiz-effect" in (wob or []) and gone("doomed"), wob)
    xdo("mouseup", 1); time.sleep(0.3)
    drag("victim", 200, 60, release=False)
    ev("(Main.overview.show(),1)"); time.sleep(0.3); xdo("mouseup", 1)
    check("the overview opened mid-drag: the effect goes", until(lambda: effects("victim") == [], 4), effects("victim"))
    ev("(Main.overview.hide(),1)"); time.sleep(1.2)
    mw("victim", "(w.move_resize_frame(false, 700, 300, 260, 197),1)"); time.sleep(0.8)

    switch(island=True); until(lambda: ev(EXT + "?.state ?? 0") == 1, 8); hub_up(); time.sleep(0.8)
    px, py = pill_xy()
    fx, fy, fw, fh = frame("victim")
    drag("victim", px - (fx + fw // 2), 60 - fy)  # along under the pill
    check("dragged under the Island's pill: the window wobbles, the pill doesn't", ev(f"{I}.pill.actor.get_effects().length") == 0 and settled("victim"))
    away(); time.sleep(0.3); move(*pill_xy())
    check("…and the Island still opens on hover", until(is_open, 3)); close_panel()
    switch(island=False); time.sleep(0.5)
    mw("victim", "(w.move_resize_frame(false, 700, 300, 260, 197),1)"); time.sleep(0.8)

    # ---- together with what the real laptop has on ----
    print(time.strftime('      %H:%M:%S'), 'ogether with what the real laptop has on', flush=True)
    switch(widgets=True)
    WA = 'Main.extensionManager.lookup("widgets@deskbond")?.stateObj?._widgets?.actor'
    until(lambda: ev(f"!!{WA}"), 10)
    seen = []
    mw("victim", "(w.minimize(),1)")
    for _ in range(8): seen.append(ev(f"[{WA}.get_effects().length,{A('desktop stand-in')}.get_effects().length]")); time.sleep(0.06)
    settled("victim"); mw("victim", "(w.unminimize(),1)"); settled("victim")
    drag("victim", 150, 50)
    for _ in range(5): seen.append(ev(f"[{WA}.get_effects().length,{A('desktop stand-in')}.get_effects().length]")); time.sleep(0.06)
    check("desktop widgets and the desktop-kind window never wobble or genie", all(s == [0, 0] for s in seen), seen)
    settled("victim"); switch(widgets=False); time.sleep(0.5)

    print(time.strftime('      %H:%M:%S'), 'blur my shell', flush=True)
    ev("(Main.extensionManager.enableExtension('blur-my-shell@aunetx'),1)")
    blur = until(lambda: state("blur-my-shell@aunetx") == 1, 8)
    mw("victim", "(w.minimize(),1)"); m1 = until(lambda: mw("victim", "w.minimized") and effects("victim") == [], 4)
    mw("victim", "(w.unminimize(),1)"); settled("victim"); most = drag("victim", -150, -50)
    check("with Blur my Shell on: genie and wobbly both work", blur and m1 and most >= 5 and settled("victim"), (blur, m1, most))
    ev("(Main.extensionManager.disableExtension('blur-my-shell@aunetx'),1)"); time.sleep(0.5)

    import pwd
    real = os.path.join(pwd.getpwuid(os.getuid()).pw_dir, ".local/share/gnome-shell/extensions/rounded-window-corners@fxgn")  # the user's own copy, linked
    print(time.strftime('      %H:%M:%S'), 'rounded corners', flush=True)
    if os.path.isdir(real):
        # GNOME starts add-ons in the order they were switched on; on the laptop rounded corners comes before the effects
        switch(effects=False); until(lambda: state(GENIE_UUID) != 1 and state(WOBBLY_UUID) != 1, 6)
        exts = f"{HOME}/.local/share/gnome-shell/extensions"
        for u in (GENIE_UUID, WOBBLY_UUID): os.unlink(f"{exts}/{u}")  # re-made after it: listed (so started) after it, as on the laptop
        os.symlink(real, f"{exts}/rounded-window-corners@fxgn")
        os.symlink(f"{HERE}/addons/magic-lamp", f"{exts}/{GENIE_UUID}"); os.symlink(f"{HERE}/addons/wobbly", f"{exts}/{WOBBLY_UUID}")
        check("Alt+F2 r (to find the rounded corners add-on): back up, on the desktop", alt_f2_r())
        switch(rounded_corners=True)
        check("rounded corners on", until(lambda: state("rounded-window-corners@fxgn") == 1, 10), state("rounded-window-corners@fxgn"))
        switch(effects=True)
        check("…then window effects on after it, as on the laptop", until(lambda: state(GENIE_UUID) == 1 and state(WOBBLY_UUID) == 1, 10))
        check("Alt+F2 r: rounded corners and both effects are running again, on the desktop", alt_f2_r()
              and until(lambda: state(GENIE_UUID) == 1 and state(WOBBLY_UUID) == 1 and state("rounded-window-corners@fxgn") == 1, 15))
        order = ev("Main.extensionManager._extensionOrder")
        check("…in the laptop's order (rounded corners started before the effects)", order.index("rounded-window-corners@fxgn") < order.index(GENIE_UUID), order)
        until(lambda: ev(f"!!{A('victim')}"), 5); time.sleep(1)
        mw("victim", "(w.move_resize_frame(false, 700, 300, 260, 197),1)"); mw("victim", "(w.activate(global.get_current_time()),1)"); time.sleep(1.5)
        fx, fy, fw, fh = frame("victim"); box = (fx - 40, fy - 40, fx + fw + 40, fy + fh + 40)
        base = shot("rounded-0").crop(box)
        mw("victim", "(w.minimize(),1)"); until(lambda: mw("victim", "w.minimized") and effects("victim") == [], 4)
        mw("victim", "(w.unminimize(),1)"); settled("victim"); mw("victim", "(w.activate(global.get_current_time()),1)"); time.sleep(0.8)
        after = shot("rounded-1").crop(box)
        diff = sum(1 for a, b in zip(base.getdata(), after.getdata()) if max(abs(x - y) for x, y in zip(a, b)) > 24)
        check("with rounded corners: after a genie round trip the window, corners and shadow look exactly as before", diff < 60, diff)
        drag("victim", 300, 120); settled("victim"); drag("victim", -300, -120); settled("victim")
        mw("victim", "(w.move_resize_frame(false, 700, 300, 260, 197),1)"); mw("victim", "(w.activate(global.get_current_time()),1)"); time.sleep(1.2)
        after = shot("rounded-2").crop(box)
        diff = sum(1 for a, b in zip(base.getdata(), after.getdata()) if max(abs(x - y) for x, y in zip(a, b)) > 24)
        check("…and after wobbling away and back: no shadow or corner left behind", diff < 60, diff)
    else:
        check("rounded corners add-on found on this laptop (to test with)", False, real)

    # ---- settings ----
    print(time.strftime('      %H:%M:%S'), 'ettings', flush=True)
    sh("gsettings", "set", "org.gnome.desktop.interface", "enable-animations", "false")
    check("GNOME's animations off: the hub switches both add-ons off", until(lambda: state(GENIE_UUID) != 1 and state(WOBBLY_UUID) != 1, 6))
    mw("victim", "(w.minimize(),1)"); time.sleep(0.05)
    check("…a minimise has no genie", "minimize-magic-lamp-effect" not in (effects("victim") or []) and until(lambda: mw("victim", "w.minimized"), 3))
    mw("victim", "(w.unminimize(),1)"); time.sleep(0.6)
    check("…a drag doesn't wobble", drag("victim", 100, 40) == -1)
    sh("gsettings", "set", "org.gnome.desktop.interface", "enable-animations", "true")
    check("animations back on: both add-ons back", until(lambda: state(GENIE_UUID) == 1 and state(WOBBLY_UUID) == 1, 6))
    switch(effects_genie=False)
    check("Genie minimize off: only the genie add-on stops", until(lambda: state(GENIE_UUID) != 1, 6) and state(WOBBLY_UUID) == 1)
    mw("victim", "(w.minimize(),1)"); time.sleep(0.05)
    plain = "minimize-magic-lamp-effect" not in (effects("victim") or []); gone_ = until(lambda: mw("victim", "w.minimized"), 3)
    check("…minimise is plain GNOME again", plain and gone_, (plain, gone_))
    mw("victim", "(w.unminimize(),1)"); back = until(lambda: not mw("victim", "w.minimized") and ev(f"{A('victim')}.visible"), 3)
    time.sleep(2); until(lambda: state(WOBBLY_UUID) == 1, 5)  # GNOME restarts the add-ons started after genie (dock, desktop icons too)
    mw("victim", "(w.activate(global.get_current_time()),1)"); time.sleep(0.5)
    before_ = frame("victim"); dev = drag("victim", -100, -40)
    check("…and wobbly still works (GNOME restarted it along with the add-ons after genie)", back and dev >= 5,
          (back, dev, before_, frame("victim"), state(WOBBLY_UUID), ev("global.display.focus_window?.title")))
    settled("victim")
    switch(effects_genie=True, effects_wobbly=False)
    check("Wobbly windows off (genie on): only the wobbly add-on stops", until(lambda: state(WOBBLY_UUID) != 1 and state(GENIE_UUID) == 1, 6))
    check("…a drag doesn't wobble", drag("victim", 100, 40) == -1)
    switch(effects_wobbly=True); until(lambda: state(WOBBLY_UUID) == 1, 6)

    mw("victim", "(w.move_resize_frame(false, 700, 300, 260, 197),1)"); time.sleep(1)
    mw("victim", "(w.activate(global.get_current_time()),1)"); time.sleep(0.3)
    idle = cpu(3)
    wob = cpu(10, lambda s: circles(s, "victim"))
    settled("victim"); time.sleep(1)
    after = cpu(3)
    switch(effects_wobbly=False); until(lambda: state(WOBBLY_UUID) != 1, 6); time.sleep(0.5)
    plain = cpu(10, lambda s: circles(s, "victim"))
    switch(effects_wobbly=True)
    print(f"      gnome-shell CPU (software drawing on the test desktop): idle {idle}%, dragging plain {plain}%, dragging with wobbly {wob}%, idle after {after}%", flush=True)
    check("CPU: once the wobble has settled gnome-shell goes back to idle (no animation left running)", after <= idle + 3, (idle, after))

    switch(effects=False)
    check("off: both add-ons stop", until(lambda: state(GENIE_UUID) != 1 and state(WOBBLY_UUID) != 1, 6))
    import shutil
    for f in ("shell.log", "hub.log"): shutil.copy(f"{D}/{f}", f"{tempfile.gettempdir()}/deskbond-{f}")
