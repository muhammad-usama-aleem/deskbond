"""music.py - the beat, and the bass, mids and treble, of what is playing: for the keyboard's music effects (pulse
and spectrum, lights.py). Plain Python on 16-bit mono sound at 16 kHz in 40 ms chunks (lightshub.py records it).
The sound is only ever looked at here, in memory: never kept or sent anywhere."""
import math
import sys
from array import array
from collections import deque

RATE = 16000  # (at 8 kHz, a filter at 2 kHz sits too near the top to separate treble)
CHUNK = 1280  # bytes: 40 ms of 16 kHz 16-bit mono
BASS_HZ, TREBLE_HZ = 200, 2000
SILENCE = 60.0  # RMS (of 32767) below which it counts as quiet: nothing dances to the noise floor
FADE = 0.995  # each band's loudest level so far fades this much a chunk (half in about 5 s): automatic gain
WEIGHT = (1.0, 1.6, 3.0)  # music has less mids, and much less treble, than bass: evened out before comparing
BEAT = 1.4  # bass this many times its last second's average is a beat
BEAT_GAP = 6  # chunks (a quarter second) at least between beats
RISE = 1.2  # and louder than the chunk before it
BEAT_FALL = 0.85  # what is left of a beat's flash after each chunk


class Analyser:
    def __init__(self, rate=RATE):
        self.a_low = 1 - math.exp(-2 * math.pi * BASS_HZ / rate)
        self.a_high = 1 - math.exp(-2 * math.pi * TREBLE_HZ / rate)
        self.f = [0.0] * 5  # the filters' last values (two stages each: steeper, so the bands stay apart)
        self.top = SILENCE  # the loudest band's (evened-out) level so far, fading: one gain for all three
        self.history = deque(maxlen=max(1, rate // (CHUNK // 2)))  # about a second of bass energy
        self.beat = 0.0
        self.since_beat = BEAT_GAP

    def feed(self, data):
        """One chunk of s16le sound -> (bass, mids, treble, beat), each 0-1."""
        samples = array("h")
        samples.frombytes(bytes(data[:len(data) // 2 * 2]))
        if sys.byteorder == "big":
            samples.byteswap()
        n = len(samples)
        self.beat *= BEAT_FALL
        self.since_beat += 1
        if not n:
            return 0.0, 0.0, 0.0, self.beat
        l1, l2, h1, h2, m1 = self.f
        a_low, a_high = self.a_low, self.a_high
        e_bass = e_mids = e_treble = e_all = 0.0
        for s in samples:
            l1 += a_low * (s - l1)
            l2 += a_low * (l1 - l2)  # under 200 Hz
            h1 += a_high * (s - h1)
            hp = s - h1
            h2 += a_high * (hp - h2)
            high = hp - h2  # over 2 kHz
            m1 += a_low * (h1 - m1)
            mid = h1 - m1  # 200 Hz to 2 kHz
            e_bass += l2 * l2
            e_mids += mid * mid
            e_treble += high * high
            e_all += s * s
        self.f = [l1, l2, h1, h2, m1]
        if math.sqrt(e_all / n) < SILENCE:
            self.history.append(e_bass / n)
            return 0.0, 0.0, 0.0, self.beat
        bass = math.sqrt(e_bass / n)
        raw = [math.sqrt(e / n) * w for e, w in zip((e_bass, e_mids, e_treble), WEIGHT)]
        self.top = max(*raw, self.top * FADE, SILENCE)
        levels = [min(1.0, level / self.top) for level in raw]
        average = sum(self.history) / len(self.history) if self.history else 0.0
        rising = not self.history or e_bass / n > RISE * self.history[-1]  # a hit, not a loud stretch going on
        if self.since_beat >= BEAT_GAP and rising and e_bass / n > BEAT * average and bass > SILENCE and average > 0:
            self.beat, self.since_beat = 1.0, 0
        self.history.append(e_bass / n)
        return levels[0], levels[1], levels[2], self.beat
