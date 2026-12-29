def tab(): return isl("$.panel.tab")
def typing(): return bool(isl("!!$.panel._typing"))

def run():
    setup(); switch(island=True, clipboard_history=True); until(lambda: ev(f"{EXT}.state") == 1); hub_up()
    px, py = pill_xy(); away(); time.sleep(0.3)
    move(px, py); time.sleep(0.09); away(); time.sleep(0.5); check("the mouse only passing over doesn't open it", not is_open())
    move(px, py); check("resting on the pill opens it", until(is_open, 1)); X, Y = isl("$.panel.actor.get_position()")
    check("it hangs from the bar, centred under the pill", Y == 32 and abs(X + 360 - px) <= 2, [X, Y, px])
    for y in range(20, 200, 12): move(px, y); time.sleep(0.02)
    time.sleep(0.8); check("moving from the pill into the panel keeps it open", is_open())
    xdo("mousemove", px, 600); time.sleep(0.15); move(px, 200); time.sleep(0.6); check("slipping out for a moment doesn't close it", is_open())
    away(); check("leaving closes it", until(lambda: not is_open(), 1.5)); time.sleep(0.3); check("and it is really gone", not isl("$.panel.actor.visible"))
    menu = lambda: ev("Main.panel.statusArea.dateMenu.menu.isOpen")
    move(px, py); xdo("click", 1); check("a click on the pill opens the island at once, not GNOME's old menu", until(is_open, 0.6) and not menu()); xdo("click", 1); time.sleep(0.4); xdo("click", "--repeat", 2, "--delay", 80, 1); time.sleep(0.4); check("more clicks on the pill leave it open", is_open() and not menu())
    click(*center("$.panel._bell")); check("the bell opens GNOME's notifications", until(menu, 1) and until(lambda: not is_open(), 1)); xdo("key", "Escape"); check("which close on Esc", until(lambda: not menu(), 1)); away(); time.sleep(0.4)
    ev("(Main.panel.toggleCalendar(),1)"); check("so does GNOME's shortcut for them", until(menu, 1)); ev("(Main.panel.closeCalendar(),1)"); time.sleep(0.4)
    text_window()
    def hand(x): [(move(x + d, py), time.sleep(0.02)) for d in (9, 6, 3, 0)]  # a hand doesn't jump
    for what, x, y in (("selecting text", 1000, 740), ("moving a window", 1000, 666)):
        away(); time.sleep(0.4); move(x, y); time.sleep(0.1); xdo("mousedown", 1)
        for k in range(1, 9): move(x + (px - x) * k // 8, y + (py - y) * k // 8); time.sleep(0.03)
        time.sleep(0.6); check(f"{what} up to the pill with the button held doesn't open it", not is_open())
        if y == 666: [(move(px + (1000 - px) * k // 8, py + (666 - py) * k // 8), time.sleep(0.03)) for k in range(1, 9)]
        xdo("mouseup", 1); time.sleep(0.2); away(); time.sleep(0.3); hand(px); check("and after it, it opens at the first try", until(is_open, 1)); close_panel()
    click(1000, 730); xdo("key", "ctrl+a"); xdo("type", "abc"); time.sleep(0.4)
    open_panel("calendar"); check("opening doesn't take the keyboard from the app", "FOCUS OUT" not in typed().split("TEXT 'abc'")[-1]); xdo("type", "d"); time.sleep(0.3); check("typing still goes to the app", "TEXT 'abcd'" in typed())
    xdo("key", "Escape"); check("Esc closes it", until(lambda: not is_open(), 1)); check("and the app doesn't get that Esc", "KEY" not in typed(), typed()); time.sleep(0.2)
    xdo("key", "Escape"); time.sleep(0.3); check("the next Esc goes to the app again", "KEY 65307" in typed())
    away(); time.sleep(0.4); open_panel("calendar"); click(*center("$.panel._tabs.get('calendar')._entry")); check("a click in the reminder box takes the keyboard", until(typing, 1))
    xdo("type", "call 6pm"); time.sleep(0.3); check("what you type lands there, not in the app", isl("$.panel._tabs.get('calendar')._entry.text") == "call 6pm" and "abcdc" not in typed(), isl("$.panel._tabs.get('calendar')._entry.text"))
    away(); time.sleep(0.9); check("the pointer wandering off doesn't throw away what you typed", is_open())
    click(300, 500); check("a click elsewhere closes it", until(lambda: not is_open(), 1) and not typing()); click(1000, 730); xdo("type", "e"); time.sleep(0.3); check("and the app has the keyboard back", "abcde" in typed(), typed()[-80:])
    open_panel("calendar"); click(*center("$.panel._tabs.get('calendar')._entry")); until(typing, 1); away(); check("an empty box doesn't hold it open", until(lambda: not is_open(), 2) and not typing())

    lost = []; e = "$.panel._tabs.get('calendar')._entry"
    for i in range(12):
        open_panel("calendar"); click(*center(e)); until(typing, 1); xdo("type", "x"); time.sleep(0.05 * (i % 4))
        (lambda: (xdo("key", "BackSpace"), xdo("key", "Escape")), lambda: click(300, 900), lambda: click(*center("$.panel._buttons.get('timer')")))[i % 3](); time.sleep(0.35)
        n = len(typed()); xdo("type", "w"); time.sleep(0.2); lost += [(i, sh("xdotool", "getwindowfocus", "getwindowname"))] if "TEXT" not in typed()[n:] else []; xdo("key", "BackSpace"); isl("($.panel.close(),1)"); away(); time.sleep(0.5)
    check("typing in the island and leaving it 12 times, three ways: your window always gets the keyboard back", not lost, lost)
    stray = []; c = "$.panel._tabs.get('calendar')._calendar"
    for what in (f"{c}._buttons[3]", f"{c}._forwardButton", f"{c}._buttons[0]", f"{c}._buttons[41]", f"{c}._backButton"):
        open_panel("calendar"); click(*center(what)); time.sleep(0.3); f = sh("xdotool", "getwindowfocus", "getwindowname"); stray += [(what[-14:], f)] if f != "typing here" else []
    isl(f"({c}._buttons[5].grab_key_focus(),1)"); isl(f"({c}._buttons[5].destroy(),{c}._rebuildCalendar(),1)"); time.sleep(0.3); f = sh("xdotool", "getwindowfocus", "getwindowname"); stray += [("destroyed while holding it", f)] if f != "typing here" else []
    check("clicking days and months never moves the keyboard off your window", not stray, stray); close_panel()
    a0 = ev("Main.messageTray.bannerAlignment"); open_panel("timer"); check("GNOME's banners move aside while it's open", ev("Main.messageTray.bannerAlignment") != a0); sh("notify-send", "Hello", "from an app"); sh("notify-send", "-u", "low", "Quiet", "no banner, only the dot"); time.sleep(0.6)
    check("a notification arriving doesn't close it or cover it", is_open() and ev("(b=>b.get_transformed_position()[0])(Main.messageTray._bannerBin.get_first_child())") >= X + 720, ev("(b=>b.get_transformed_position()[0])(Main.messageTray._bannerBin.get_first_child())")); close_panel()
    check("and they move back after", ev("Main.messageTray.bannerAlignment") == a0); check("the unread dot shows in the bar and on the bell", ev("Main.panel.statusArea.dateMenu._indicator.visible") and isl("$.panel._unread.visible"))
    open_panel("health"); ev("(Main.overview.show(),1)"); check("the overview closes it", until(lambda: not is_open(), 1)); time.sleep(0.8); move(px, py); time.sleep(0.6); check("and it stays shut in the overview", not is_open()); ev("(Main.overview.hide(),1)"); time.sleep(0.8); away()
    open_panel("timer"); ev("(Main.layoutManager.emit('monitors-changed'),1)"); check("a monitor plugged in or out closes it", until(lambda: not is_open(), 1)); time.sleep(0.3); open_panel(); check("and it opens in place again", isl("$.panel.actor.get_position()") == [X, Y])
    ev("(Main.sessionMode.pushMode('unlock-dialog'),1)"); time.sleep(1); check("the screen locks while it's open: GNOME's clock is back", ev(f"{EXT}.state") != 1 and ev("Main.panel.statusArea.dateMenu._clockDisplay.visible") and ev("Main.modalCount") == 0, ev(f"{EXT}.state"))
    ev("(Main.sessionMode.popMode('unlock-dialog'),1)"); check("unlocked: the island is back", until(lambda: ev(f"{EXT}.state") == 1 and isl("$.hub.connected"), 5)); away(); time.sleep(0.3)
    open_panel("calendar"); isl("$.panel.startTyping($.panel._tabs.get('calendar')._entry.clutter_text)"); ev("(Main.sessionMode.pushMode('unlock-dialog'),1)"); time.sleep(0.6); check("locking while typing lets go of the keyboard", ev("Main.modalCount") == 0); ev("(Main.sessionMode.popMode('unlock-dialog'),1)"); until(lambda: isl("$.hub.connected"), 5); away(); time.sleep(0.3)

    n = "$.panel._tabs.get('notes')"; open_panel("notes"); until(lambda: isl(f"{n}._ready"), 2); click(*center(f"{n}._entry")); until(typing, 1); xdo("type", "line one"); xdo("key", "Return"); xdo("type", "line two"); time.sleep(0.2); isl(f"{n}._text.insert_text('\\nاردو نوٹ 🎂', -1)"); time.sleep(1)
    read = lambda: open(f"{STATE}/island-notes.txt", encoding="utf-8").read()
    check("notes save themselves, with several lines and Urdu", read() == "line one\nline two\nاردو نوٹ 🎂", read()); check("only you can read the file", oct(os.stat(f"{STATE}/island-notes.txt").st_mode)[-3:] == "600")
    for _ in range(30): isl(f"{n}._text.insert_text('\\nmore', -1)")
    time.sleep(0.5); isl(f"{n}._text.set_cursor_position(-1)"); time.sleep(0.4); check("long notes scroll to the cursor", isl(f"{n}._scroll.vadjustment.value") > 100)
    xdo("key", "ctrl+a"); xdo("type", "kept"); time.sleep(0.8); xdo("type", " safe"); time.sleep(0.75); sh("kill", "-9", open(f"{D}/shell.pid").read().strip()); time.sleep(0.3); check("GNOME killed right after typing: the notes are there", read() == "kept safe", read()[:40])
    check("and GNOME comes back with the island", restart_shell() and hub_up()); away(); time.sleep(0.5)
    open_panel("notes"); check("with the notes in it", until(lambda: isl(f"{n}._text.text") == "kept safe", 2)); isl(f"$.panel.startTyping({n}._text)"); hub("stop"); time.sleep(0.4)
    check("the service dies: the pill and clock go on", isl("$.pill.actor.mapped") and is_open()); check("the notes tab says so", "isn’t running" in isl(f"{n}._state.text"), isl(f"{n}._state.text"))
    xdo("key", "End"); xdo("type", " and sound"); time.sleep(0.9); check("what you type meanwhile isn't lost", "Not saved yet" in isl(f"{n}._state.text"), isl(f"{n}._state.text")); hub("start"); hub_up()
    check("it is saved when the service is back", until(lambda: read() == "kept safe and sound", 4), read()); xdo("key", "Escape"); away(); time.sleep(0.4)
    hub("stop"); time.sleep(0.3); open_panel()
    texts = {}
    for t in ("laptops", "health", "clipboard", "timer", "shelf"):
        isl(f"$.panel.show('{t}')"); time.sleep(0.3); texts[t] = isl(f"(function w(a){{let s=a.text&&a.mapped?a.text+' ':''; a.get_children().forEach(c=>s+=w(c)); return s}})($.panel._tabs.get('{t}').actor)")
    check("without the service, its tabs say why", all("isn’t running" in v for v in texts.values()), {k: v for k, v in texts.items() if "isn’t running" not in v}); isl("$.panel.show('calendar')"); time.sleep(0.3); check("and the calendar works without it", isl("$.panel._tabs.get('calendar')._number.text") != ""); hub("start"); hub_up(); close_panel()

    # A window opened before GNOME was killed gets no more keys (ibus goes down with GNOME; same without the island).
    sh("pkill", "-f", "textwin.py typing here 900 650"); text_window("paste here")
    for text in ("first copy", "دوسری کاپی", "third\ncopy"): subprocess.run(["xclip", "-selection", "clipboard", "-i"], input=text.encode()); time.sleep(0.5)
    c = "$.panel._tabs.get('clipboard')"; click(1000, 730); time.sleep(0.2); open_panel("clipboard")
    check("the Clipboard tab lists the copies, newest first", until(lambda: isl(f"{c}._list.get_n_children()") == 3, 2), isl(f"{c}._list.get_n_children()"))
    before = typed("paste here"); click(*center(f"{c}._list.get_child_at_index(1)")); time.sleep(1.2); check("a click pastes it into the window you were in", "دوسری کاپی" in typed("paste here")[len(before):], [before[-60:], typed("paste here")[len(before):][-100:], sh("xdotool", "getactivewindow"), sh("xdotool", "getwindowname", sh("xdotool", "getactivewindow"))]); check("and closes the island", not is_open()); away(); time.sleep(0.4)
    open_panel("clipboard"); until(lambda: isl(f"{c}._list.get_n_children()") == 3, 2); click(*center(f"{c}._list.get_child_at_index(2).get_last_child()")); check("× forgets one copy", until(lambda: isl(f"{c}._list.get_n_children()") == 2, 2) and is_open())
    open(f"{RUN}/app/org.deskflow.deskflow/extras-actions/clear-clipboard-history", "w").close(); check("cleared while open: the list empties", until(lambda: isl(f"{c}._empty.visible"), 2))
    switch(clipboard_history=False); time.sleep(0.6); isl("$.panel.show('timer')"); isl("$.panel.show('clipboard')"); check("history off: the tab offers to switch it on", until(lambda: isl(f"{c}._switch.visible"), 2)); click(*center(f"{c}._switch")); check("and that button works", until(lambda: json.load(open(SW)).get("clipboard_history") is True and isl(f"!{c}._switch.visible"), 3))
    subprocess.run(["xclip", "-selection", "clipboard", "-i"], input=b"a secret thing"); time.sleep(0.8); close_panel(); check("closed, the tab keeps no copies in GNOME", isl(f"{c}._list.get_n_children()") == 0); check("and no copy was written to a log or file", not sh("grep", "-rl", "a secret thing", D, HOME + "/.local", HOME + "/.config", RUN, "--exclude=paste-here.log"), sh("grep", "-rl", "a secret thing", D, HOME + "/.local", RUN))
