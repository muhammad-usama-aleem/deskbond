#!/usr/bin/python3
"""The phone (phone.py) against a stand-in GSConnect on a private message bus: battery, connected or not, ring,
clipboard, files, the mirror, and GSConnect missing or gone. Run: phone_test.py"""
import json, os, shutil, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); W = tempfile.mkdtemp(prefix="phone-")
out = subprocess.run(["dbus-daemon", "--session", "--fork", "--print-address=1", "--print-pid=1"], capture_output=True, text=True)
ADDRESS, PID = out.stdout.split()[:2]
os.environ.update(DBUS_SESSION_BUS_ADDRESS=ADDRESS, HOME=f"{W}/home", XDG_STATE_HOME=f"{W}/state", EXTRAS_PHONE_MIRROR=f"{W}/mirror")
os.environ.pop("DISPLAY", None)
open(f"{W}/mirror", "w").write(f"#!/bin/sh\ntouch {W}/mirrored\n"); os.chmod(f"{W}/mirror", 0o755)
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hub")); sys.dont_write_bytecode = True
import gi; gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib
import phone
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  phone: {name}" + (f"   [{detail}]" if not good else ""))
def spin(s): loop = GLib.MainLoop(); GLib.timeout_add(int(s * 1000), loop.quit); loop.run()
def until(f, s=4):
    end = time.time() + s
    while time.time() < end:
        if f(): return True
        spin(0.05)
    return False
said, changes = [], []
conn = Gio.bus_get_sync(Gio.BusType.SESSION)
p = phone.Phone(conn, said.append, lambda: changes.append(1))
fake = None
try:
    p.start(); spin(0.5)
    check("GSConnect not running: the tab says so, and nothing starts it", p.report()["problem"] == "no-gsconnect" and not p.running, p.report())
    check("…and a button press says why it can't", p.ring() == "GSConnect isn't running")
    fake = subprocess.Popen(["/usr/bin/python3", "-I", "-u", f"{HERE}/fake_gsconnect.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    lines = []
    import threading
    threading.Thread(target=lambda: [lines.append(l.strip()) for l in fake.stdout], daemon=True).start()
    def tell(cmd):
        n = len(lines); fake.stdin.write(cmd + "\n"); fake.stdin.flush(); until(lambda: len(lines) > n and lines[-1].startswith("DONE"), 3); spin(0.4)
    def activated(): return [l for l in lines if l.startswith("ACTIVATE")]
    check("GSConnect starts: the phone is found, connected, with its battery",
          until(lambda: p.report() == {"name": "Test Phone 12", "connected": True, "battery": 76, "charging": False, "problem": ""}), p.report())
    check("…and whoever shows it is told", changes)
    check("Ring: GSConnect is asked to ring it", p.ring() == "" and until(lambda: "ACTIVATE ring" in activated()), activated())
    check("Send clipboard: only when asked", p.send_clipboard() == "" and until(lambda: "ACTIVATE clipboardPush" in activated()), activated())
    os.makedirs(f"{W}/files/folder"); [open(f"{W}/files/f{i}.txt", "w").write("x") for i in range(25)]
    sent = p.send_files([f"{W}/files/f0.txt", f"{W}/files/f1.txt", f"{W}/files/folder", f"{W}/missing.txt"])
    check("two files and a folder dropped: the files go, the folder is left out (and a missing file)",
          sent == (2, 1, 0, "") and until(lambda: sum(1 for a in activated() if a.startswith("ACTIVATE shareFile")) == 2), (sent, activated()[-2:]))
    check("…each as a file:// address, not opened on the phone", any(f"('file://{W}/files/f0.txt', False)" in a for a in activated()), activated()[-2:])
    sent = p.send_files([f"{W}/files/f{i}.txt" for i in range(25)])
    check(f"25 files: {phone.MAX_FILES} go, 5 are left out", sent == (20, 0, 5, "") and until(lambda: sum(1 for a in activated() if "shareFile" in a) == 22), sent)
    tell("battery 40 true")
    check("the battery changes: it's shown, charging", until(lambda: p.report()["battery"] == 40 and p.report()["charging"]), p.report())
    tell("name Test Phone")
    check("renamed in GSConnect: the new name shows", until(lambda: p.report()["name"] == "Test Phone"), p.report())
    tell("connected false")
    check("out of reach: the tab says so, its battery isn't shown", until(lambda: p.report()["problem"] == "away" and p.report()["battery"] is None), p.report())
    n = len(activated())
    check("…and buttons say why instead of asking", "out of reach" in p.ring() and "out of reach" in p.send_clipboard()
          and p.send_files([f"{W}/files/f0.txt"])[3] != "" and (spin(0.5) or len(activated()) == n))
    tell("connected true")
    check("back in reach: connected, battery read again", until(lambda: p.report()["connected"] and p.report()["battery"] == 40), p.report())
    check("the phone mirror opens (our own launcher)", p.mirror() == "" and until(lambda: os.path.exists(f"{W}/mirrored")))
    os.environ["EXTRAS_PHONE_MIRROR"] = ""; phone.MIRROR[0] = f"{W}/nothing-here"
    check("…and if the launcher is gone, it says so", "couldn't start" in p.mirror())
    tell("unpair")
    check("unpaired in GSConnect: 'no phone paired'", until(lambda: p.report()["problem"] == "no-phone"), p.report())
    fake.stdin.close(); fake.wait(5); fake = None
    check("GSConnect stops: back to 'not running', nothing left over", until(lambda: p.report()["problem"] == "no-gsconnect" and not p.devices), p.report())
    check("a battery state of the wrong shape: none shown, no crash",
          phone.Phone.battery_of(None) is None and phone.Phone.battery_of((True, "x", 150, 0)) is None and phone.Phone.battery_of((1, 2)) is None
          and phone.Phone.battery_of((True, "x", 55, 0)) == (55, True))
    p.stop(); p.stop()
    check("stop twice: fine", not p.subs and not p.watch)
    p2 = phone.Phone(None, said.append, lambda: None); p2.start()
    check("no message bus at all: no crash, not running", p2.report()["problem"] == "no-gsconnect")
finally:
    if fake is not None:
        fake.kill()
    subprocess.run(["kill", PID])
    shutil.rmtree(W, ignore_errors=True)
print(f"phone: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
