#!/usr/bin/python3
"""A stand-in recorder for the music effects: a kick drum twice a second (55 Hz), as 16 kHz mono s16le on stdout."""
import array, math, sys, time
t = 0
while True:
    a = array.array("h", (int(12000 * math.exp(-((t + i) % 8000) / 400) * math.sin(2 * math.pi * 55 * (t + i) / 16000)) for i in range(640)))
    t += 640
    try:
        sys.stdout.buffer.write(a.tobytes()); sys.stdout.flush()
    except BrokenPipeError:
        break
    time.sleep(0.04)
