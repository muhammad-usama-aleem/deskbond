#!/usr/bin/python3
"""The music effects' ears (music.py), on made-up sound: silence, tones, a kick drum, quiet and loud. Run: music_test.py"""
import math, os, random, sys, time
from array import array
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hub")); sys.dont_write_bytecode = True
import music
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  music: {name}" + (f"   [{detail}]" if not good else ""))
RATE, N = music.RATE, music.CHUNK // 2
def chunks(seconds, f):
    """f(t) -> sample (-1..1); yields s16le chunks of 40 ms."""
    t0 = 0
    for c in range(int(seconds * RATE / N)):
        a = array("h", (max(-32767, min(32767, int(f((t0 + i) / RATE) * 32767))) for i in range(N)))
        t0 += N
        yield a.tobytes()
def run(seconds, f, analyser=None):
    an = analyser or music.Analyser()
    return [an.feed(c) for c in chunks(seconds, f)]
def last(out, k=10): return [sum(x[i] for x in out[-k:]) / k for i in range(4)]

out = run(2, lambda t: 0.0)
check("silence: nothing moves, no beats", all(x == (0.0, 0.0, 0.0, 0.0) for x in out))
out = run(2, lambda t: (random.random() - 0.5) * 0.002)
check("the noise floor (hiss) counts as quiet", all(x[:3] == (0.0, 0.0, 0.0) for x in out), last(out))
b, m, tr, _ = last(run(3, lambda t: 0.5 * math.sin(2 * math.pi * 60 * t)))
check("a 60 Hz note: bass full, treble nearly none", b > 0.9 and tr < 0.2, (b, m, tr))
b, m, tr, _ = last(run(3, lambda t: 0.5 * math.sin(2 * math.pi * 3500 * t)))
check("a 3.5 kHz note: treble full, bass nearly none", tr > 0.9 and b < 0.2, (b, m, tr))
b, m, tr, _ = last(run(3, lambda t: 0.5 * math.sin(2 * math.pi * 700 * t)))
check("a 700 Hz note: the mids lead", m > 0.6 and m > b and m > tr, (b, m, tr))
def kick(t, loud=0.8):
    p = t % 0.5
    return loud * math.exp(-p * 25) * math.sin(2 * math.pi * 55 * p) + 0.02 * math.sin(2 * math.pi * 3000 * t)
out = run(10, kick)
beats = sum(1 for prev, cur in zip(out, out[1:]) if cur[3] == 1.0 and prev[3] < 1.0)
check("a kick drum twice a second: about 2 beats a second", 16 <= beats <= 21, beats)
quiet = run(10, lambda t: kick(t, 0.05))
qbeats = sum(1 for prev, cur in zip(quiet, quiet[1:]) if cur[3] == 1.0 and prev[3] < 1.0)
loud_peak, quiet_peak = max(x[0] for x in out[50:]), max(x[0] for x in quiet[50:])
check("quiet music moves as much as loud (automatic gain)", abs(loud_peak - quiet_peak) < 0.15 and 16 <= qbeats <= 21, (loud_peak, quiet_peak, qbeats))
out = run(4, lambda t: 0.3 * math.sin(2 * math.pi * 60 * t))
check("a steady drone gives no beats after the first second", sum(1 for x in out[30:] if x[3] == 1.0) == 0, sum(1 for x in out[30:] if x[3] == 1.0))
out = run(4, lambda t: 0.3 * math.sin(2 * math.pi * 60 * t) * (1 if (t % 1) < 0.5 else 0.2))
check("…but a drone pulsing once a second gives about one beat a second", 2 <= sum(1 for x in out[30:] if x[3] == 1.0) <= 4, sum(1 for x in out[30:] if x[3] == 1.0))
an = music.Analyser()
check("an empty or odd-sized chunk: no crash", an.feed(b"") == (0.0, 0.0, 0.0, 0.0) and len(an.feed(b"\x01\x02\x03")) == 4)
check("random bytes: values stay within 0..1", all(all(0 <= v <= 1 for v in an.feed(os.urandom(1280))) for _ in range(50)))
an2 = music.Analyser(); list(an2.feed(c) for c in chunks(2, kick)); out = run(3, lambda t: 0.0, an2)
check("music stops: the beat's flash dies away", out[-1][3] < 0.01 and out[-1][:3] == (0.0, 0.0, 0.0), out[-1])
data = list(chunks(10, kick)); an3 = music.Analyser(); t = time.process_time()
for c in data: an3.feed(c)
used = (time.process_time() - t) / 10 * 100
print(f"note  music: analysing costs {used:.2f}% of one core")
check("analysing costs well under 2% of a core", used < 2, f"{used:.2f}%")
print(f"music: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
