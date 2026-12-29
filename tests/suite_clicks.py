"""Real mouse clicks on everything in the island, with a maximized window behind it."""
TABS = ["calendar", "music", "laptops", "shelf", "timer", "health", "clipboard", "notes", "lights"]
def tab(): return isl("$.panel.tab")
def xy(t): return center(f"$.panel._buttons.get('{t}')")

def run():
    setup(); switch(island=True, clipboard_history=True); until(lambda: ev(f"{EXT}.state") == 1); hub_up(); click(600, 700); time.sleep(0.2)
    for text in ("one", "two", "three"): subprocess.run(["xclip", "-selection", "clipboard", "-i"], input=text.encode()); time.sleep(0.4)
    player("one"); pset("one", title="Song", artists=["A"], status="Playing")
    check("GNOME sends clicks on the panel to the island", isl("Main.layoutManager._trackedActors.filter(t=>t.actor===$.panel._strip).every(t=>t.affectsInputRegion)"))
    open_panel(); places = {t: xy(t) for t in TABS}; wrong = []
    for t in TABS * 2:
        click(*places[t]); until(lambda: tab() == t, 1); wrong += [(t, tab())] if tab() != t else []
    check("one click on each icon opens that tab, twice round", not wrong, wrong); wrong = []
    for t in reversed(TABS):
        click(*places[t], times=2); time.sleep(0.45); wrong += [(t, tab(), is_open(), behind_maximized())] if (tab(), is_open(), behind_maximized()) != (t, True, True) else []
    check("a double click does the same, and leaves the window behind alone", not wrong, wrong); wrong = []
    for t in TABS: click(*places[t]); time.sleep(0.12); moved = [u for u in TABS if xy(u) != places[u]]; wrong += [(t, moved)] if moved else []
    check("no icon moves when another tab opens", not wrong, wrong); wrong = []
    import random; random.seed(4); order = [random.choice(TABS) for _ in range(40)]
    for t in order: click(*places[t]); time.sleep(0.02)
    check("40 quick clicks in a row: it ends on the last one", until(lambda: tab() == order[-1], 1) and is_open(), [tab(), order[-1]])
    X, Y = isl("$.panel.actor.get_position()"); n = len(behind())
    for t in TABS:
        for attempt in (1, 2):
            if not is_open(): away(); time.sleep(0.6); open_panel()
            click(*places[t]); time.sleep(0.5)
            for x, y in [(X + 4, Y + 4), (X + 715, Y + 4), (X + 8, Y + 30), (X + 360, Y + 3), (X + 360, Y + 57), (X + 4, Y + 200), (X + 715, Y + 200), (X + 360, Y + 388), (X + 60, Y + 385), (X + 660, Y + 385), (X + 12, Y + 64), (X + 708, Y + 64)]:
                if is_open(): click(x, y, times=attempt); time.sleep(0.03)
    check("clicks and double clicks on its edges, corners and gaps, on every tab, don't slip through", len(behind()) == n and behind_maximized(), behind()[n:][:6]); away(); time.sleep(0.6)

    # every button, box and bar there is, found by looking for them, each clicked and double clicked
    skip = {"Travel Screen", "Notifications"}; heard = 0; deaf = []; kept = []; keys = lambda: ev("global.stage.key_focus !== null") and not isl("!!$.panel._typing")
    FIND = "(function w(a,out){for(const c of a.get_children()){if(!c.mapped)continue; if(c.reactive&&(c.constructor.name.includes('Button')||c.constructor.name.includes('Entry')||c.constructor.name.includes('Slider'))){const [x,y]=c.get_transformed_position(),[q,h]=c.get_transformed_size(); out.push([c.accessible_name||c.style_class||'',Math.round(x+q/2),Math.round(y+h/2)])} w(c,out)} return out})"
    for t in TABS:
        if t == "shelf": continue
        open_panel(); click(*places[t]); time.sleep(0.8); found = [f for f in isl(f"{FIND}($.panel._tabs.get('{t}').actor,[])") if f[0] not in skip and not f[0].startswith("Paste")]
        for name, x, y in found:
            if not is_open() or tab() != t: away(); time.sleep(0.7); open_panel(); click(*places[t]); time.sleep(0.5)
            isl("($.panel._heard=0, $.panel._hook ??= $.panel.actor.connect('captured-event',(_a,e)=>{if(e.type()===6)$.panel._heard++; return false}), 1)")
            click(x, y, times=2); time.sleep(0.12); got = isl("$.panel._heard"); heard += 1; deaf += [(t, name, got)] if got != 2 else []; kept += [(t, name)] if keys() and not time.sleep(0.1) and keys() else []
        xdo("key", "Escape"); away(); time.sleep(0.7)
    check(f"all {heard} buttons, boxes and bars hear both clicks of a double click", heard > 60 and not deaf, deaf[:6]); check("and the window behind heard none, and is still maximized", len(behind()) == n and behind_maximized(), behind()[n:][:6])

    check("after each of them the keyboard is back with your window", not kept, kept[:6])
    open_panel(); click(*places["calendar"]); time.sleep(0.4); click(*center("$.panel._tabs.get('calendar')._calendar._forwardButton")); time.sleep(0.3); tx = len(open(f"{D}/behind.log").read()); xdo("type", "k"); time.sleep(0.4); check("after a click on the month arrow, what you type goes to your window", "TEXT" in open(f"{D}/behind.log").read()[tx:], [sh("xdotool", "getwindowfocus", "getwindowname"), sh("xdotool", "getactivewindow", "getwindowname"), ev("String(global.stage.key_focus)"), ev("Main.modalCount"), isl("!!$.panel._typing"), is_open(), isl("$.panel.tab"), open(f"{D}/behind.log").read()[-160:]]); away(); time.sleep(0.5)
    isl("($.panel._hook && $.panel.actor.disconnect($.panel._hook), $.panel._hook=null, 1)"); open_panel(); click(*places["laptops"]); time.sleep(0.5); cap = lambda: (json.load(open(SW)).get("captions") or {}).get("here", False)
    was = cap(); click(*center("$.panel._tabs.get('laptops')._captions[0]"), times=2); time.sleep(0.8); check("a double click on Captions switches once, not on and off", cap() != was); time.sleep(0.5); click(*center("$.panel._tabs.get('laptops')._captions[0]")); time.sleep(0.5)
    if os.path.exists(f"{D}/screen-opened"): os.unlink(f"{D}/screen-opened")
    k = len(behind()); click(*center("$.panel._tabs.get('laptops')._screen"), times=2); time.sleep(0.8); check("a double click on Travel Screen opens it, and the 2nd click isn't passed to your window", os.path.exists(f"{D}/screen-opened") and len(behind()) == k and behind_maximized()); away(); time.sleep(0.5)
    subprocess.run(["xclip", "-selection", "clipboard", "-i"], input=b"three"); time.sleep(0.8)
    open_panel(); click(*places["clipboard"]); time.sleep(0.6); k = len(behind()); tx = open(f"{D}/behind.log").read().count("TEXT"); state = [isl("$.panel._tabs.get('clipboard')._list.get_children().map(r=>r.get_first_child().accessible_name)"), center("$.panel._tabs.get('clipboard')._list.get_first_child()"), json.load(open(SW)), isl("$.panel.tab")]; click(*center("$.panel._tabs.get('clipboard')._list.get_first_child()"), times=2); pastes = lambda: open(f"{D}/behind.log").read().count("TEXT") - tx; until(lambda: pastes() > 0, 5); time.sleep(0.8); check("a double click on a copy pastes it once", pastes() == 1 and len(behind()) == k, [state, is_open(), sh("xdotool", "getwindowfocus", "getwindowname"), sh("xclip", "-selection", "clipboard", "-o"), [l for l in open(f"{D}/hub.log").read().splitlines() if "switches:" not in l][-6:], open(f"{D}/behind.log").read()[-120:]]); away(); time.sleep(0.5)
    click(600, 700); check("with the island closed, your window gets its clicks as usual", until(lambda: behind()[-1:] == [(600, 700)], 1))
    click(X + 300, Y + 150); check("and in the middle of that place", until(lambda: behind()[-1] == (X + 300, Y + 150), 1), behind()[-2:])
