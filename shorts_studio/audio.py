"""A royalty-free music bed, synthesised from scratch, plus optional voice mixing.

No stock music, no licences to worry about: soft pads, a plucked arpeggio and a
whoosh on each scene change, in the theme's chord progression.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100


def midi_hz(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def music_bed(duration: float, th, transitions: list[float] | None = None, bpm: int = 96, seed: int = 7) -> np.ndarray:
    n = int(duration * SR) + SR // 2
    t = np.arange(n) / SR
    out = np.zeros(n, np.float64)
    beat = 60 / bpm
    bar = beat * 4
    chords = th.chords
    # pads: one chord per bar, slow attack and release
    for b in range(int(np.ceil(duration / bar)) + 1):
        notes = chords[b % len(chords)]
        s0 = int(b * bar * SR)
        s1 = min(n, int((b + 1) * bar * SR + 0.6 * SR))
        if s0 >= n:
            break
        seg = t[s0:s1] - b * bar
        env = np.minimum(1, seg / 0.5) * np.minimum(1, np.maximum(0, (bar + 0.6 - seg) / 0.6))
        for note in notes:
            f = midi_hz(note - 12)
            tone = np.sin(2 * np.pi * f * seg) + 0.5 * np.sin(2 * np.pi * f * 1.003 * seg + 1)
            out[s0:s1] += 0.05 * env * tone
    # plucked arpeggio on eighth notes
    step = beat / 2
    for k in range(int(duration / step)):
        chord = chords[int(k * step / bar) % len(chords)]
        note = chord[[0, 2, 1, 3, 2, 1, 3, 2][k % 8]] + 12
        s0 = int(k * step * SR)
        s1 = min(n, s0 + int(0.6 * SR))
        seg = t[s0:s1] - k * step
        env = np.exp(-seg * 7)
        out[s0:s1] += 0.035 * env * np.sin(2 * np.pi * midi_hz(note) * seg)
    # soft kick on each beat after the intro bar
    for k in range(int(bar / beat), int(duration / beat)):
        s0 = int(k * beat * SR)
        s1 = min(n, s0 + int(0.25 * SR))
        seg = t[s0:s1] - k * beat
        out[s0:s1] += 0.12 * np.exp(-seg * 18) * np.sin(2 * np.pi * (52 + 60 * np.exp(-seg * 30)) * seg)
    # whoosh on scene changes
    rng = np.random.default_rng(seed)
    for at in transitions or []:
        s0 = max(0, int((at - 0.25) * SR))
        s1 = min(n, s0 + int(0.5 * SR))
        noise = rng.standard_normal(s1 - s0)
        noise = np.convolve(noise, np.ones(24) / 24, mode="same")
        env = np.sin(np.linspace(0, np.pi, s1 - s0)) ** 2
        out[s0:s1] += 0.25 * env * noise
    # fades and level
    out = out[: int(duration * SR)]
    fade = int(0.8 * SR)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    peak = np.max(np.abs(out)) or 1.0
    return out / peak * 0.5


def read_wav(path: str | Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        frames = w.readframes(w.getnframes())
        data = np.frombuffer(frames, np.int16).astype(np.float64) / 32768
        if w.getnchannels() == 2:
            data = data.reshape(-1, 2).mean(axis=1)
        if w.getframerate() != SR:
            x = np.linspace(0, len(data), int(len(data) * SR / w.getframerate()), endpoint=False)
            data = np.interp(x, np.arange(len(data)), data)
    return data


def mix_voice(bed: np.ndarray, voice_wav: str | Path, duck: float = 0.35) -> np.ndarray:
    voice = read_wav(voice_wav)
    voice = voice[: len(bed)]
    padded = np.zeros_like(bed)
    padded[: len(voice)] = voice
    env = np.convolve(np.abs(padded), np.ones(SR // 10) / (SR // 10), mode="same")
    gain = 1 - (1 - duck) * np.clip(env / (env.max() or 1) * 4, 0, 1)
    return np.clip(bed * gain + padded * 0.95, -1, 1)


def write_wav(path: str | Path, samples: np.ndarray) -> None:
    pcm = (np.clip(samples, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
