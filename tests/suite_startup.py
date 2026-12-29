# Start on the desktop after login, on a hidden desktop (:84): with five add-ons starting before Ubuntu's dock (as
# the laptop has more), cold starts (as at login) must come up on the desktop, the overview must still work after,
# the dock's own "Show overview on startup" is followed, the switch off brings the race back, Alt+F2 r and a
# switch-on mid-session leave the user's overview alone, and both of the add-on's paths (early: fade the desktop
# in; late: close the startup overview) are checked directly with GNOME's starting-up state forced for a moment.
# Run: suite.py startup
STARTUP = "startup@deskbond"
BEFORE_DOCK = ("blur-my-shell@aunetx", "island@deskbond", "spotlight@deskbond",
               "compiz-alike-magic-lamp-effect@hermes83.github.com", "compiz-windows-effect@hermes83.github.com")
DOCK = "org.gnome.shell.extensions.dash-to-dock"
errors = errors_noting_known  # (suite.py) switching an add-on off makes GNOME rebuild the dock: noted


def run():
    def state(u): return ev(f"Main.extensionManager.lookup('{u}')?.state ?? 0")
    def S(js): return ev(js.replace("$", f"Main.extensionManager.lookup('{STARTUP}').stateObj"))
    def overview(): return ev("Main.overview.visible")
    def cold():  # GNOME started afresh, as at login (Alt+F2 r is a restart, which never plays the startup overview)
        subprocess.run([f"{HERE}/restart_shell.sh"]); animate()
        up = until(lambda: ev("Main.layoutManager._startingUp") is False, 15); time.sleep(1.5); return up
    def cold_starts(n):
        seen = []
        for _ in range(n):
            cold(); seen.append(overview())
            if seen[-1]: ev("(Main.overview.hide(),1)"); until(lambda: not overview(), 3)
        return seen

    setup()
    switch(startup_desktop=True)
    check("switched on: the hub switches the add-on on", until(lambda: state(STARTUP) == 1, 10), state(STARTUP))
    switch(island=True, spotlight=True, effects=True)
    ev("(Main.extensionManager.enableExtension('blur-my-shell@aunetx'),1)")
    check("five add-ons on that start before the dock (Blur my Shell, Island, Spotlight, genie, wobbly)",
          until(lambda: all(state(u) == 1 for u in BEFORE_DOCK), 12), [state(u) for u in BEFORE_DOCK])
    check("a cold start: back up", cold())
    order = ev("Main.extensionManager._extensionOrder")
    check("…GNOME started ours right after Blur my Shell (both have two session modes), before the others and the dock",
          order[:2] == ["blur-my-shell@aunetx", STARTUP] and order.index(STARTUP) < order.index("ubuntu-dock@ubuntu.com"), order)
    seen = cold_starts(10)
    check("ten cold starts: always the desktop, never the overview", not any(seen), seen)
    check("…GNOME's own startup step is back afterwards, and the overview keeps its place",
          ev("!Object.prototype.hasOwnProperty.call(Main.overview,'runStartupAnimation') && Main.sessionMode.hasOverview"))
    check("…the desktop is fully shown, the top bar and dock there", ev("Main.layoutManager.uiGroup.opacity") == 255 and ev("Main.panel.visible"))
    xdo("key", "super"); opened = until(overview, 3); xdo("key", "Escape"); closed = until(lambda: not overview(), 3)
    check("…the Super key still opens the overview, and Esc closes it", opened and closed, (opened, closed))

    sh("gsettings", "set", DOCK, "disable-overview-on-startup", "false")
    seen = cold_starts(2)
    check("the dock's own 'Show overview on startup' on: the overview opens, as chosen", all(seen), seen)
    sh("gsettings", "reset", DOCK, "disable-overview-on-startup")

    switch(startup_desktop=False)
    check("switched off: the add-on stops", until(lambda: state(STARTUP) != 1, 8), state(STARTUP))
    seen = cold_starts(8)
    check("…and the race is back: the overview opened in at least one of 8 cold starts", any(seen), seen)
    switch(startup_desktop=True)
    check("switched on again", until(lambda: state(STARTUP) == 1, 8))

    ev("(imports.gi.Meta.restart('Restarting…', global.context),1)"); time.sleep(4); animate()
    check("Alt+F2 r: the desktop, the add-on running, GNOME's step untouched", until(lambda: ev("Main.layoutManager._startingUp") is False, 15)
          and not overview() and until(lambda: state(STARTUP) == 1, 8) and S("!$._patched && !$._done"))

    switch(startup_desktop=False); until(lambda: state(STARTUP) != 1, 8)
    ev("(Main.overview.show(),1)"); until(overview, 3)
    switch(startup_desktop=True); until(lambda: state(STARTUP) == 1, 8); time.sleep(1)
    check("switched on mid-session with the overview open: it's left open (only startup is touched)", overview() and S("!$._patched && !$._done"))
    ev("(Main.overview.hide(),1)"); until(lambda: not overview(), 3)

    # both paths, with GNOME's starting-up state forced for a moment
    S("(Main.layoutManager._startingUp=true, $.disable(), $.enable(), 1)")
    check("early (overview not open yet): it takes GNOME's open-the-overview step", S("$._patched && !!$._done")
          and ev("Object.prototype.hasOwnProperty.call(Main.overview,'runStartupAnimation')"))
    ev("(globalThis._called=0, Main.overview.runStartupAnimation(()=>{globalThis._called=1}), 1)")
    check("…GNOME's call fades the desktop in instead: no overview, fully shown, and GNOME is told it's done",
          until(lambda: ev("globalThis._called") == 1, 3) and not overview() and ev("Main.layoutManager.uiGroup.opacity") == 255)
    S("($._restore(), Main.layoutManager._startingUp=false, 1)")
    check("…and at the end of startup GNOME's step is back", ev("!Object.prototype.hasOwnProperty.call(Main.overview,'runStartupAnimation')") and S("!$._patched && !$._done"))
    ev("(Main.overview.show(),1)"); until(overview, 3)
    S("(Main.layoutManager._startingUp=true, $.disable(), $.enable(), 1)")
    check("late (GNOME already opened the startup overview): it waits for the end of startup", S("!$._patched && !!$._done") and overview())
    S("($._closeOverview(), Main.layoutManager._startingUp=false, 1)")
    check("…then closes it", until(lambda: not overview(), 3) and S("!$._done"))
    sh("gsettings", "set", DOCK, "disable-overview-on-startup", "false")
    S("(Main.layoutManager._startingUp=true, $.disable(), $.enable(), Main.layoutManager._startingUp=false, 1)")
    check("the dock wants the overview: nothing taken over", S("!$._patched && !$._done"))
    sh("gsettings", "reset", DOCK, "disable-overview-on-startup")
    S("($.disable(), $.enable(), 1)")
    check("not starting up: nothing taken over", S("!$._patched && !$._done"))

    switch(island=False, spotlight=False, effects=False)
    ev("(Main.extensionManager.disableExtension('blur-my-shell@aunetx'),1)"); time.sleep(1)
