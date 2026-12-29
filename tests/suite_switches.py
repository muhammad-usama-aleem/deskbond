PILL = ["music", "volume", "brightness", "charger", "countdown", "memory"]
TABS = ["calendar", "music", "laptops", "shelf", "timer", "health", "clipboard", "notes", "lights", "phone"]
ALL = [f"island_{p}" for p in PILL] + [f"island_tab_{t}" for t in TABS]
def tabs_on(): return isl("[...$.panel._buttons].filter(([n,b])=>b.visible).map(([n])=>n)")
def snapshot(): return ev("[Main.uiGroup.get_children().filter(a=>!/dash-label/.test(a.style_class)).length, Main.layoutManager._trackedActors.filter(t=>/island/.test(t.actor.name+' '+t.actor.style_class)).length, Main.panel.statusArea.dateMenu.get_first_child().get_n_children(), Main.panel.statusArea.dateMenu.style_class, Main.panel.statusArea.dateMenu._clockDisplay.visible, Main.osdWindowManager.show.toString().length, Main.messageTray.bannerAlignment]")
def state(): return ev(f"{EXT}.state")
def rows(): return json.load(open(f"{RUN}/app/org.deskflow.deskflow/extras-status/extras.json"))["rows"]

def run():
    setup()  # the add-on is there, but this GNOME has never had it on
    check("starts off: GNOME's own clock is there", state() != 1 and ev("Main.panel.statusArea.dateMenu._clockDisplay.visible"))
    before = snapshot()
    switch(island=True)
    check("the master switches it on within 2 s", until(lambda: state() == 1, 2))
    hub_up()
    check(f"the first time, all {len(TABS)} tabs are on", tabs_on() == TABS, tabs_on())
    check("GNOME's clock label is replaced by the pill", not ev("Main.panel.statusArea.dateMenu._clockDisplay.visible") and isl("$.pill.actor.mapped"))
    check("the pill shows the same text as GNOME's clock", isl("$.pill._time.text === Main.panel.statusArea.dateMenu._clockDisplay.text"))
    for t in TABS:
        switch(**{f"island_tab_{t}": False}); want = [x for x in TABS if x != t]
        ok = until(lambda: tabs_on() == want, 2)
        switch(**{f"island_tab_{t}": True}); check(f"tab {t}: off and on alone, the other {len(TABS) - 1} stay", ok and until(lambda: tabs_on() == TABS, 2), tabs_on())
    for p in PILL:
        switch(**{f"island_{p}": False}); ok = until(lambda: isl(f"$.on('{p}')") is False, 2)
        others = all(isl(f"$.on('{q}')") for q in PILL if q != p) and tabs_on() == TABS
        switch(**{f"island_{p}": True}); check(f"pill {p}: off and on alone, everything else stays", ok and others and until(lambda: isl(f"$.on('{p}')"), 2))
    time.sleep(0.5); r = rows()
    check("every switch reports its state", all(r.get(k, {}).get("text") == "On" for k in ["island"] + ALL), {k: r.get(k) for k in ["island"] + ALL if r.get(k, {}).get("text") != "On"})
    mix = {"island_volume": False, "island_tab_health": False, "island_tab_music": False}
    switch(**mix); until(lambda: len(tabs_on()) == len(TABS) - 2, 2)
    switch(island=False)
    check("the master off: it goes within 2 s", until(lambda: state() != 1, 2))
    check("and GNOME's panel is exactly as before", until(lambda: snapshot() == before, 2), f"{snapshot()} was {before}")
    check("and its connection is closed", until(lambda: not os.path.exists(f"{RUN}/deskbond-island.sock"), 2))
    until(lambda: "Island is off" in rows()["island_tab_notes"]["text"], 3); r = rows()
    check("rows say so while the master is off", r["island_tab_notes"]["text"] == "On, but the Island is off" and r["island_volume"]["text"] == "Off" and r["island"]["text"] == "Off", r["island_tab_notes"])
    switch(island_tab_timer=False)  # flipped while the master is off
    time.sleep(0.4); check("a part flipped while the master is off doesn't wake it", state() != 1)
    switch(island=True); until(lambda: state() == 1, 3); hub_up()
    check("the master on again: the same mix comes back", tabs_on() == ["calendar", "laptops", "shelf", "clipboard", "notes", "lights", "phone"] and isl("$.on('volume')") is False and isl("$.on('music')"), tabs_on())
    check("GNOME restarted: the mix is kept", restart_shell() and until(lambda: len(tabs_on()) == len(TABS) - 3, 3), tabs_on())
    hub("stop"); time.sleep(0.5); hub("start"); check("the service restarted: the mix is kept, and it reconnects", hub_up() and len(tabs_on()) == len(TABS) - 3)
    open(SW, "w").write('{"island": fal'); time.sleep(1)
    check("a damaged switches file changes nothing", state() == 1 and len(tabs_on()) == len(TABS) - 3)
    os.unlink(SW); switch(island=True, **mix); time.sleep(0.8)
    open_panel("calendar"); switch(island_tab_calendar=False)
    check("the open tab is switched off in use: another one takes over", until(lambda: isl("$.panel.tab") != "calendar", 2) and is_open(), isl("$.panel.tab"))
    close_panel(); switch(**{f"island_tab_{t}": False for t in TABS}); until(lambda: tabs_on() == [], 2)
    away(); time.sleep(0.2); move(*pill_xy()); time.sleep(0.8)
    check("every tab off: pointing at the pill opens nothing, and the pill works", not is_open() and isl("$.pill.actor.mapped"))
    xdo("click", 1); check("and a click on it opens GNOME's own menu then", until(lambda: ev("Main.panel.statusArea.dateMenu.menu.isOpen"), 1)); xdo("key", "Escape"); time.sleep(0.4); away()
    switch(island_tab_notes=True); until(lambda: tabs_on() == ["notes"]); open_panel(); ok = isl("$.panel.tab") == "notes"; switch(island_tab_notes=False)
    check("the last tab switched off while open: the panel closes", ok and until(lambda: not is_open(), 2))
    switch(island=False, **{k: False for k in ALL}); until(lambda: state() != 1, 3)
    os.makedirs(f"{RUN}/app/org.deskflow.deskflow/extras-actions", exist_ok=True); open(f"{RUN}/app/org.deskflow.deskflow/extras-actions/island-all-on", "w").close()
    check(f"the button switches the Island and all {len(ALL)} parts on", until(lambda: state() == 1 and tabs_on() == TABS and all(isl(f"$.on('{p}')") for p in PILL), 4))
    saved = json.load(open(SW)); check("and saves that for the Extras window", all(saved.get(k) is True for k in ["island"] + ALL))
    mem0 = None
    for i in range(20):
        switch(island=False); until(lambda: state() != 1, 3); switch(island=True); until(lambda: state() == 1, 3)
        if i == 4: hub_up(); mem0 = int(sh("ps", "-o", "rss=", "-p", open(f"{D}/shell.pid").read().strip()))
    grown = (int(sh("ps", "-o", "rss=", "-p", open(f"{D}/shell.pid").read().strip())) - mem0) / 1024
    hub_up(); open_panel("notes"); ok = is_open(); close_panel()
    check("off and on 20 times: still works", ok and tabs_on() == TABS)
    switch(island=False); until(lambda: state() != 1, 3); time.sleep(0.4)
    check("and leaves nothing behind", snapshot() == before, f"{snapshot()} was {before}")
    check("and GNOME's memory didn't creep up (15 rounds)", grown < 25, f"{grown:.0f} MB")
