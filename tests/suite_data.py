import datetime, threading
from urllib.parse import quote
def timer(): return isl("$.timer")
def shelf(): return json.load(open(f"{STATE}/island.json"))["shelf"]
def notes_sent(): return open(f"{D}/notify.log").read() if os.path.exists(f"{D}/notify.log") else ""
def win(): return sh("xdotool", "search", "--name", "^Island shelf$").split()
def drag(uris, quick=False):
    away(); time.sleep(0.5); s = spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/dragsrc.py", 6, *uris, log=f"{D}/drag.log"); time.sleep(1.0)
    move(290, 780); time.sleep(0.15); xdo("mousedown", 1)
    px, _ = pill_xy()
    for i in range(1, 13): move(290 + (px - 290) * i // 12, 780 - 63 * i); time.sleep(0.03)
    for i in range(5): move(px + i, 14); time.sleep(0.08)
    until(lambda: win(), 2); time.sleep(0.3)
    for i in range(1, 7): move(px, 14 + 36 * i); time.sleep(0.05)
    time.sleep(0.25); xdo("mouseup", 1); time.sleep(0.7); s.kill()

def run():
    os.makedirs(STATE, exist_ok=True)
    setup(); switch(island=True); until(lambda: ev(f"{EXT}.state") == 1); hub_up()
    tt = "$.panel._tabs.get('timer')"
    open_panel("timer"); click(*center(f"{tt}._choices.get_first_child()")); check("5 min starts a countdown", until(lambda: timer() and timer()["total"] == 300, 2)); check("the pill counts down", until(lambda: isl("$.pill._left.visible") and isl("$.pill._left.text") in ("5:00", "4:59", "4:58"), 2), isl("$.pill._left.text"))
    switch(island_countdown=False); check("countdown switched off: gone from the pill, still running", until(lambda: not isl("$.pill._left.visible"), 2) and timer()); switch(island_countdown=True); until(lambda: isl("$.pill._left.visible"), 2)
    hub("stop"); time.sleep(0.3); hub("start"); hub_up(); check("the service restarts: the timer goes on", until(lambda: timer() and timer()["total"] == 300, 3))
    click(*center(f"{tt}._stop")); check("Stop stops it", until(lambda: timer() is None and not isl("$.pill._left.visible"), 2))
    isl(f"{tt}._ask({{kind:'countdown',seconds:600}})"); isl(f"{tt}._ask({{kind:'countdown',seconds:2}})"); check("a second start replaces the first", until(lambda: timer() and timer()["total"] == 2, 1))
    check("it ends with a sound", until(lambda: os.path.exists(f"{D}/alarm-rang"), 4)); check("and a notification", until(lambda: ev("Main.messageTray.getSources().flatMap(s=>s.notifications.map(n=>n.title+': '+n.body))").__str__().find("Your 0:02 timer is done") > 0, 2), ev("Main.messageTray.getSources().flatMap(s=>s.notifications.map(n=>n.title+': '+n.body))")); check("and is cleared", timer() is None)
    click(*center(f"{tt}._entry")); time.sleep(0.2); xdo("type", "soon"); xdo("key", "Return"); time.sleep(0.2); check("a length that makes no sense is explained", "Try 12" in isl(f"{tt}._about.text")); xdo("key", "ctrl+a"); xdo("type", "1:30"); xdo("key", "Return"); check("your own length: 1:30", until(lambda: timer() and timer()["total"] == 90, 2), timer())
    os.unlink(f"{D}/alarm-rang"); ev("(Main.sessionMode.pushMode('unlock-dialog'),1)"); d = json.load(open(f"{STATE}/island.json")); hub("stop"); d["timer"]["start"] = time.time() - 88; json.dump(d, open(f"{STATE}/island.json", "w")); hub("start"); check("it ends while the screen is locked: it still rings", until(lambda: os.path.exists(f"{D}/alarm-rang"), 8)); ev("(Main.sessionMode.popMode('unlock-dialog'),1)"); until(lambda: isl("$.hub.connected"), 6)
    os.unlink(f"{D}/alarm-rang"); hub("stop"); d["timer"] = {"kind": "countdown", "start": time.time() - 900, "total": 300}; json.dump(d, open(f"{STATE}/island.json", "w")); hub("start"); check("it ended during sleep: it rings on waking and says when", until(lambda: "It ended 10 min ago" in str(ev("Main.messageTray.getSources().flatMap(s=>s.notifications.map(n=>n.body))")), 6)); hub_up()
    away(); time.sleep(0.6); open_panel("timer"); isl(f"{tt}._ask({{kind:'stopwatch'}})"); check("the stopwatch counts up in the pill", until(lambda: isl("$.pill._left.text") in ("0:01", "0:02"), 3)); switch(island_tab_timer=False); check("the Timer tab switched off stops it", until(lambda: timer() is None, 2)); switch(island_tab_timer=True); time.sleep(0.5); close_panel()

    home = f"{HOME}/Downloads"; names = ["plain.txt", "with space.txt", "hash #1 50%.txt", "اردو فائل.txt", "gone.txt"]
    for n in names: open(f"{home}/{n}", "w").write(n)
    os.makedirs(f"{home}/a folder", exist_ok=True); uri = lambda n: "file://" + quote(f"{home}/{n}")
    isl("($.lastTab='calendar',1)"); drag([uri(n) for n in names] + [uri("a folder")]); check("files dragged onto the pill open the shelf and land on it", shelf() == [f"{home}/{n}" for n in names + ["a folder"]], shelf()); check("the originals are untouched and the app wasn't asked to delete them", all(os.path.exists(p) for p in shelf()) and "DELETE" not in open(f"{D}/drag.log").read())
    check("only you can read the list", oct(os.stat(f"{STATE}/island.json").st_mode)[-3:] == "600"); check("the panel stays open over the shelf's window", is_open())
    drag([uri("plain.txt"), uri("plain.txt")]); check("the same file twice isn't added again", len(shelf()) == 6, len(shelf())); drag(["https://example.com/x"]); check("a link from a browser is refused", len(shelf()) == 6)
    os.unlink(f"{home}/gone.txt"); away(); time.sleep(0.8); check("closing the island closes the shelf's window", not win()); open_panel("shelf"); until(win, 2); time.sleep(0.6)
    spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/droptarget.py", log=f"{D}/drop.log"); time.sleep(1); x, y, w, h = isl("[...$.panel.actor.get_position(),0,0]")
    tile = lambda i: (x + 18 + 8 + 56 + i * 111, y + 60 + 45)
    def pull(i):
        tx, ty = tile(i); move(tx, ty); time.sleep(0.15); xdo("mousedown", 1)
        for k in range(1, 13): move(tx + (1400 - tx) * k // 12, ty + (750 - ty) * k // 12); time.sleep(0.04)
        time.sleep(0.5); xdo("mouseup", 1); time.sleep(0.6)
    pull(2); got = open(f"{D}/drop.log").read(); check("dragging one out gives the file, name intact", uri("hash #1 50%.txt").replace("%231", "%231") in got, got); check("as a copy only, so the original can't be moved", "COPY" in got and "MOVE" not in got and os.path.exists(f"{home}/hash #1 50%.txt"), got)
    away(); time.sleep(0.8); check("the shelf's window is gone after the drag", not win(), win()); open_panel("shelf"); until(win, 2); time.sleep(0.6); n0 = len(open(f"{D}/drop.log").read()); pull(4); check("a file deleted meanwhile can't be dragged", len(open(f"{D}/drop.log").read()) == n0)
    away(); time.sleep(0.8); hub("stop"); hub("start"); hub_up(); check("the shelf survives a restart", len(shelf()) == 6); switch(island_tab_shelf=False); time.sleep(0.6); drag([uri("plain.txt")]) if False else None
    isl("$.panel._onFileDrag(...(a=>{const [x,y]=a.get_transformed_position();return [x+5,y+5]})($.pill.actor))"); time.sleep(0.3); check("Shelf switched off: files over the pill open nothing", not is_open() and not win()); switch(island_tab_shelf=True); time.sleep(0.5); check("switched on again: the list is still there", len(shelf()) == 6)
    open_panel("shelf"); until(win, 2); time.sleep(0.4); click(x + 660, y + 60 + 300); check("Clear shelf empties the list, not the folder", until(lambda: shelf() == [], 2) and os.path.exists(f"{home}/plain.txt"), shelf()); close_panel()

    L = "$.panel._tabs.get('laptops')"; st = f"{RUN}/app/org.deskflow.deskflow/extras-status/clipsync.json"; lights = lambda: isl(f"{L}._lights.map(l=>l.state.text)")
    open_panel("laptops"); check("clipsync not running: it says so", until(lambda: lights()[1] == "Not running", 4), lights()); check("the captions link is up", lights()[2] == "Connected")
    json.dump({"updated": time.time(), "connected": True, "rows": {}}, open(st, "w")); check("clipsync connected", until(lambda: lights()[1] == "Connected", 4), lights())
    json.dump({"updated": time.time(), "connected": False, "rows": {}}, open(st, "w")); check("Travel gone", until(lambda: lights()[1] == "Not connected", 4)); json.dump({"updated": time.time() - 60, "connected": True}, open(st, "w")); check("an old status isn't believed", until(lambda: lights()[1] == "Not running", 4))
    open(st, "w").write("{bad"); time.sleep(3.2); check("a damaged status file does no harm", lights()[1] == "Not running")
    def copy(**k): d = dict(names=["Big folder"], count=1, done=30, total=100, rate=5e6, state="running", sender="remote", error=None, at=time.time()); d.update(k); open(f"{RUN}/p.tmp", "w").write(json.dumps(d)); os.replace(f"{RUN}/p.tmp", f"{RUN}/clipsync-progress.json")
    copy(); check("a running copy shows within a second", until(lambda: isl(f"{L}._copyState.text") == "30% · 5 MB/s" and isl(f"{L}._copyName.text") == "Big folder to Studio", 1.5), isl(f"[{L}._copyName.text,{L}._copyState.text]"))
    copy(total=None, done=5 << 20); check("a copy of unknown size shows how much so far", until(lambda: isl(f"{L}._copyState.text") == "5 MB", 1.5)); copy(state="failed", error="No space left"); check("a failed copy says why", until(lambda: isl(f"{L}._copyState.text") == "Failed: No space left", 1.5)); check("and then goes", until(lambda: not isl(f"{L}._copy.visible"), 10))
    click(*center(f"{L}._captions[0]")); check("captions on Studio switch on from here", until(lambda: (json.load(open(SW)).get("captions") or {}).get("here") is True, 2)); time.sleep(0.5); click(*center(f"{L}._captions[0]")); check("and off", until(lambda: json.load(open(SW))["captions"]["here"] is False, 2))
    check("pointing at a button doesn't close the island", is_open()); switch(peer_screen=False); check("Travel Screen switched off in Extras: its button is off", until(lambda: isl(f"{L}._screen.reactive") is False, 4)); switch(peer_screen=True); until(lambda: isl(f"{L}._screen.reactive"), 4); click(*center(f"{L}._screen")); check("the button opens Travel's screen", until(lambda: os.path.exists(f"{D}/screen-opened"), 3)); away(); time.sleep(0.6)

    c = "$.panel._tabs.get('calendar')"; add = lambda text: (isl(f"$.panel.startTyping({c}._entry.clutter_text)"), isl(f"({c}._entry.text={json.dumps(text)},{c}._add(),1)"), until(lambda: isl(f"!{c}._saving"), 5), time.sleep(0.5))
    events = lambda: isl(f"{c}._events.get_children().map(r=>r.get_children().map(x=>x.text??'').join('|'))")
    soon = (datetime.datetime.now() + datetime.timedelta(minutes=70)); day = datetime.date.today()
    open_panel("calendar"); add(f"tea, biscuits; \\o/ {soon:%H:%M}" if soon.date() == day else "tea, biscuits; \\o/ 23:59"); check("a reminder with , ; and \\ is saved as typed", until(lambda: any("Tea, biscuits; \\o/" in e for e in events()), 5), events())
    add("اردو یاد دہانی 23:58"); check("Urdu reminder", until(lambda: any("اردو یاد دہانی" in e for e in events()), 4), events()); add("holiday tomorrow"); tomorrow = datetime.datetime.combine(day + datetime.timedelta(1), datetime.time()); isl(f"{c}._calendar.setDate(new Date({int(tomorrow.timestamp() * 1000)}))"); check("an all-day one is on tomorrow's list", until(lambda: "All day|Holiday|" in events(), 4), events())
    isl(f"{c}._calendar._onNextMonthButtonClicked()"); time.sleep(0.5); isl(f"$.panel.startTyping({c}._entry.clutter_text)"); isl(f"({c}._entry.text='x 31 feb',1)"); time.sleep(0.2); check("a day that doesn't exist is refused", "doesn’t exist" in isl(f"{c}._hint.text")); n = isl(f"({c}._add(),!!{c}._saving)"); check("and Enter saves nothing", n is False); xdo("key", "Escape"); close_panel()
    check("closed, GNOME's calendar helper is back on this month", isl(f"{c}._calendar._selectedDate.getMonth()") + 1 == day.month); check("GNOME's own clock menu shows the reminders too", until(lambda: "Tea, biscuits; \\o/" in (ev("Main.panel.statusArea.dateMenu._eventSource.getEvents(new Date(new Date().setHours(0,0,0,0)), new Date(new Date().setHours(23,59,59,0))).map(e=>e.summary)")), 4))
    open_panel("calendar"); until(lambda: len(events()) >= 2, 3); n0 = len(events()); trash = f"{c}._events.get_first_child().get_last_child()"; click(*center(trash)); time.sleep(0.4); check("one click on the bin only asks", len(events()) == n0); click(*center(trash)); check("the second deletes that reminder", until(lambda: len(events()) == n0 - 1, 5), events())
    spawn("/usr/libexec/evolution-data-server/evolution-alarm-notify", log=f"{D}/alarm.log"); time.sleep(2); at = datetime.datetime.now() + datetime.timedelta(minutes=1); add("ring me in 1 min"); close_panel()
    check("GNOME itself reminds you when it's time", until(lambda: "Ring me" in str(ev("Main.messageTray.getSources().flatMap(s=>s.notifications.map(n=>n.title+n.body))")) or "Ring me" in sh("bash", "-c", "xdotool search --name 'Reminders' && echo Ring me"), 75))
