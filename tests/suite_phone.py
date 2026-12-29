# The Island's Phone tab on a hidden desktop (:86), with a stand-in GSConnect on the private bus: what it shows,
# Ring, Send clipboard, Mirror, files dragged onto the Island and held over the tab, the phone out of reach,
# GSConnect gone, and the tab switched off. Run: suite.py phone
def run():
    import threading
    os.environ["EXTRAS_PHONE_MIRROR"] = f"{D}/mirror"
    open(f"{D}/mirror", "w").write(f"#!/bin/sh\ntouch {D}/mirrored\n"); os.chmod(f"{D}/mirror", 0o755)
    fake = subprocess.Popen(["/usr/bin/python3", "-I", "-u", f"{HERE}/fake_gsconnect.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    procs.append(fake)
    lines = []
    threading.Thread(target=lambda: [lines.append(l.strip()) for l in fake.stdout], daemon=True).start()
    def tell(cmd):
        n = len(lines); fake.stdin.write(cmd + "\n"); fake.stdin.flush(); until(lambda: len(lines) > n, 3); time.sleep(0.5)
    def activated(): return [l for l in lines if l.startswith("ACTIVATE")]
    setup()
    switch(island=True); hub_up(); time.sleep(0.5)
    T = "$.panel._tabs.get('phone')"
    def tab(js): return isl(js.replace("@", T))
    def drop_window(): return sh("xdotool", "search", "--onlyvisible", "--name", "^Island phone drop$")

    check("the Phone tab is among the Island's tabs, and all ten fit beside the bell",
          isl("$.panel._buttons.get('phone').visible") and isl("(r=>r.width <= 720)($.panel._stripRow)"), isl("$.panel._stripRow.width"))
    open_panel("phone"); time.sleep(0.6)
    check("it shows the phone: name, connected, battery", until(lambda: tab("@._name.text") == "Test Phone 12" and tab("@._state.text") == "Connected"
          and tab("@._battery.text") == "76%", 4), [tab("@._name.text"), tab("@._state.text"), tab("@._battery.text")])
    check("its drop window lies over the drop area (and only there)", until(lambda: drop_window(), 4) and (lambda g, r: abs(g[0] - r[0]) <= 2 and abs(g[1] - r[1]) <= 2)(
        [int(v) for v in (lambda o: [o["X"], o["Y"]])(dict(l.split("=") for l in sh("xdotool", "getwindowgeometry", "--shell", drop_window().split()[0]).splitlines() if "=" in l))],
        tab("[...@._drop.get_transformed_position()]")), tab("[...@._drop.get_transformed_position(), ...@._drop.get_transformed_size()]"))
    click(*center(f"{T}._buttons[0]"))
    check("Ring: GSConnect is asked, and the tab says so", until(lambda: "ACTIVATE ring" in activated(), 3) and until(lambda: "Ringing" in tab("@._note.text"), 2), [activated(), tab("@._note.text")])
    click(*center(f"{T}._buttons[1]"))
    check("Send clipboard: asked only now", until(lambda: "ACTIVATE clipboardPush" in activated(), 3), activated())
    tell("battery 41 true")
    check("the battery changes while open: the tab follows, charging", until(lambda: tab("@._battery.text") == "41% · charging", 3), tab("@._battery.text"))
    click(*center(f"{T}._buttons[2]"))
    check("Mirror screen: the phone mirror starts and the island closes", until(lambda: os.path.exists(f"{D}/mirrored"), 4) and until(lambda: not is_open(), 3))
    check("…and the drop window goes with it", until(lambda: not drop_window(), 3))

    # files: dragged onto the island (it opens on the shelf), held over Phone, dropped
    os.makedirs(f"{HOME}/send", exist_ok=True); open(f"{HOME}/send/photo.jpg", "w").write("x")
    uri = f"file://{HOME}/send/photo.jpg"
    away(); time.sleep(0.5); src = spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/dragsrc.py", 12, uri, log=f"{D}/drag.log"); time.sleep(1.2)
    move(290, 780); time.sleep(0.15); xdo("mousedown", 1)
    px, _ = pill_xy()
    for i in range(1, 13): move(290 + (px - 290) * i // 12, 780 - 63 * i); time.sleep(0.03)
    for i in range(5): move(px + i, 14); time.sleep(0.08)
    opened = until(lambda: is_open(), 3)
    bx, by = center("$.panel._buttons.get('phone')")
    for i in range(1, 9): move(px + (bx - px) * i // 8, 14 + (by - 14) * i // 8); time.sleep(0.05)
    for i in range(10): move(bx + (i % 2), by); time.sleep(0.1)
    sprung = until(lambda: isl("$.panel.tab") == "phone", 3)
    check("files dragged onto the island open it, and held over Phone they switch to it", opened and sprung, [opened, isl("$.panel.tab")])
    until(lambda: drop_window(), 3); time.sleep(0.4)
    dx, dy = tab("(a=>{const [x,y]=a.get_transformed_position(),[w,h]=a.get_transformed_size();return [Math.round(x+w/2),Math.round(y+h/2)]})(@._drop)")
    for i in range(1, 9): move(bx + (dx - bx) * i // 8, by + (dy - by) * i // 8); time.sleep(0.05)
    for i in range(4): move(dx + i, dy); time.sleep(0.1)
    before = [drop_window(), sh("xdotool", "getmouselocation"), (dx, dy)]
    xdo("mouseup", 1)
    check("dropped on the drop area: GSConnect is asked to send that file", until(lambda: any(f"('{uri}', False)" in a for a in activated()), 5),
          [activated()[-2:], before, open(f"{D}/drag.log").read(), [l for l in open(f"{D}/hub.log") if "phone" in l.lower()][-3:]])
    check("…and the tab says so", until(lambda: "Sending 1 file to" in tab("@._note.text"), 3), tab("@._note.text"))
    src.kill(); close_panel()

    tell("connected false")
    open_panel("phone"); time.sleep(0.6)
    check("the phone out of reach: the tab says why, and its buttons rest", until(lambda: "out of reach" in tab("@._note.text"), 3)
          and not tab("@._buttons[0].reactive") and tab("@._state.text") == "Not connected", [tab("@._note.text"), tab("@._state.text")])
    n = len(activated()); click(*center(f"{T}._buttons[0]")); time.sleep(0.6)
    check("…a click on Ring does nothing", len(activated()) == n)
    tell("connected true")
    check("back in reach: connected again", until(lambda: tab("@._state.text") == "Connected" and tab("@._buttons[0].reactive"), 4))
    fake.stdin.close(); fake.wait(5)
    check("GSConnect stops: the tab says it isn't running", until(lambda: "GSConnect isn’t running" in tab("@._note.text"), 5), tab("@._note.text"))
    close_panel()
    switch(island_tab_phone=False); time.sleep(0.8)
    check("the Phone tab switched off: gone from the strip", not isl("$.panel._buttons.get('phone').visible"))
    open_panel(); time.sleep(0.4)
    check("…and no drop window appears", not drop_window())
    close_panel()
    switch(island_tab_phone=True)
