"""Voice-over (free Microsoft neural voice, Piper as a backup), a generated music bed, sound
effects, and the final mix."""
import asyncio
import math
import os
import subprocess
import sys
import time
import wave
from functools import lru_cache
from pathlib import Path

import edge_tts
import imageio_ffmpeg
import numpy as np

import config

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SR = 48000


# ======================================================================  voice

async def _tts(text: str, path: Path, rate: str):
    audio, words = bytearray(), []
    comm = edge_tts.Communicate(text, config.VOICE, rate=rate, boundary="WordBoundary")
    async for ch in comm.stream():
        if ch["type"] == "audio":
            audio += ch["data"]
        elif ch["type"] == "WordBoundary":
            words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
    path.write_bytes(bytes(audio))
    return words


class VoiceUnavailable(RuntimeError):
    pass


def _edge(text: str, path: Path, rate: str):
    """Microsoft's free voice drops some requests from cloud servers, so retry with growing pauses."""
    err = None
    for attempt in range(8):
        try:
            words = asyncio.run(_tts(text, path, rate))
            if path.exists() and path.stat().st_size > 0:
                return words
        except Exception as e:
            err = e
        time.sleep(2 + 3 * attempt)
    raise VoiceUnavailable(f"Edge voice failed 8 times: {err!r}")


def _piper(text: str, path: Path):
    """Backup voice that runs on this machine (needs piper-tts and PIPER_VOICE=/path/voice.onnx).
    It gives no word timings, so they're spread over the clip by word length."""
    subprocess.run([sys.executable, "-m", "piper", "-m", os.environ["PIPER_VOICE"], "-f", str(path)],
                   input=text.encode(), capture_output=True, check=True)
    dur = len(decode(path)) / SR
    toks = text.split()
    weights = [len(w) + 2 for w in toks]
    total, t, words = sum(weights) or 1, 0.0, []
    for w, wt in zip(toks, weights):
        d = dur * wt / total
        words.append((t, t + d, w.strip(".,!?;:\"'")))
        t += d
    return words


def decode(path: Path) -> np.ndarray:
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def _save_wav(a: np.ndarray, path: Path):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


def voices(texts: list[str], folder: Path, rate: str) -> list[dict]:
    """One clip per scene: [{'audio': wav path, 'speech': seconds, 'words': [(start, end, word)]}].
    If Microsoft's voice keeps failing, every clip is redone with Piper so one video never mixes voices."""
    folder.mkdir(parents=True, exist_ok=True)
    engines = ["edge"] + (["piper"] if os.environ.get("PIPER_VOICE") else [])
    for engine in engines:
        out = []
        try:
            for k, text in enumerate(texts):
                tmp = folder / f"v{k:03d}.{'mp3' if engine == 'edge' else 'raw.wav'}"
                w = _edge(text, tmp, rate) if engine == "edge" else _piper(text, tmp)
                a = decode(tmp)
                tmp.unlink()
                wav = folder / f"v{k:03d}.wav"
                _save_wav(a, wav)
                out.append({"audio": str(wav), "speech": len(a) / SR, "words": w})
            return out
        except VoiceUnavailable as e:
            if engine == engines[-1]:
                raise
            print(f"  ! {e} - switching to the backup voice")
    raise VoiceUnavailable("no voice engine")


# ======================================================================  music + effects

def _midi(m):
    return 440 * 2 ** ((m - 69) / 12)


def _add(out, start, sig):
    start = int(start)
    if start >= len(out) or start < 0:
        return
    end = min(len(out), start + len(sig))
    out[start:end] += sig[: end - start]


def synth_music(seconds: float, bpm=86, busy=False, seed=0) -> np.ndarray:
    """Royalty-free, generated 'tech explainer' bed: soft pad, sub bass, gentle pulse and a
    bell arpeggio. A different chord progression and tempo each day."""
    rng = np.random.default_rng(seed)
    bpm = bpm + (seed % 5) * 3 + (18 if busy else 0)
    beat = 60 / bpm
    bar = 4 * beat
    out = np.zeros(int((seconds + 2) * SR), np.float32)
    progs = [[[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]],   # Am F C G
             [[50, 53, 57], [46, 50, 53], [53, 57, 60], [48, 52, 55]],   # Dm Bb F C
             [[52, 55, 59], [48, 52, 55], [55, 59, 62], [50, 54, 57]],   # Em C G D
             [[48, 52, 55], [57, 60, 64], [53, 57, 60], [55, 59, 62]]]   # C Am F G
    prog = progs[seed % len(progs)]
    tb = np.arange(int((bar + 1.2) * SR)) / SR
    env = np.minimum(1, tb / 0.8) * np.clip((bar + 1.2 - tb) / 1.2, 0, 1)
    tt = np.arange(int(0.6 * SR)) / SR
    kick = np.sin(2 * np.pi * np.cumsum(45 + 70 * np.exp(-tt * 35)) / SR) * np.exp(-tt * 14)
    hat_n = int(0.04 * SR)
    for b in range(int(seconds / bar) + 1):
        chord = prog[b % 4]
        s = b * bar * SR
        pad = sum(np.sin(2 * np.pi * _midi(m + 12) * tb) + 0.5 * np.sin(2 * np.pi * _midi(m + 12) * 1.005 * tb)
                  for m in chord)
        _add(out, s, (pad * env * 0.045).astype(np.float32))
        _add(out, s, (np.sin(2 * np.pi * _midi(chord[0] - 24) * tb) * env * 0.16).astype(np.float32))
        for k in range(4):
            _add(out, s + k * beat * SR, kick * (0.22 if k % 2 == 0 else 0.12))
        for k in range(8 if busy else 4):
            step = beat / (2 if busy else 1)
            h = np.diff(rng.standard_normal(hat_n + 1)) * np.exp(-np.arange(hat_n) / SR * 160) * 0.035
            _add(out, s + (k * step + step / 2) * SR, h)
        arp = chord + [chord[1] + 12]
        for k in range(8):
            if rng.random() < 0.25:
                continue
            note = _midi(arp[(k * 3) % 4] + 24)
            _add(out, s + k * beat / 2 * SR, np.sin(2 * np.pi * note * tt) * np.exp(-tt * 7) * 0.04)
    out = out[: int(seconds * SR)]
    fade = int(min(1.5, seconds / 4) * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out / (np.abs(out).max() + 1e-9)


def _music(seconds: float, busy: bool, seed: int) -> np.ndarray:
    folder = config.ROOT / "assets" / "music"
    tracks = sorted(folder.glob("*.mp3")) if folder.exists() else []
    if tracks:
        m = decode(tracks[seed % len(tracks)])
        m = np.tile(m, int(seconds * SR / len(m)) + 1)[: int(seconds * SR)]
        return m / (np.abs(m).max() + 1e-9)
    return synth_music(seconds, busy=busy, seed=seed)


@lru_cache(maxsize=1)
def _whoosh() -> np.ndarray:
    n = int(0.6 * SR)
    x = np.random.default_rng(7).standard_normal(n)
    y = np.zeros(n)
    acc = 0.0
    for i in range(n):
        a = 1 - math.exp(-2 * math.pi * (300 + 5000 * (i / n) ** 2) / SR)
        acc += a * (x[i] - acc)
        y[i] = acc
    env = np.sin(np.linspace(0, np.pi, n)) ** 2
    return (y * env / np.abs(y).max()).astype(np.float32)


@lru_cache(maxsize=1)
def _pop() -> np.ndarray:
    """A soft 'blip' under each chapter change."""
    t = np.arange(int(0.25 * SR)) / SR
    return (np.sin(2 * np.pi * (880 - 400 * t / t[-1]) * t) * np.exp(-t * 22)).astype(np.float32)


def mix(clips: list[dict], total: float, music_level: float, busy: bool, seed: int, out: Path,
        chapter_starts: list[float] = ()) -> Path:
    """clips: [{'audio', 't'}] (t = when the clip starts in the video)."""
    n = int(total * SR) + SR
    voice = np.zeros(n, np.float32)
    for c in clips:
        _add(voice, c["t"] * SR, decode(Path(c["audio"])) * 0.9)
    music = np.zeros(n, np.float32)
    music[: int(total * SR)] = _music(total, busy, seed)
    blk = 480  # music dips while the voice talks
    env = np.abs(voice[: n // blk * blk]).reshape(-1, blk).max(1)
    env = np.convolve(env, np.ones(25) / 25, mode="same")
    gain = 1 - 0.65 * np.clip(env / 0.08, 0, 1)
    music[: len(gain) * blk] *= np.repeat(gain, blk)
    fx = np.zeros(n, np.float32)
    for t in chapter_starts:
        _add(fx, (t - 0.3) * SR, _whoosh() * 0.28)
        _add(fx, (t + 0.05) * SR, _pop() * 0.15)
    track = (voice + music * music_level + fx)[: int(total * SR)]
    track /= max(np.abs(track).max(), 1e-9) / 0.95
    _save_wav(track, out)
    return out
