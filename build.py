"""Turn a lesson into the long video, the Short and the thumbnail."""
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw

import anim
import audio
import config
from writer import Lesson, long_scenes

FPS = anim.FPS


def _q(sec: float) -> float:
    """Round to whole frames, so audio and picture never drift apart."""
    return round(sec * FPS) / FPS


def _render(specs: list[dict]) -> list[str]:
    workers = max(1, min(len(specs), (os.cpu_count() or 2)))
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(anim.render_scene, specs))


def _concat_and_mux(files: list[str], wav: Path, out: Path) -> Path:
    listfile = out.with_suffix(".list.txt")
    listfile.write_text("".join(f"file '{Path(f).resolve()}'\n" for f in files))
    silent = out.with_suffix(".silent.mp4")
    subprocess.run([anim.FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listfile),
                    "-c", "copy", str(silent)], check=True)
    subprocess.run([anim.FFMPEG, "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k",
                    "-ar", "48000", "-shortest", "-movflags", "+faststart", str(out)], check=True)
    listfile.unlink()
    silent.unlink()
    for f in files:
        Path(f).unlink(missing_ok=True)
    return out


def _plan(scenes, voiced, W, H, mode, accent, seed, folder: Path, chapters=None):
    """Scene specs with start times. chapters: chapter index per scene (long video only)."""
    specs, t = [], 0.0
    for k, (sc, vo) in enumerate(zip(scenes, voiced)):
        first = chapters is not None and (k == 0 or chapters[k] != chapters[k - 1])
        lead = (0.8 if first else 0.4) if mode == "long" else (0.1 if k == 0 else 0.15)
        tail = 0.55 if mode == "long" else 0.2
        dur = _q(lead + vo["speech"] + tail)
        specs.append({"out": str(folder / f"{mode}_{k:03d}.mp4"), "W": W, "H": H, "mode": mode, "accent": accent,
                      "seed": seed, "v": sc.visual.model_dump(), "dur": dur, "lead": lead, "speech": vo["speech"],
                      "words": vo["words"], "t0": t, "audio": vo["audio"], "first": first})
        t += dur
    for s in specs:
        s["total"] = t
    return specs, t


def build_long(lesson: Lesson, folder: Path, accent, seed) -> dict:
    scenes, ch_of, names = [], [], []
    for i, c in enumerate(lesson.chapters):
        for sc in c.scenes:
            scenes.append(sc)
            ch_of.append(i)
        names.append(c.title)
    print(f"  voicing {len(scenes)} scenes")
    voiced = audio.voices([s.text for s in scenes], folder / "voice_long", config.VOICE_RATE)
    specs, total = _plan(scenes, voiced, 1920, 1080, "long", accent, seed, folder, ch_of)
    for s, ci in zip(specs, ch_of):
        s["chapter"], s["chapter_no"] = names[ci], ci + 1
    print(f"  rendering {len(specs)} animated scenes ({total / 60:.1f} min)")
    files = _render(specs)
    starts = [s["t0"] for s in specs if s["first"]]
    wav = folder / "long_mix.wav"
    audio.mix([{"audio": s["audio"], "t": s["t0"] + s["lead"]} for s in specs], total, 0.16, False, seed, wav, starts[1:])
    out = _concat_and_mux(files, wav, folder / "video.mp4")
    return {"video": out, "seconds": total, "chapters": list(zip(starts, names)), "specs": specs}


def build_short(lesson: Lesson, folder: Path, accent, seed) -> dict:
    scenes = lesson.short_scenes
    voiced = audio.voices([s.text for s in scenes], folder / "voice_short", config.SHORT_VOICE_RATE)
    specs, total = _plan(scenes, voiced, 1080, 1920, "short", accent, seed, folder)
    print(f"  rendering the Short ({total:.0f}s)")
    files = _render(specs)
    wav = folder / "short_mix.wav"
    audio.mix([{"audio": s["audio"], "t": s["t0"] + s["lead"]} for s in specs], total, 0.2, True, seed + 1, wav,
              [s["t0"] for s in specs[1:]])
    return {"video": _concat_and_mux(files, wav, folder / "short.mp4"), "seconds": total}


def thumbnail(lesson: Lesson, accent, seed, path: Path) -> Path:
    """Big 2-4 word hook on the left, the lesson's most visual diagram on the right."""
    hero = next((s for s in long_scenes(lesson) if s.visual.type in ("flow", "vectors", "network", "cycle", "tokens")),
                next((s for s in long_scenes(lesson) if s.visual.type not in ("title",)), long_scenes(lesson)[0]))
    W, H = 1920, 1080
    img = anim.still({"W": W, "H": H, "accent": accent, "seed": seed, "v": hero.visual.model_dump()}, 9.0,
                     rect=(1060, 150, 820, 780))
    # darken the left side for the text
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for x in range(W):
        sd.line((x, 0, x, H), fill=int(210 * max(0.0, min(1.0, (1100 - x) / 400))))
    img = Image.composite(Image.new("RGB", (W, H), anim.INK), img, shade)
    d = ImageDraw.Draw(img, "RGBA")
    words = lesson.thumbnail_text.upper().split()
    f, lines = anim.fit(" ".join(words), "black", 200, 80, 900, 3)
    lh = f.size * 1.02
    y = H / 2 - lh * len(lines) / 2
    for i, line in enumerate(lines):
        col = accent if i == len(lines) - 1 else (255, 255, 255)
        d.text((80, y + lh * i), line, font=f, fill=col + (255,), anchor="lt", stroke_width=10, stroke_fill=(0, 0, 0, 255))
    pill = anim._pill(config.CHANNEL_NAME.upper(), 34, anim.INK, accent)
    img.paste(pill, (80, 70), pill)
    d.rectangle((0, H - 18, W, H), fill=accent + (255,))
    img.resize((1280, 720), Image.LANCZOS).save(path, quality=92)
    return path


def build_all(lesson: Lesson, folder: Path, today: date) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    accent = config.THEMES[today.toordinal() % len(config.THEMES)]
    seed = today.toordinal()
    print("  long video")
    long = build_long(lesson, folder, accent, seed)
    print("  Short")
    short = build_short(lesson, folder, accent, seed)
    thumb = thumbnail(lesson, accent, seed, folder / "thumbnail.jpg")
    return {"video": long["video"], "long_seconds": long["seconds"], "chapters": long["chapters"],
            "short": short["video"], "short_seconds": short["seconds"], "thumbnail": thumb}
