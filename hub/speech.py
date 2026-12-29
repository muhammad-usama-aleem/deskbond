"""speech - the speech engine behind Deskbond' live captions, on the main laptop's graphics card.

Started by extras.py (the hub) with the Python of ~/.local/share/deskbond/venv, and fed
over stdin with frames: a 4-byte big-endian length, a JSON header, then the header's "bytes"
of payload.
  {"type": "audio", "stream": NAME, "bytes": N} + N bytes of 16 kHz mono s16le audio
  {"type": "config", "stream": NAME, "mode": "english" | "as_spoken"}
  {"type": "reset", "stream": NAME}     forget a stream's audio (its captions were switched off)
  {"type": "quit"}
It answers on stdout with one JSON object per line:
  {"type": "ready", "load_s": 7.1}
  {"type": "caption", "stream": NAME, "kind": "partial" | "final", "text": ..., "lang": "ur",
   "translated": true, "ms": 420}
  {"type": "error", "message": ...}      then it exits: the hub decides whether to try again

Each stream is cut into stretches of speech with Silero VAD. While someone talks, the stretch
so far is transcribed about once a second (a "partial", shown greyed); once they pause, or after
MAX_SEGMENT seconds, it is transcribed carefully once more (a "final"). In "english" mode,
speech in another language is translated to English by Whisper itself. Audio is only held in
memory, never written anywhere, and caption text is never logged.
"""
import json
import os
import re
import struct
import sys
import threading
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves our own folder out
import config  # noqa: E402

HINDI_AS_URDU = config.load()["hindi_as_urdu"]
SR = 16000
MODEL = os.environ.get("EXTRAS_WHISPER_MODEL", "large-v3")
TICK = 0.1  # seconds between looks at the streams when there is nothing to do
MIN_NEW = 0.5  # seconds of new audio before a stream is looked at again
END_SILENCE = 0.7  # seconds of quiet that end a stretch of speech
MAX_SEGMENT = 14.0  # a stretch is cut by then, even without a pause
PARTIAL_EVERY = 1.0  # seconds between partial captions
KEEP_QUIET = 1.0  # seconds of audio kept while nobody talks
PAD = int(0.2 * SR)  # samples kept around speech
LANG_KEEP = 20  # seconds partials (in "as spoken" mode) reuse the last stretch's language
MAX_BUFFER = 30 * SR  # a stream that falls this far behind drops its oldest audio

# Lines Whisper is known to invent on noise or silence: never shown.
ALWAYS_DROP = {
    "thanks for watching", "thank you for watching", "thank you so much for watching",
    "please subscribe", "like and subscribe", "subtitles by the amaraorg community",
    "subtitles by amaraorg", "transcribed by", "translated by",
}
# Real words too, but on quiet or doubtful audio far more likely to be invented.
DROP_WHEN_DOUBTFUL = {"thank you", "thanks", "you", "bye", "bye bye", "so", "okay", "oh", "uh", "um", "hmm"}

out_lock = threading.Lock()


def out(msg):
    with out_lock:
        try:
            sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except (OSError, ValueError):
            os._exit(0)  # the hub is gone


def log(msg):
    try:
        print(f"deskbond speech: {msg}", file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def normalized(text):
    return re.sub(r"[^\w\s]", "", text.lower()).strip()


class Stream:
    def __init__(self, name):
        self.name = name
        self.lock = threading.Lock()
        self.pending = []  # int16 arrays from the reader thread
        self.buf = np.zeros(0, dtype=np.float32)
        self.base = 0  # absolute sample number of buf[0]
        self.looked_at = 0  # absolute sample count at the last look
        self.seg_start = None  # absolute sample where the current stretch of speech starts
        self.last_partial = 0
        self.last_partial_text = ""
        self.mode = "english"
        self.lang = None
        self.lang_until = 0.0

    def take_pending(self):
        with self.lock:
            chunks, self.pending = self.pending, []
        if chunks:
            new = np.concatenate(chunks).astype(np.float32) / 32768.0
            self.buf = np.concatenate([self.buf, new])
        if len(self.buf) > MAX_BUFFER:  # fell behind (the GPU was busy): drop the oldest audio
            drop = len(self.buf) - MAX_BUFFER
            self.buf = self.buf[drop:]
            self.base += drop
            if self.seg_start is not None and self.seg_start < self.base:
                self.seg_start = self.base

    def end(self):
        return self.base + len(self.buf)

    def keep_from(self, sample):
        sample = max(sample, self.base)
        self.buf = self.buf[sample - self.base:]
        self.base = sample

    def reset(self):
        with self.lock:
            self.pending = []
        self.buf = np.zeros(0, dtype=np.float32)
        self.base = self.looked_at = self.last_partial = 0
        self.seg_start = None
        self.last_partial_text = ""


class Engine:
    def __init__(self):
        self.streams = {}
        self.streams_lock = threading.Lock()
        self.quit = threading.Event()
        self.wake = threading.Event()
        self.model = None

    def stream(self, name):
        with self.streams_lock:
            if name not in self.streams:
                self.streams[name] = Stream(name)
            return self.streams[name]

    # ---- input ----
    def read_input(self):
        inp = sys.stdin.buffer
        try:
            while not self.quit.is_set():
                head = inp.read(4)
                if len(head) < 4:
                    break
                (n,) = struct.unpack(">I", head)
                if n > 65536:
                    raise ValueError("header too large")
                header = json.loads(inp.read(n))
                size = int(header.get("bytes", 0))
                if size < 0 or size > 4 * 1024 * 1024:
                    raise ValueError("payload too large")
                payload = inp.read(size) if size else b""
                if len(payload) != size:
                    break
                self.handle(header, payload)
        except (OSError, ValueError) as e:
            log(f"input stopped: {e}")
        self.quit.set()
        self.wake.set()

    def handle(self, header, payload):
        kind, name = header.get("type"), str(header.get("stream", ""))
        if kind == "audio" and name:
            s = self.stream(name)
            with s.lock:
                s.pending.append(np.frombuffer(payload[: len(payload) // 2 * 2], dtype=np.int16))
            self.wake.set()
        elif kind == "config" and name:
            s = self.stream(name)
            mode = header.get("mode")
            if mode in ("english", "as_spoken") and mode != s.mode:
                s.mode, s.lang, s.lang_until = mode, None, 0.0
        elif kind == "reset" and name:
            self.stream(name).reset()
        elif kind == "quit":
            self.quit.set()
            self.wake.set()

    # ---- the model ----
    def load(self):
        from faster_whisper import WhisperModel  # noqa: PLC0415 - slow import, after the pipes are up

        started = time.monotonic()
        self.model = WhisperModel(MODEL, device="cuda", compute_type="int8_float16", local_files_only=True)
        # A short warm-up, so the first caption isn't slowed by CUDA's start-up work.
        list(self.model.transcribe(np.zeros(SR, dtype=np.float32), beam_size=1, without_timestamps=True)[0])
        return time.monotonic() - started

    def transcribe(self, s, audio, final):
        """Text for a stretch of speech: (text, language, translated).

        People switch languages mid-call (English and Urdu, say), so the language is detected
        again for every stretch. "english" mode uses Whisper's translate task, which writes
        English whatever is spoken (for English speech it is a plain transcript). "as_spoken"
        transcribes in the detected language; partials reuse the language of the last stretch,
        which keeps them quick and steady."""
        now = time.monotonic()
        if s.mode == "english":
            task, lang = "translate", None
        else:
            task = "transcribe"
            lang = s.lang if (not final and s.lang and now < s.lang_until) else None
        segments, info = self.model.transcribe(
            audio, language=lang, task=task, beam_size=3 if final else 1, temperature=0.0,
            condition_on_previous_text=False, without_timestamps=True, vad_filter=False)
        segments = list(segments)
        detected = lang or info.language
        if HINDI_AS_URDU and s.mode == "as_spoken" and lang is None and detected == "hi":
            # Spoken Urdu is often heard as Hindi; this writes it in Urdu's script.
            segments, info = self.model.transcribe(
                audio, language="ur", task=task, beam_size=3 if final else 1, temperature=0.0,
                condition_on_previous_text=False, without_timestamps=True, vad_filter=False)
            segments, detected = list(segments), "ur"
        if final and len(audio) >= 1.5 * SR:
            s.lang, s.lang_until = detected, now + LANG_KEEP
        rms = float(np.sqrt(np.mean(audio ** 2))) if len(audio) else 0.0
        parts = []
        for seg in segments:
            text = seg.text.strip()
            norm = normalized(text)
            if not norm or any(norm.startswith(p) for p in ALWAYS_DROP):
                continue
            doubtful = seg.no_speech_prob > 0.4 or seg.avg_logprob < -1.0 or rms < 0.004
            if doubtful and (norm in DROP_WHEN_DOUBTFUL or seg.no_speech_prob > 0.7):
                continue
            parts.append(text)
        text = " ".join(parts).strip()
        return text, detected, task == "translate" and detected != "en"

    # ---- streams ----
    def look(self, s):
        """Do whatever is due for one stream; returns True when it did some work."""
        from faster_whisper.vad import VadOptions, get_speech_timestamps  # noqa: PLC0415

        s.take_pending()
        now = s.end()
        if now - s.looked_at < MIN_NEW * SR:
            return False
        s.looked_at = now
        # Without an open stretch, look at everything kept: after a quiet spell that is the last
        # KEEP_QUIET seconds, after a cut it starts right at the cut, so no speech is skipped.
        start = s.seg_start if s.seg_start is not None else s.base
        window = s.buf[start - s.base:]
        speech = get_speech_timestamps(window, VadOptions(min_silence_duration_ms=400, speech_pad_ms=0),
                                       sampling_rate=SR)
        if not speech:
            if s.seg_start is not None:  # the speech seen before was a false start
                s.seg_start = None
                s.last_partial_text = ""
            s.keep_from(now - int(KEEP_QUIET * SR))
            return True
        if s.seg_start is None:
            s.seg_start = max(s.base, start + speech[0]["start"] - PAD)
        last_end = start + speech[-1]["end"]
        quiet = now - last_end
        length = now - s.seg_start
        if quiet >= END_SILENCE * SR or length >= MAX_SEGMENT * SR:
            if quiet >= END_SILENCE * SR:
                cut = min(now, last_end + PAD)
            else:
                # Talking without a real pause: cut at the last short gap that leaves a useful stretch.
                cut = now
                for a, b in zip(speech, speech[1:]):
                    gap_at = start + (a["end"] + b["start"]) // 2
                    if gap_at - s.seg_start >= 4 * SR:
                        cut = gap_at
            self.caption(s, s.buf[s.seg_start - s.base: cut - s.base], "final")
            s.last_partial_text = ""
            s.keep_from(cut)
            s.last_partial = 0
            # A cut in the middle of talking: the next stretch starts right there.
            s.seg_start = cut if quiet < END_SILENCE * SR else None
        elif now - s.last_partial >= PARTIAL_EVERY * SR and (last_end - s.seg_start) >= 0.6 * SR:
            s.last_partial = now
            self.caption(s, s.buf[s.seg_start - s.base:], "partial")
        return True

    def caption(self, s, audio, kind):
        if len(audio) < int(0.3 * SR):
            return
        started = time.monotonic()
        text, lang, translated = self.transcribe(s, audio, kind == "final")
        ms = int((time.monotonic() - started) * 1000)
        if kind == "partial":
            if not text or text == s.last_partial_text:
                return
            s.last_partial_text = text
        out({"type": "caption", "stream": s.name, "kind": kind, "text": text, "lang": lang,
             "translated": translated, "ms": ms, "audio_s": round(len(audio) / SR, 1)})

    def run(self):
        threading.Thread(target=self.read_input, daemon=True).start()
        try:
            load_s = self.load()
        except Exception as e:  # noqa: BLE001 - report any load failure (no GPU, no model, no cuDNN)
            out({"type": "error", "message": f"{type(e).__name__}: {e}"[:400]})
            return 3
        out({"type": "ready", "load_s": round(load_s, 1), "model": MODEL})
        while not self.quit.is_set():
            with self.streams_lock:
                streams = list(self.streams.values())
            busy = False
            for s in streams:
                try:
                    busy = self.look(s) or busy
                except Exception as e:  # noqa: BLE001 - one bad stretch must not stop the captions
                    log(f"{s.name}: {type(e).__name__}: {e}")
                    s.reset()
            if not busy:
                self.wake.wait(TICK)
                self.wake.clear()
        return 0


if __name__ == "__main__":
    sys.exit(Engine().run())
