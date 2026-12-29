#!/usr/bin/python3
"""The Deskflow watchdog alone, with a made-up /proc/net/tcp and no real restart. Run: watchdog_test.py"""
import os, sys, tempfile, types
W = tempfile.mkdtemp(prefix="watchdog-"); os.makedirs(f"{W}/net"); os.environ["EXTRAS_PROC"] = W
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
sys.argv = ["extras.py"]; path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub/extras.py")
x = types.ModuleType("extras"); x.__file__ = path; exec(compile(open(path).read(), path, "exec"), x.__dict__)
def tcp(*rows): open(f"{W}/net/tcp", "w").write("  sl  local rem st q\n" + "".join(f"   0: {r}\n" for r in rows))
STUCK = "00000000:60E0 00000000:0000 0A 00000000:00000004"; FINE = "00000000:60E0 00000000:0000 0A 00000000:00000000"
OTHER = "00000000:1F90 00000000:0000 0A 00000000:00000009"; LIVE = "BA12A8C0:60E0 7E12A8C0:CEEC 01 00000000:00000200"
runs, notes = [], []; x.subprocess = types.SimpleNamespace(Popen=lambda c, **k: runs.append(c), DEVNULL=-3)
new = lambda: x.DeskflowWatchdog(lambda *a: notes.append(a))
w = new(); tcp(FINE, OTHER, LIVE); assert not any(w.check(True, t) for t in range(0, 200, 5)), "healthy: left alone"
tcp(); assert not any(w.check(True, t) for t in range(0, 200, 5)), "Deskflow closed on purpose: left closed"
tcp(STUCK); assert [t for t in range(0, 300, 5) if w.check(True, t)] == [30, 150, 270], "stuck: restarted after 30 s, then at most every 2 min"
assert len(runs) == len(notes) == 3
w = new(); hits = []
for t in range(0, 200, 5):
    tcp(FINE if t % 25 == 0 else STUCK); hits.append(w.check(True, t))
assert not any(hits), "short waits don't add up"
tcp(STUCK); assert not any(new().check(False, t) for t in range(0, 200, 5)), "switched off: does nothing"
print("watchdog: all pass")
