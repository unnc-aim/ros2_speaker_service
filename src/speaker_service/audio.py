"""Tone synthesis: generate short sine-wave WAV tones with volume gain."""

import math
import os
import shutil
import struct
import tempfile
import threading
import wave

SAMPLE_RATE = 44100
TONE_FREQ = 880.0   # Hz for ring tones (short/medium/long)
BEEP_FREQ = 1000.0  # Hz for the single beep

# Tone durations (seconds), keyed by ring mode.
DURATIONS = {
    'beep': 0.15,
    'short': 0.2,
    'medium': 0.5,
    'long': 1.5,
}
FREQS = {
    'beep': BEEP_FREQ,
    'short': TONE_FREQ,
    'medium': TONE_FREQ,
    'long': TONE_FREQ,
}


def generate_tone(path, duration, freq, volume_pct):
    """Write a mono 16-bit PCM WAV sine tone to `path`.

    Volume is applied as gain with soft-clipping (tanh) above 100% so that
    boosted volumes are perceptually louder without harsh hard clipping. A short
    attack/release ramp avoids click artifacts at the edges.
    """
    n = int(SAMPLE_RATE * duration)
    gain = max(0.0, float(volume_pct)) / 100.0
    attack = max(1, int(0.01 * SAMPLE_RATE))
    frames = bytearray()
    for i in range(n):
        t = i / SAMPLE_RATE
        s = math.sin(2.0 * math.pi * freq * t)
        if gain <= 1.0:
            val = gain * s
        else:
            val = math.tanh(gain * s)  # soft-clip for >100% loudness
        if i < attack:
            val *= i / attack
        elif i > n - attack:
            val *= max(0.0, (n - i) / attack)
        sample = int(max(-1.0, min(1.0, val)) * 32767 * 0.95)
        frames.extend(struct.pack('<h', sample))
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(bytes(frames))


class ToneBank:
    """Generates and caches WAV tones in a temp dir, keyed by (mode, volume)."""

    def __init__(self):
        self._tmpdir = tempfile.mkdtemp(prefix='ros2_speaker_')
        self._cache = {}
        self._lock = threading.Lock()

    def get(self, key, volume):
        """Return a WAV path for `key` at `volume`, generating + caching it."""
        cache_key = (key, int(volume))
        with self._lock:
            wav = self._cache.get(cache_key)
            if wav is not None and os.path.exists(wav):
                return wav
            path = os.path.join(self._tmpdir, f'{key}_v{int(volume)}.wav')
            generate_tone(path, DURATIONS[key], FREQS[key], volume)
            self._cache[cache_key] = path
            return path

    def cleanup(self):
        """Remove the temp tone directory."""
        shutil.rmtree(self._tmpdir, ignore_errors=True)
