#!/usr/bin/python3
"""Deskbond Phone — control panel for phone <-> laptop continuity.
Front end to: GSConnect (messages/notifications), BlueZ (call audio), `phone` script (calls)."""
import json, os, re, subprocess, sys, threading, time
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Gdk

APP_ID = "local.deskbond.Phone"
HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
PHONE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin/phone")
CONF_DIR = f"{HOME}/.config/deskbond"
CONF = f"{CONF_DIR}/phone.json"  # config.json is the rest of Deskbond's
ENV = f"{CONF_DIR}/phone.env"
AUTOSTART = f"{HOME}/.config/autostart/{APP_ID}.desktop"
GS_BUS = "org.gnome.Shell.Extensions.GSConnect"
GS_PATH = "/org/gnome/Shell/Extensions/GSConnect"

CSS = """
.dial { min-width: 64px; min-height: 64px; border-radius: 999px; font-size: 22px; font-weight: 300; }
.callbtn { min-width: 64px; min-height: 64px; border-radius: 999px; }
.green { background: #34c759; color: white; } .green:hover { background: #2fb350; }
.red { background: #ff3b30; color: white; }   .red:hover { background: #e6352b; }
.number { font-size: 28px; font-weight: 300; }
.dot-on { color: #34c759; } .dot-off { color: #8e8e93; }
.sidebar-row { padding: 10px 12px; }
"""

def load_conf():
    try: return json.load(open(CONF))
    except Exception: return {"call_control": True}

def save_conf(c):
    os.makedirs(CONF_DIR, exist_ok=True); json.dump(c, open(CONF, "w"), indent=1)

def env():
    d = {}
    try:
        for l in open(ENV):
            if "=" in l:
                k, v = l.strip().split("=", 1); d[k] = v.strip("'\"")
    except Exception: pass
    return d

def adb_path():
    from shutil import which
    return which("adb") or f"{HOME}/.local/opt/scrcpy/adb"

def run(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return 1, str(e)

LOG = f"{HOME}/.cache/deskbond-phone.log"
def log(msg):
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 200000: os.replace(LOG, LOG + ".1")
        with open(LOG, "a") as f: f.write(time.strftime("%m-%d %H:%M:%S ") + msg + "\n")
    except Exception: pass

def bg(fn, done=None):
    def w():
        res = fn()
        # always run the callback exactly once, whatever it returns
        if done: GLib.idle_add(lambda: (done(res), False)[1])
    threading.Thread(target=w, daemon=True).start()

def adb_shell(script, timeout=8):
    e = env(); ip = e.get("PHONE_IP")
    if not ip: return 1, ""
    return run([adb_path(), "-s", f"{ip}:{e.get('ADB_PORT','5555')}", "shell", script], timeout)

FEATURES = [  # key, title, subtitle, gsconnect plugins
    ("sms", "Messages", "Read and send SMS from this laptop", ["sms"]),
    ("notification", "Notifications", "Show phone notifications here and reply to them", ["notification"]),
    ("telephony", "Incoming-call alerts", "Caller name popup when the phone rings", ["telephony"]),
    ("clipboard", "Shared clipboard", "Copy on one device, paste on the other", ["clipboard"]),
    ("share", "File sharing", "Send files and browse phone storage", ["share", "sftp"]),
    ("mpris", "Media controls", "Control laptop music and video from the phone", ["mpris"]),
]

class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.conf = load_conf(); self.win = None; self.tray = None
        self.state = "unknown"; self.adb_ok = False; self.contacts = []; self.caller = ""
        self.bus = None; self.dev_path = None; self.dev_settings = None; self.started = False; self.sims = {}; self.recents = []; self.wake = threading.Event()
        self.last_call = 0; self.last_ring = 0; self.prep_left = 0; self.last_prep = 0; self.last_load = 0; self.loading = False

    # ---------- lifecycle
    def do_command_line(self, cl):
        background = "--background" in cl.get_arguments()
        if not self.started:
            self.started = True; self.setup()
        args = cl.get_arguments()
        if "--dial" in args and args.index("--dial") + 1 < len(args):
            # from a tel: link — fill the number in, never dial without a click
            num = re.sub(r"[^+\d*#]", "", args[args.index("--dial") + 1].replace("tel:", "").replace("%23", "#"))
            self.entry.set_text(num[:30]); self.lb.select_row(self.lb.get_row_at_index(1))
        if not background: self.show_window()
        return 0

    def setup(self):
        self.hold()
        p = Gtk.CssProvider(); p.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for name, cb in [("answer", lambda *_: self.phone("answer")), ("hangup", lambda *_: self.phone("hangup")),
                         ("show", lambda *_: self.show_window()), ("quit", lambda *_: self.really_quit())]:
            a = Gio.SimpleAction.new(name, None); a.connect("activate", cb); self.add_action(a)
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.find_device()
        self.build()
        try: self.tray = subprocess.Popen(["/usr/bin/python3", f"{HERE}/tray.py"])
        except Exception: pass
        self.loading = True; self.last_load = time.time()
        bg(self.load_contacts, lambda _: (setattr(self, "loading", False), self.refresh_lists()))
        threading.Thread(target=self.poll_loop, daemon=True).start()
        GLib.timeout_add_seconds(5, self.refresh_links)

    def really_quit(self):
        if self.tray: self.tray.terminate()
        self.quit()

    def show_window(self):
        self.win.present(); self.refresh_links()

    # ---------- GSConnect
    def find_device(self):
        try:
            ids = Gio.Settings.new(GS_BUS).get_strv("devices")
            if ids:
                self.dev_path = f"{GS_PATH}/Device/{ids[0]}"
                self.dev_settings = Gio.Settings.new_with_path(
                    GS_BUS + ".Device", f"/org/gnome/shell/extensions/gsconnect/device/{ids[0]}/")
        except Exception as e:
            print("gsconnect:", e)

    def gs_prop(self, name):
        try:
            v = self.bus.call_sync(GS_BUS, self.dev_path, "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", (GS_BUS + ".Device", name)), None, 0, 1500, None)
            return v.unpack()[0]
        except Exception: return None

    def gs_action(self, name):
        try:
            self.bus.call_sync(GS_BUS, self.dev_path, "org.gtk.Actions", "Activate",
                GLib.Variant("(sava{sv})", (name, [], {})), None, 0, 3000, None)
        except Exception as e: self.toast(f"GSConnect: {e.message if hasattr(e,'message') else e}")

    def plugins_enabled(self, plugins):
        if not self.dev_settings: return False
        off = self.dev_settings.get_strv("disabled-plugins")
        return not any(p in off for p in plugins)

    def set_plugins(self, plugins, on):
        if not self.dev_settings: return
        off = set(self.dev_settings.get_strv("disabled-plugins"))
        off = off - set(plugins) if on else off | set(plugins)
        self.dev_settings.set_strv("disabled-plugins", sorted(off))

    # ---------- phone script
    def phone(self, *args):
        def done(res):
            rc, out = res
            self.toast(out.splitlines()[-1] if out else ("ok" if rc == 0 else "failed"))
            self.wake.set(); GLib.timeout_add(1200, lambda: self.wake.set() and False)
        bg(lambda: run([PHONE, *args], 15), done)

    def call(self, number):
        if self.state in ("ringing", "active"): self.toast("Already on a call"); return
        if time.time() - self.last_call < 4: return  # double-click guard
        self.last_call = time.time()
        sim = self.conf.get("sim", 0)
        self.phone("call", *(["--sim", str(sim)] if sim in (1, 2) else []), number)

    def find_phone(self):
        # HyperOS only lets the loud full-screen alarm start when the screen is on,
        # otherwise it degrades to a single notification sound. Wake the screen first.
        if time.time() - self.last_ring < 15: self.toast("Already ringing — dismiss it on the phone"); return
        self.last_ring = time.time()
        bg(lambda: adb_shell("input keyevent KEYCODE_WAKEUP", 5),
           lambda _: self.ring_once())

    def ring_once(self):
        self.toast("Ringing your phone…")
        def fire():
            self.gs_action("ring")
            return False
        GLib.timeout_add(700, fire)

    def toast(self, text):
        if self.win: self.overlay.add_toast(Adw.Toast.new(text[:120]))

    # ---------- data from phone
    def load_contacts(self):
        rc, out = adb_shell("content query --uri content://com.android.contacts/data/phones --projection display_name:data1", 20)
        seen, res = set(), []
        for l in out.splitlines():
            m = re.search(r"display_name=(.*), data1=(.*)$", l)
            if m:
                n, num = m.group(1).strip(), re.sub(r"[\s\-()]", "", m.group(2))
                if (n, num) not in seen: seen.add((n, num)); res.append((n, num))
        self.contacts = sorted(res, key=lambda x: x[0].lower())
        rc, out = adb_shell("content query --uri content://call_log/calls --projection number:name:type:date --sort 'date DESC' | head -25", 20)
        rc2, o2 = adb_shell("dumpsys isub | grep -oE 'simSlotIndex=[01]|displayName=[^ ,]+' | head -8", 10)
        names = {}; cur = None
        for tok in o2.split():
            k, _, v = tok.partition("=")
            if k == "simSlotIndex": cur = int(v)
            elif k == "displayName" and cur is not None: names.setdefault(cur, v); cur = None
            if k == "displayName" and cur is None: pending = v
        # displayName may come before or after simSlotIndex depending on build
        if len(names) < 2:
            toks = [t.partition("=") for t in o2.split()]; names = {}
            for i, (k, _, v) in enumerate(toks):
                if k == "displayName":
                    for k2, _, v2 in toks[i+1:i+2] + toks[max(0, i-1):i]:
                        if k2 == "simSlotIndex": names.setdefault(int(v2), v); break
        self.sims = names
        self.recents = []
        for l in out.splitlines():
            m = re.search(r"number=(.*), name=(.*), type=(\d+), date=(\d+)", l)
            if m: self.recents.append((m.group(1), "" if m.group(2) == "NULL" else m.group(2), int(m.group(3)), int(m.group(4))))
        return True

    def name_for(self, number):
        tail = re.sub(r"\D", "", number)[-9:]
        if tail:
            for n, num in self.contacts:
                if re.sub(r"\D", "", num).endswith(tail): return n
        return ""

    def poll_loop(self):
        fails = 0; last_bat = 0
        while True:
            if not self.conf.get("call_control", True):
                GLib.idle_add(self.on_poll, False, "unknown", "", None); time.sleep(3); continue
            want_bat = time.time() - last_bat > 120   # battery changes slowly; don't ask every time
            rc, out = adb_shell("dumpsys telephony.registry | grep -E 'mCallState|mCallIncomingNumber'"
                                + ("; dumpsys battery | grep -m1 level" if want_bat else ""), 6)
            states = re.findall(r"mCallState=(\d)", out)  # one per SIM
            if rc == 0 and states:
                fails = 0
                if want_bat: last_bat = time.time()
                st = {0: "idle", 1: "ringing", 2: "active"}.get(max(int(x) for x in states), "unknown")
                nums = [n for n in re.findall(r"mCallIncomingNumber=(\S*)", out) if n]; bat = re.search(r"level: (\d+)", out)
                GLib.idle_add(self.on_poll, True, st, nums[0] if nums else "", bat.group(1) if bat else None)
                self.wake.wait(1.0 if st != "idle" else 3.0); self.wake.clear()
            else:
                fails += 1
                GLib.idle_add(self.on_poll, False, "unknown", "", None)
                if fails % 8 == 1: run([PHONE, "connect"], 8)
                time.sleep(4 if fails < 8 else 15)   # back off while the phone is away

    # One Bluetooth adapter can carry only one voice link. If a Bluetooth headset on the
    # laptop is in its "headset" (mic) mode, the phone's voice link fails. So for the
    # duration of a call: headset -> high-quality playback mode, mic -> a non-Bluetooth mic.
    def prep_call_audio(self):
        mac = env().get("PHONE_BT_MAC", "").replace(":", "_")
        try: cards = json.loads(run(["pactl", "-f", "json", "list", "cards"], 5)[1])
        except Exception as e: log(f"prep: cannot list cards: {e}"); return
        for c in cards:
            name = c.get("name", ""); prof = c.get("active_profile", "")
            if name.startswith("bluez_card.") and mac not in name and prof.startswith("headset-head-unit"):
                targets = [p for p in c.get("profiles", {}) if p.startswith("a2dp-sink")]
                if targets:
                    rc, out = run(["pactl", "set-card-profile", name, "a2dp-sink" if "a2dp-sink" in targets else targets[0]], 5)
                    log(f"prep: {name} {prof} -> a2dp-sink rc={rc} {out}")
        # The headset is deliberately left in music mode afterwards: putting it back would
        # save "headset" as its default again and break the next call the same way.

    def on_poll(self, ok, st, num, bat):
        prev = self.state; self.adb_ok = ok; self.state = st
        busy, was = st in ("ringing", "active"), prev in ("ringing", "active")
        if st != prev: log(f"call state {prev} -> {st}")
        if busy and not was: self.prep_left = 3
        # check at call start and a couple more times in case something flips the headset back,
        # but never more than 3 times per call (no tug-of-war)
        if busy and self.prep_left > 0 and time.time() - self.last_prep > 2:
            self.prep_left -= 1; self.last_prep = time.time(); bg(self.prep_call_audio)
        # contacts / recent calls: load when the link comes up, refresh after each call
        stale = (ok and not self.contacts and time.time() - self.last_load > 60) or (was and st == "idle")
        if stale and not self.loading:
            self.loading = True; self.last_load = time.time()
            bg(self.load_contacts, lambda _: (setattr(self, "loading", False), self.refresh_lists()))
        if bat: self.row_batt.set_subtitle(f"{bat}%")
        self.set_dot(self.row_adb, ok, "Ready" if ok else ("Off" if not self.conf.get("call_control", True) else "Not reachable — plug in USB and run: phone setup"))
        label = {"idle": "No call", "ringing": "Ringing…", "active": "On a call", "unknown": "—"}[st]
        if st == "ringing":
            who = self.name_for(num) or num or "Unknown caller"; self.caller = who
            label = f"Incoming call: {who}"
            if prev != "ringing":
                n = Gio.Notification.new("Incoming call"); n.set_body(who)
                n.set_priority(Gio.NotificationPriority.URGENT)
                n.add_button("Answer", "app.answer"); n.add_button("Decline", "app.hangup")
                self.send_notification("call", n)
        elif prev == "ringing": self.withdraw_notification("call")
        self.row_call.set_subtitle(label); self.call_status.set_label(label)
        self.banner.set_title(label); self.banner.set_revealed(st in ("ringing", "active"))
        self.banner.set_button_label("Answer" if st == "ringing" else "Hang up")
        self.btn_answer.set_visible(st == "ringing")
        self.btn_call.set_visible(st == "idle" or st == "unknown")
        self.btn_hang.set_visible(st in ("ringing", "active"))
        return False

    def refresh_links(self):
        def work():
            mac = env().get("PHONE_BT_MAC", "")
            bt = "Connected: yes" in run(["bluetoothctl", "info", mac], 4)[1] if mac else False
            return bt, bool(self.gs_prop("Connected")) if self.dev_path else False, self.gs_prop("Name") if self.dev_path else None
        def done(r):
            bt, gs, name = r
            self.set_dot(self.row_bt, bt, "Connected — calls play through this laptop" if bt else "Disconnected")
            self.set_dot(self.row_gs, gs, "Connected" if gs else "Phone not found on this Wi-Fi")
            if name: self.row_phone.set_title(name)
            self._quiet = True; self.sw_audio.set_active(bt); self._quiet = False
        bg(work, done)
        return True

    def set_dot(self, row, on, text):
        row.set_subtitle(text)
        row.dot.set_css_classes(["dot-on" if on else "dot-off"])

    # ---------- UI
    def build(self):
        self._quiet = False
        self.win = Adw.ApplicationWindow(application=self, title="Deskbond Phone", default_width=880, default_height=640)
        self.win.set_hide_on_close(True)
        self.overlay = Adw.ToastOverlay()
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        pages = [("overview", "Overview", "phone-symbolic", self.page_overview()),
                 ("calls", "Calls", "call-start-symbolic", self.page_calls()),
                 ("messages", "Messages", "mail-unread-symbolic", self.page_messages()),
                 ("features", "Features", "emblem-system-symbolic", self.page_features())]
        lb = self.lb = Gtk.ListBox(css_classes=["navigation-sidebar"])
        for key, title, icon, widget in pages:
            self.stack.add_named(widget, key)
            b = Gtk.Box(spacing=12, css_classes=["sidebar-row"])
            b.append(Gtk.Image.new_from_icon_name(icon)); b.append(Gtk.Label(label=title, xalign=0))
            r = Gtk.ListBoxRow(child=b); r.key = key; lb.append(r)
        lb.connect("row-selected", lambda _, r: r and self.stack.set_visible_child_name(r.key))
        lb.select_row(lb.get_row_at_index(0))

        side = Adw.ToolbarView(); side.add_top_bar(Adw.HeaderBar(title_widget=Gtk.Label(label="Deskbond Phone", css_classes=["heading"])))
        side.set_content(lb)
        self.banner = Adw.Banner(); self.banner.connect("button-clicked",
            lambda *_: self.phone("answer" if self.state == "ringing" else "hangup"))
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); body.append(self.banner); body.append(self.stack)
        self.stack.set_vexpand(True)
        content = Adw.ToolbarView(); content.add_top_bar(Adw.HeaderBar(show_title=False)); content.set_content(body)
        split = Adw.NavigationSplitView(min_sidebar_width=200, max_sidebar_width=220)
        split.set_sidebar(Adw.NavigationPage(child=side, title="Deskbond Phone"))
        split.set_content(Adw.NavigationPage(child=content, title="Phone"))
        self.overlay.set_child(split); self.win.set_content(self.overlay)

    def status_row(self, title, icon):
        r = Adw.ActionRow(title=title, subtitle="…")
        r.add_prefix(Gtk.Image.new_from_icon_name(icon))
        r.dot = Gtk.Label(label="●", css_classes=["dot-off"]); r.add_suffix(r.dot)
        return r

    def page_overview(self):
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="Phone")
        self.row_phone = Adw.ActionRow(title="Phone", subtitle=""); self.row_phone.add_prefix(Gtk.Image.new_from_icon_name("phone-symbolic"))
        self.row_batt = Adw.ActionRow(title="Battery", subtitle="…"); self.row_batt.add_prefix(Gtk.Image.new_from_icon_name("battery-good-symbolic"))
        self.row_call = Adw.ActionRow(title="Call", subtitle="…"); self.row_call.add_prefix(Gtk.Image.new_from_icon_name("call-start-symbolic"))
        for r in (self.row_phone, self.row_batt, self.row_call): g.add(r)
        page.add(g)
        g = Adw.PreferencesGroup(title="Connections")
        self.row_gs = self.status_row("Messages and notifications (Wi-Fi)", "network-wireless-symbolic")
        self.row_bt = self.status_row("Call audio (Bluetooth)", "bluetooth-active-symbolic")
        self.row_adb = self.status_row("Call control", "input-dialpad-symbolic")
        for r in (self.row_gs, self.row_bt, self.row_adb): g.add(r)
        page.add(g)
        g = Adw.PreferencesGroup()
        ring = Adw.ActionRow(title="Find my phone", subtitle="Make the phone ring loudly", activatable=True)
        ring.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic")); ring.connect("activated", lambda *_: self.find_phone())
        g.add(ring); page.add(g)
        return page

    def page_features(self):
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="Messages and sharing", description="Turn off anything you don't want on this laptop.")
        for key, title, sub, plugins in FEATURES:
            sw = Adw.SwitchRow(title=title, subtitle=sub, active=self.plugins_enabled(plugins))
            sw.set_sensitive(self.dev_settings is not None)
            sw.connect("notify::active", lambda s, _, p=plugins: self.set_plugins(p, s.get_active()))
            g.add(sw)
        page.add(g)
        g = Adw.PreferencesGroup(title="Calls")
        self.sw_audio = Adw.SwitchRow(title="Call audio on this laptop", subtitle="Use the laptop's mic and speakers for phone calls (Bluetooth)")
        self.sw_audio.connect("notify::active", self.on_audio)
        self.sw_ctl = Adw.SwitchRow(title="Call control", subtitle="Dial, answer and hang up from this laptop", active=self.conf.get("call_control", True))
        self.sw_ctl.connect("notify::active", self.on_ctl)
        g.add(self.sw_audio); g.add(self.sw_ctl); page.add(g)
        g = Adw.PreferencesGroup(title="General")
        sw = Adw.SwitchRow(title="Start at login", subtitle="Keep Deskbond Phone running in the background", active=os.path.exists(AUTOSTART))
        sw.connect("notify::active", self.on_autostart); g.add(sw); page.add(g)
        return page

    def on_audio(self, sw, _):
        if self._quiet: return
        mac = env().get("PHONE_BT_MAC", "")
        if not mac: self.toast("Phone is not paired over Bluetooth"); return
        on = sw.get_active()
        bg(lambda: run(["bluetoothctl", "connect" if on else "disconnect", mac], 15),
           lambda r: (self.toast("Call audio on" if on and r[0] == 0 else "Call audio off" if not on else "Bluetooth connect failed — is the phone nearby?"), self.refresh_links()))

    def on_ctl(self, sw, _):
        self.conf["call_control"] = sw.get_active(); save_conf(self.conf)
        self.phone("connect" if sw.get_active() else "disconnect")

    def on_autostart(self, sw, _):
        if sw.get_active():
            os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
            open(AUTOSTART, "w").write(f"[Desktop Entry]\nType=Application\nName=Deskbond Phone\nExec=/usr/bin/python3 {HERE}/phone_link.py --background\nIcon=phone-symbolic\nX-GNOME-Autostart-enabled=true\n")
        elif os.path.exists(AUTOSTART): os.remove(AUTOSTART)

    def page_calls(self):
        box = Gtk.Box(spacing=24, margin_top=18, margin_bottom=18, margin_start=24, margin_end=24, homogeneous=True)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER)
        self.entry = Gtk.Entry(placeholder_text="Name or number", xalign=0.5, css_classes=["number"], width_chars=14)
        self.entry.connect("changed", lambda *_: self.refresh_lists()); self.entry.connect("activate", lambda *_: self.dial())
        left.append(self.entry)
        self.call_status = Gtk.Label(label="—", css_classes=["dim-label"]); left.append(self.call_status)
        self.simbox = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER); self.simbtns = {}
        first = None
        for val, label in [(1, "SIM 1"), (2, "SIM 2"), (0, "Ask on phone")]:
            tb = Gtk.ToggleButton(label=label, active=self.conf.get("sim", 0) == val)
            if first: tb.set_group(first)
            else: first = tb
            tb.connect("toggled", self.on_sim, val); self.simbox.append(tb); self.simbtns[val] = tb
        left.append(self.simbox)
        grid = Gtk.Grid(row_spacing=10, column_spacing=14, halign=Gtk.Align.CENTER)
        for i, k in enumerate("123456789*0#"):
            b = Gtk.Button(label=k, css_classes=["dial"]); b.connect("clicked", self.on_key, k); grid.attach(b, i % 3, i // 3, 1, 1)
        left.append(grid)
        row = Gtk.Box(spacing=18, halign=Gtk.Align.CENTER, margin_top=6)
        self.btn_call = Gtk.Button(icon_name="call-start-symbolic", css_classes=["callbtn", "green"], tooltip_text="Call")
        self.btn_call.connect("clicked", lambda *_: self.dial())
        self.btn_answer = Gtk.Button(icon_name="call-start-symbolic", css_classes=["callbtn", "green"], tooltip_text="Answer", visible=False)
        self.btn_answer.connect("clicked", lambda *_: self.phone("answer"))
        self.btn_hang = Gtk.Button(icon_name="call-stop-symbolic", css_classes=["callbtn", "red"], tooltip_text="Hang up", visible=False)
        self.btn_hang.connect("clicked", lambda *_: self.phone("hangup"))
        back = Gtk.Button(icon_name="edit-clear-symbolic", css_classes=["callbtn", "flat"], tooltip_text="Delete")
        back.connect("clicked", lambda *_: self.entry.set_text(self.entry.get_text()[:-1]))
        for b in (self.btn_answer, self.btn_call, self.btn_hang, back): row.append(b)
        left.append(row); box.append(left)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.list_title = Gtk.Label(label="Recent", xalign=0, css_classes=["heading"]); right.append(self.list_title)
        self.listbox = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.connect("row-activated", lambda _, r: self.entry.set_text(r.number))
        sc = Gtk.ScrolledWindow(vexpand=True, child=self.listbox, hscrollbar_policy=Gtk.PolicyType.NEVER); right.append(sc)
        box.append(right)
        self.recents = []
        return box

    def on_sim(self, tb, val):
        if tb.get_active(): self.conf["sim"] = val; save_conf(self.conf)

    def on_key(self, _, k):
        self.entry.set_text(self.entry.get_text() + k); self.entry.set_position(-1)

    def dial(self):
        t = self.entry.get_text().strip()
        if not t: return
        if not re.fullmatch(r"[+\d\s\-()*#]+", t):
            hits = [c for c in self.contacts if t.lower() in c[0].lower()]
            if len(hits) != 1: self.toast("Pick a contact from the list"); return
            t = hits[0][1]
        self.call(t)

    def refresh_lists(self):
        for slot, name in getattr(self, "sims", {}).items():
            if slot + 1 in self.simbtns: self.simbtns[slot + 1].set_label(name)
        while (r := self.listbox.get_row_at_index(0)): self.listbox.remove(r)
        q = self.entry.get_text().strip().lower()
        rows = []
        if q:
            self.list_title.set_label("Contacts")
            qd = re.sub(r"\D", "", q)
            for n, num in self.contacts:
                if q in n.lower() or (qd and qd in re.sub(r"\D", "", num)): rows.append((n, num, "avatar-default-symbolic"))
                if len(rows) >= 40: break
        else:
            self.list_title.set_label("Recent")
            icons = {1: "call-incoming-symbolic", 2: "call-outgoing-symbolic", 3: "call-missed-symbolic"}
            for num, name, typ, date in getattr(self, "recents", []):
                when = time.strftime("%d %b %H:%M", time.localtime(date / 1000))
                rows.append((name or self.name_for(num) or num, f"{num} · {when}", icons.get(typ, "call-start-symbolic"), num))
        for item in rows:
            r = Adw.ActionRow(title=GLib.markup_escape_text(item[0]), subtitle=GLib.markup_escape_text(item[1]), activatable=True)
            r.add_prefix(Gtk.Image.new_from_icon_name(item[2])); r.number = item[3] if len(item) > 3 else item[1]
            b = Gtk.Button(icon_name="call-start-symbolic", css_classes=["flat", "circular"], valign=Gtk.Align.CENTER)
            b.connect("clicked", lambda _, n=r.number: self.call(n)); r.add_suffix(b)
            self.listbox.append(r)
        return False

    def page_messages(self):
        sp = Adw.StatusPage(icon_name="mail-unread-symbolic", title="Messages",
                            description="Read and send your phone's SMS from this laptop.")
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, halign=Gtk.Align.CENTER)
        o = Gtk.Button(label="Open Messages", css_classes=["pill", "suggested-action"]); o.connect("clicked", lambda *_: self.gs_action("sms"))
        b.append(o); sp.set_child(b)
        return sp

if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
