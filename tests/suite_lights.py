"""The Lights tab and the reactions, through the real add-on and service, on a pretend keyboard driver."""
T = "$.panel._tabs.get('lights')"; DEV = f"{D}/omen-lights"
def kb(): return open(f"{DEV}/colors").read().split()
def saved(): return json.load(open(f"{STATE}/lights.json"))["look"]
def zone(i): return center(f"{T}._zones[{i}]")
def swatch(i): return center(f"{T}._swatches.get_child_at_index({i})")
def row(k): return json.load(open(f"{RUN}/app/org.deskflow.deskflow/extras-status/extras.json"))["rows"][k]["text"]

def run():
    setup(); before = kb(); switch(island=True); until(lambda: ev(f"{EXT}.state") == 1); hub_up()
    open_panel(); click(*center("$.panel._buttons.get('lights')")); check("the Lights tab opens with a click", until(lambda: isl("$.panel.tab") == "lights", 1)); check("lights switched off: it offers to switch them on, and the keyboard is untouched", until(lambda: isl(f"{T}._switch.visible"), 2) and kb() == before)
    click(*center(f"{T}._switch")); check("which works", until(lambda: json.load(open(SW)).get("lights") is True and isl(f"{T}._controls.visible"), 3)); check("the keyboard shows your colours", until(lambda: kb() == ["2080ff", "8040ff", "ff3080", "ff8020"], 3), kb())
    check("the drawn keyboard shows the same", until(lambda: isl(f"{T}._zones.map(z=>z._color)") == kb(), 2))
    click(*swatch(0)); check("a click on red: the whole keyboard turns red", until(lambda: kb() == ["ff0000"] * 4, 3), kb()); click(*zone(0)); time.sleep(0.2); click(*swatch(9)); check("one part picked: only that one changes", until(lambda: kb() == ["2060ff", "ff0000", "ff0000", "ff0000"], 3), kb())
    click(*zone(3)); time.sleep(0.2); click(*swatch(14)); check("WASD by itself, though it lies inside the left part", until(lambda: kb() == ["2060ff", "ff0000", "ff0000", "ffffff"], 3), kb()); click(*zone(3)); time.sleep(0.2); check("clicking it again: the whole keyboard", isl(f"{T}._picked.size") == 4)
    click(*center(f"{T}._code")); time.sleep(0.2); xdo("type", "#12ab34"); xdo("key", "Return"); check("a typed colour code", until(lambda: kb() == ["12ab34"] * 4, 3), kb()); xdo("type", "greenish"); xdo("key", "Return"); time.sleep(0.2); check("a wrong one is explained", "six digits" in isl(f"{T}._note.text")); xdo("key", "ctrl+a"); xdo("key", "BackSpace"); click(*center("$.panel._buttons.get('lights')")); time.sleep(0.3)
    for name in ("breathing", "wave", "rainbow", "candle", "aurora"):
        click(*center(f"{T}._effects.get('{name}')")); ok = until(lambda: saved()["effect"] == name, 3); seen = set(); end = time.time() + 1.6
        while time.time() < end: seen.add(tuple(kb())); time.sleep(0.05)
        check(f"effect {name}: the keyboard moves", ok and len(seen) > 5, len(seen))
    click(*swatch(5)); check("a colour while Aurora runs: back to steady, in that colour", until(lambda: kb() == ["20ff20"] * 4, 3), kb())
    x, y = center(f"{T}._brightness"); w = isl(f"{T}._brightness.width"); click(x - w // 2 + 10, y); check("the brightness bar dims it", until(lambda: saved()["brightness"] < 20, 3) and until(lambda: int(kb()[0][2:4], 16) < 60, 2), [saved()["brightness"], kb()]); click(x + w // 2 - 8, y); until(lambda: saved()["brightness"] > 95, 3)
    open(f"{DEV}/on", "w").write("0\n"); check("the light key switched it off: the tab says so", until(lambda: "Fn+F4" in isl(f"{T}._note.text"), 5), isl(f"{T}._note.text")); open(f"{DEV}/on", "w").write("1\n"); check("and stops saying so", until(lambda: "Fn+F4" not in isl(f"{T}._note.text"), 5))
    n = os.stat(f"{DEV}/colors").st_mtime_ns; close_panel(); time.sleep(0.8); n = os.stat(f"{DEV}/colors").st_mtime_ns; time.sleep(1.5); check("steady colours, tab closed: nothing is sent to the keyboard", os.stat(f"{DEV}/colors").st_mtime_ns == n)

    sh("/usr/bin/python3", "-I", "-c", f"from PIL import Image; Image.new('RGB',(300,300),(230,40,200)).save('{HOME}/Pictures/c.png')"); own = kb(); player("one"); pset("one", title="S", status="Playing", art=f"file://{HOME}/Pictures/c.png")
    want = lambda: "".join(f"{int(v):02x}" for v in isl("$.players.color.match(/[0-9]+/g)")); check("a song plays: the keyboard takes its cover's colour", until(lambda: kb() == [want()] * 4 and kb() != own, 4), [kb(), want()]); check("and Extras says so", until(lambda: "song" in row("lights"), 12), row("lights"))
    switch(island_music=False, island_tab_music=False); time.sleep(0.8); check("also with the pill's music and the Music tab off", kb() == [want()] * 4); switch(island_music=True, island_tab_music=True); pset("one", status="Paused"); check("paused: your colours are back", until(lambda: kb() == own, 4), kb())
    switch(lights_music=False); time.sleep(0.5); pset("one", status="Playing"); time.sleep(1.5); check("the song's colour switched off: it stays yours", kb() == own, kb()); pset("one", status="Paused"); switch(lights_music=True)
    open_panel("timer"); isl("($.panel._tabs.get('timer')._ask({kind:'countdown',seconds:2}),1)"); seen = set(); end = time.time() + 5.5
    while time.time() < end: seen.update(kb()[:1]); time.sleep(0.04)  # the pretend driver is a plain file, empty while it's rewritten
    check("a timer ends: white flashes, then your colours", {"ffffff", "000000"} <= seen and until(lambda: kb() == own, 3), seen); close_panel()
    for k in ("lights", "lights_music", "lights_timer", "lights_memory"): until(lambda: row(k).startswith("On"), 11)
    check("every row reports its state", all(row(k).startswith("On") for k in ("lights", "lights_music", "lights_timer", "lights_memory", "island_tab_lights")))
    restart_shell(); hub_up(); check("GNOME restarts: the keyboard keeps its colours", kb() == own); hub("stop"); time.sleep(0.5); check("the service stops: they stay", kb() == own); hub("start"); hub_up(); time.sleep(1.2); check("and starts: still the same", kb() == own, kb())
    switch(island=False); time.sleep(1); check("the Island off: the lights stay on by themselves", kb() == own); switch(lights=False); check("lights off: the colours from before you ever used it", until(lambda: kb() == before, 3), kb())
