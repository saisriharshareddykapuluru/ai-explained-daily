"""Animated explainer graphics, drawn frame by frame with Pillow and piped into ffmpeg.

Every scene is a diagram type (flow, network, tokens, vectors, ...) filled with the writer's data.
Each element of a diagram appears at the moment the narrator says it (word timings from the
voice), so the picture builds up in step with the explanation. The same code draws the 16:9 video
and the 9:16 Short: each type lays itself out inside a content rectangle and adapts to its shape.
"""
import colorsys
import math
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FPS = 30
TEXT = (238, 242, 255)
MUTED = (150, 160, 192)
CARD = (20, 24, 44)
INK = (6, 8, 18)

_FONT_DIRS = ["/System/Library/Fonts/Supplemental", "/Library/Fonts", "/usr/share/fonts/truetype/liberation",
              "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/truetype/dejavu"]


@lru_cache(maxsize=128)
def font(size: int, bold=True):
    size = max(8, int(size))
    names = (["Arial Black.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold == "black"
             else ["Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["Arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"])
    for d in _FONT_DIRS:
        for n in names:
            if (Path(d) / n).exists():
                return ImageFont.truetype(str(Path(d) / n), size)
    return ImageFont.load_default(size)


def wrap(text: str, f, max_w: float) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if f.getlength(t) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur] if cur else lines


@lru_cache(maxsize=2048)
def fit(text: str, bold, start: int, smallest: int, max_w: int, max_lines: int):
    """(font, lines): the largest size where `text` fits in max_lines lines of max_w px."""
    for size in range(int(start), int(smallest) - 1, -2):
        f = font(size, bold)
        lines = wrap(text, f, max_w)
        if len(lines) <= max_lines and all(f.getlength(l) <= max_w for l in lines):
            return f, tuple(lines)
    f = font(smallest, bold)
    lines = wrap(text, f, max_w)[:max_lines]
    return f, tuple(lines)


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_io(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def back_out(x):
    """Overshoots a little then settles: the 'pop' of a box appearing."""
    x = clamp(x)
    c = 1.9
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def mixc(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def rgba(c, a):
    return (c[0], c[1], c[2], int(255 * clamp(a)))


def second_color(accent):
    h, l, s = colorsys.rgb_to_hls(*[c / 255 for c in accent])
    r, g, b = colorsys.hls_to_rgb((h + 0.42) % 1, 0.62, min(1, s + 0.1))
    return int(r * 255), int(g * 255), int(b * 255)


def palette(accent, n):
    h, l, s = colorsys.rgb_to_hls(*[c / 255 for c in accent])
    out = []
    for i in range(n):
        r, g, b = colorsys.hls_to_rgb((h + i * 0.13) % 1, 0.6, 0.75)
        out.append((int(r * 255), int(g * 255), int(b * 255)))
    return out


# ======================================================================  sprites (anti-aliased, cached)

@lru_cache(maxsize=512)
def _disc(r: int) -> Image.Image:
    s = 4
    m = Image.new("L", ((2 * r + 2) * s,) * 2, 0)
    ImageDraw.Draw(m).ellipse((s, s, (2 * r + 1) * s, (2 * r + 1) * s), fill=255)
    return m.resize((2 * r + 2,) * 2, Image.LANCZOS)


@lru_cache(maxsize=4096)
def _rrect(w: int, h: int, rad: int) -> Image.Image:
    s = 3
    m = Image.new("L", (w * s, h * s), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=rad * s, fill=255)
    return m.resize((w, h), Image.LANCZOS)


@lru_cache(maxsize=1024)
def _glow(w: int, h: int, rad: int, blur: int) -> Image.Image:
    m = Image.new("L", (w + 4 * blur, h + 4 * blur), 0)
    ImageDraw.Draw(m).rounded_rectangle((2 * blur, 2 * blur, 2 * blur + w, 2 * blur + h), radius=rad, fill=255)
    return m.filter(ImageFilter.GaussianBlur(blur))


@lru_cache(maxsize=8192)
def _faded(kind: str, key: tuple, aq: int) -> Image.Image:
    m = {"disc": _disc, "rrect": _rrect, "glow": _glow}[kind](*key)
    return m if aq >= 20 else m.point([int(v * aq / 20) for v in range(256)])


def _paste(fr, color, kind, key, x, y, alpha):
    aq = int(round(clamp(alpha) * 20))
    if aq <= 0:
        return
    m = _faded(kind, key, aq)
    fr.paste(color, (int(x), int(y), int(x) + m.width, int(y) + m.height), m)


def disc(fr, cx, cy, r, color, alpha=1.0):
    r = max(1, int(r))
    _paste(fr, color, "disc", (r,), cx - r - 1, cy - r - 1, alpha)


def glow_disc(fr, cx, cy, r, color, alpha=1.0):
    r = max(2, int(r))
    b = max(4, r // 2)
    _paste(fr, color, "glow", (2 * r, 2 * r, r, b), cx - r - 2 * b, cy - r - 2 * b, alpha)


def box(fr, x, y, w, h, fill, alpha=1.0, outline=None, rad=None, glow=0.0, border=3):
    w, h = max(4, int(w)), max(4, int(h))
    rad = int(min(rad if rad is not None else 18, w // 2, h // 2))
    if glow > 0 and outline:
        b = 18
        _paste(fr, outline, "glow", (w, h, rad, b), x - 2 * b, y - 2 * b, alpha * glow)
    if outline:
        _paste(fr, outline, "rrect", (w, h, rad), x, y, alpha)
        _paste(fr, fill, "rrect", (w - 2 * border, h - 2 * border, max(1, rad - border)), x + border, y + border, alpha)
    else:
        _paste(fr, fill, "rrect", (w, h, rad), x, y, alpha)


def text_c(d, cx, cy, lines, f, color, alpha=1.0, spacing=1.12):
    """Lines of text centred on (cx, cy)."""
    lh = f.size * spacing
    top = cy - lh * len(lines) / 2 + lh / 2
    for i, line in enumerate(lines):
        d.text((cx, top + i * lh), line, font=f, fill=rgba(color, alpha), anchor="mm")


def arrow(d, x0, y0, x1, y1, color, alpha, width, head=16, k=1.0):
    """An arrow from (x0,y0) toward (x1,y1), drawn k (0..1) of the way."""
    if k <= 0:
        return
    xe, ye = x0 + (x1 - x0) * k, y0 + (y1 - y0) * k
    d.line((x0, y0, xe, ye), fill=rgba(color, alpha), width=int(width))
    ang = math.atan2(ye - y0, xe - x0)
    pts = [(xe, ye), (xe - head * math.cos(ang - 0.45), ye - head * math.sin(ang - 0.45)),
           (xe - head * math.cos(ang + 0.45), ye - head * math.sin(ang + 0.45))]
    d.polygon(pts, fill=rgba(color, alpha))


# ======================================================================  background

BG_STYLES = ["dots", "grid", "waves", "constellation"]


@lru_cache(maxsize=4)
def background(W: int, H: int, accent: tuple, seed: int) -> Image.Image:
    """A large dark canvas with soft colour glows and a faint dot grid; each frame crops a slowly
    drifting window from it, so the backdrop is always gently moving."""
    import random
    rnd = random.Random(seed)
    m = 90
    Wb, Hb = W + 2 * m, H + 2 * m
    img = Image.new("RGB", (Wb, Hb), INK)
    d = ImageDraw.Draw(img)
    for y in range(Hb):  # vertical gradient
        k = y / Hb
        d.line((0, y, Wb, y), fill=mixc((8, 10, 24), (14, 12, 30), k))
    blobs = Image.new("RGB", (Wb // 4, Hb // 4), (0, 0, 0))
    bd = ImageDraw.Draw(blobs)
    sec = second_color(accent)
    for i in range(5):
        c = accent if i % 2 == 0 else sec
        r = rnd.uniform(0.18, 0.32) * Wb / 4
        cx, cy = rnd.uniform(0, Wb / 4), rnd.uniform(0, Hb / 4)
        bd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=mixc((0, 0, 0), c, 0.22))
    blobs = blobs.filter(ImageFilter.GaussianBlur(Wb / 4 / 9)).resize((Wb, Hb), Image.BICUBIC)
    img = Image.fromarray(__import__("numpy").clip(
        __import__("numpy").asarray(img, dtype="int16") + __import__("numpy").asarray(blobs, dtype="int16"), 0, 255
    ).astype("uint8"))
    d = ImageDraw.Draw(img, "RGBA")
    step = int(min(W, H) / 18)
    style = seed % len(BG_STYLES)  # a different backdrop pattern from day to day
    faint = mixc((40, 46, 74), accent, 0.25)
    if BG_STYLES[style] == "dots":
        for x in range(0, Wb, step):
            for y in range(0, Hb, step):
                d.point((x, y), fill=(52, 58, 92))
                d.point((x + 1, y), fill=(40, 46, 74))
    elif BG_STYLES[style] == "grid":
        for x in range(0, Wb, step * 2):
            d.line((x, 0, x, Hb), fill=faint + (70,), width=1)
        for y in range(0, Hb, step * 2):
            d.line((0, y, Wb, y), fill=faint + (70,), width=1)
        for x in range(0, Wb, step * 2):
            for y in range(0, Hb, step * 2):
                d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=faint + (150,))
    elif BG_STYLES[style] == "waves":
        for k in range(7):
            amp, per, ph = Hb * rnd.uniform(0.03, 0.08), Wb * rnd.uniform(0.5, 1.2), rnd.uniform(0, 6.3)
            y0 = Hb * (0.12 + 0.13 * k)
            pts = [(x, y0 + amp * math.sin(2 * math.pi * x / per + ph)) for x in range(0, Wb + 20, 20)]
            d.line(pts, fill=(accent if k % 2 else second_color(accent)) + (38,), width=2)
    else:  # "constellation": scattered nodes joined to their near neighbours
        pts = [(rnd.uniform(0, Wb), rnd.uniform(0, Hb)) for _ in range(int(Wb * Hb / 26000))]
        lim = step * 2.4
        for i, (x0, y0) in enumerate(pts):
            for x1, y1 in pts[i + 1:]:
                dd = math.hypot(x1 - x0, y1 - y0)
                if dd < lim:
                    d.line((x0, y0, x1, y1), fill=faint + (int(90 * (1 - dd / lim)),), width=1)
        for x, y in pts:
            r = rnd.choice((1.5, 2, 3))
            d.ellipse((x - r, y - r, x + r, y + r), fill=mixc(faint, (255, 255, 255), 0.3) + (170,))
    return img


def bg_frame(W, H, accent, seed, T):
    big = background(W, H, accent, seed)
    m = 90
    ox = m + int(m * 0.8 * math.sin(T / 23.0))
    oy = m + int(m * 0.8 * math.cos(T / 29.0))
    return big.crop((ox, oy, ox + W, oy + H))


# ======================================================================  timing

_STOP = {"the", "and", "for", "with", "into", "from", "that", "this", "your", "you", "are", "its", "it's", "then"}


def _toks(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if (len(w) >= 3 or w.isdigit()) and w not in _STOP]


def cue_times(labels: list[str], words: list[tuple], lead: float, speech: float, dur: float) -> list[float]:
    """When each element should appear: the moment its label is first spoken (searching forward
    through the narration), else spread evenly. Always in order and at least 0.3 s apart."""
    n = len(labels)
    if n == 0:
        return []
    wt = [(a, re.sub(r"[^a-z0-9]", "", w.lower())) for a, b, w in words]
    out, cur = [], 0
    for lab in labels:
        keys = _toks(lab)
        hit = None
        for j in range(cur, len(wt)):
            w = wt[j][1]
            if w and any(w == k or (len(k) > 3 and (w.startswith(k[:max(4, len(k) - 2)]))) for k in keys):
                hit = j
                break
        if hit is not None:
            out.append(lead + wt[hit][0] - 0.12)
            cur = hit + 1
        else:
            out.append(None)
    a, b = 0.35, lead + max(0.6, speech * 0.78)
    even = [a + (b - a) * i / max(1, n - 1) for i in range(n)] if n > 1 else [a]
    # fill gaps by interpolating between known cues (or the even schedule)
    for i in range(n):
        if out[i] is None:
            prev = next((j for j in range(i - 1, -1, -1) if out[j] is not None), None)
            nxt = next((j for j in range(i + 1, n) if out[j] is not None), None)
            if prev is not None and nxt is not None:
                out[i] = out[prev] + (out[nxt] - out[prev]) * (i - prev) / (nxt - prev)
            else:
                out[i] = even[i] if prev is None else max(even[i], out[prev] + 0.5)
    for i in range(n):
        out[i] = max(out[i], 0.25 if i == 0 else out[i - 1] + 0.3)
    last = dur - 0.8
    if out[-1] > last:  # squeeze into the scene
        k = (last - out[0]) / max(0.01, out[-1] - out[0])
        out = [out[0] + (o - out[0]) * max(0, k) for o in out]
    return out


# ======================================================================  diagram types

class S:
    """Everything a diagram needs to draw one frame."""
    def __init__(self, fr, rect, accent, v, t, rt, dur, portrait):
        self.fr, self.d = fr, ImageDraw.Draw(fr, "RGBA")
        self.x, self.y, self.w, self.h = rect
        self.A, self.B = accent, second_color(accent)
        self.v, self.t, self.rt, self.dur, self.portrait = v, t, rt, dur, portrait
        self.u = (self.w / 760) if portrait else min(self.w, self.h * 1.5) / 900  # size unit
        self.cx, self.cy = self.x + self.w / 2, self.y + self.h / 2

    def p(self, i, d=0.45):
        return ease_out((self.t - self.rt[i]) / d) if i < len(self.rt) else 1.0

    def all_in(self):
        return (self.rt[-1] + 0.6) if self.rt else 0.6


def d_title(s: S):
    v, u = s.v, s.u
    # rotating rings
    R = min(s.w, s.h) * 0.46
    for k, (rr, spd, span, wdt) in enumerate([(1.0, 18, 250, 3), (0.86, -26, 120, 6), (1.12, 12, 60, 2)]):
        a0 = (s.t * spd + k * 70) % 360
        r = R * rr
        s.d.arc((s.cx - r, s.cy - r, s.cx + r, s.cy + r), a0, a0 + span * ease_out(s.t / 1.2),
                fill=rgba(s.A if k != 1 else s.B, 0.22 if k != 1 else 0.32), width=int(wdt * u + 1))
    for k in range(3):
        ang = s.t * (0.7 + k * 0.25) + k * 2.1
        r = R * (0.86 + 0.13 * k)
        disc(s.fr, s.cx + r * math.cos(ang), s.cy + r * math.sin(ang), 6 * u + 2, s.A, 0.5)
    f, lines = fit(v["big"] or v["heading"] or "", "black", int(150 * u), int(60 * u), int(s.w * 0.86), 3)
    lh = f.size * 1.1
    top = s.cy - lh * len(lines) / 2 - (30 * u if v["sub"] else 0)
    k = 0
    for li, line in enumerate(lines):
        x = s.cx - f.getlength(line) / 2
        for word in line.split(" "):
            p = ease_out((s.t - 0.15 - k * 0.09) / 0.5)
            col = s.A if k == 0 and len(lines) * 3 > 4 else TEXT
            s.d.text((x, top + li * lh + (1 - p) * 40 * u), word, font=f, fill=rgba(col, p), anchor="lm")
            x += f.getlength(word + " ")
            k += 1
    if v["sub"]:
        fs, sl = fit(v["sub"], False, int(48 * u), int(28 * u), int(s.w * 0.75), 2)
        p = ease_out((s.t - 0.4 - k * 0.09) / 0.6)
        text_c(s.d, s.cx, top + len(lines) * lh + 30 * u + fs.size * len(sl) / 2 + (1 - p) * 20 * u, sl, fs, MUTED, p)


def d_definition(s: S):
    v, u = s.v, s.u
    p0 = ease_out(s.t / 0.5)
    tag_f = font(int(26 * u), True)
    tw = tag_f.getlength("DEFINITION") + 40 * u
    ty = s.y + s.h * 0.12
    box(s.fr, s.cx - tw / 2, ty, tw, 46 * u, s.A, p0, rad=int(23 * u))
    text_c(s.d, s.cx, ty + 23 * u, ["DEFINITION"], tag_f, INK, p0)
    f, lines = fit(v["big"], "black", int(120 * u), int(54 * u), int(s.w * 0.9), 2)
    p1 = ease_out((s.t - 0.2) / 0.6)
    ty2 = ty + 80 * u + f.size * len(lines) * 0.56
    text_c(s.d, s.cx, ty2 + (1 - p1) * 30 * u, lines, f, TEXT, p1)
    # typewriter definition card
    cw = s.w * 0.88
    fs, sl = fit(v["sub"] or "", False, int(52 * u), int(30 * u), int(cw - 90 * u), 4)
    ch = fs.size * 1.3 * len(sl) + 80 * u
    cy0 = ty2 + f.size * len(lines) * 0.6 + 50 * u
    p2 = ease_out((s.t - 0.5) / 0.5)
    box(s.fr, s.cx - cw / 2, cy0, cw, ch, CARD, p2, outline=s.A, glow=0.5, rad=int(24 * u))
    total = sum(len(l) for l in sl)
    shown = int(total * clamp((s.t - 0.8) / max(1.0, s.dur * 0.55)))
    lh = fs.size * 1.3
    for i, line in enumerate(sl):
        part = line[:max(0, shown)]
        shown -= len(line)
        y = cy0 + 40 * u + lh * i + lh / 2
        s.d.text((s.cx - cw / 2 + 45 * u, y), part, font=fs, fill=rgba(TEXT, p2), anchor="lm")
        if 0 <= shown + len(line) < len(line) or (shown < 0 and part and len(part) < len(line)):
            cx = s.cx - cw / 2 + 45 * u + fs.getlength(part) + 4
            if int(s.t * 2.5) % 2 == 0:
                s.d.rectangle((cx, y - fs.size * 0.45, cx + 4 * u, y + fs.size * 0.45), fill=rgba(s.A, 1))


def d_bullets(s: S):
    items = s.v["items"][:5]
    n = len(items)
    u = s.u
    rh = min(150 * u, s.h / n * 0.86)
    gap = (s.h - rh * n) / (n + 1)
    bw = s.w * 0.92
    x0 = s.cx - bw / 2
    cur = max([i for i in range(n) if s.t >= s.rt[i]], default=-1)
    for i, it in enumerate(items):
        p = s.p(i, 0.5)
        if p <= 0:
            continue
        y = s.y + gap + i * (rh + gap)
        dx = (1 - p) * -80 * u
        on = i == cur
        box(s.fr, x0 + dx, y, bw, rh, CARD, p * (1 if on else 0.8), outline=s.A if on else (52, 60, 98),
            glow=0.7 if on else 0, rad=int(22 * u))
        r = rh * 0.3
        disc(s.fr, x0 + dx + rh * 0.55, y + rh / 2, r, s.A if on else (60, 70, 110), p)
        text_c(s.d, x0 + dx + rh * 0.55, y + rh / 2, [str(i + 1)], font(int(r * 1.1), "black"), INK if on else TEXT, p)
        f, lines = fit(it, True, int(min(64 * u, rh * 0.45)), int(26 * u), int(bw - rh * 1.4), 2)
        lh = f.size * 1.12
        for k, line in enumerate(lines):
            yy = y + rh / 2 - lh * len(lines) / 2 + lh * (k + 0.5)
            s.d.text((x0 + dx + rh * 1.1, yy), line, font=f, fill=rgba(TEXT if on else (205, 212, 235), p), anchor="lm")


def _node_box(s, cx, cy, bw, bh, label, p, active, num=None, color=None):
    color = color or s.A
    sc = 0.6 + 0.4 * back_out(p) if p < 1 else 1
    w, h = bw * sc, bh * sc
    box(s.fr, cx - w / 2, cy - h / 2, w, h, CARD, clamp(p * 1.5), outline=color if active else mixc(color, CARD, 0.45),
        glow=0.9 if active else 0.0, rad=int(20 * s.u))
    for size in range(int(min(52 * s.u, bh * 0.34)), int(18 * s.u) - 1, -2):
        f, lines = fit(label, True, size, size, int(bw * 0.84), 3)
        if len(lines) * size * 1.14 <= bh * 0.78 and all(f.getlength(l) <= bw * 0.84 for l in lines):
            break
    text_c(s.d, cx, cy, lines, f, TEXT, clamp(p * 1.5))
    if num is not None and p > 0:
        r = 20 * s.u
        disc(s.fr, cx - w / 2 + r * 0.2, cy - h / 2 + r * 0.2, r, color, clamp(p * 1.5))
        text_c(s.d, cx - w / 2 + r * 0.2, cy - h / 2 + r * 0.2, [str(num)], font(int(r * 1.15), "black"), INK, clamp(p * 1.5))


def d_flow(s: S):
    items = s.v["items"][:6]
    n = len(items)
    u = s.u
    horiz = s.w / s.h > 1.2 and n <= 6
    if horiz:
        gap = 70 * u
        bw = min(330 * u, (s.w - gap * (n - 1)) / n)
        bh = max(150 * u, bw * 0.62)
        pos = [(s.x + (s.w - (n * bw + (n - 1) * gap)) / 2 + bw / 2 + i * (bw + gap), s.cy) for i in range(n)]
    else:
        gap = min(70 * u, s.h * 0.06)
        bh = min(150 * u, (s.h - gap * (n - 1)) / n)
        bw = min(s.w * 0.8, 640 * u)
        pos = [(s.cx, s.y + (s.h - (n * bh + (n - 1) * gap)) / 2 + bh / 2 + i * (bh + gap)) for i in range(n)]
    t_all = s.all_in()
    looping = s.t > t_all
    seg = 0.8
    pk = ((s.t - t_all) / seg) % n if looping else -1  # packet position along the chain
    # arrows first (under the boxes)
    for i in range(n - 1):
        k = ease_io((s.t - (s.rt[i + 1] - 0.35)) / 0.35)
        (x0, y0), (x1, y1) = pos[i], pos[i + 1]
        if horiz:
            a, b = (x0 + bw / 2 + 8 * u, y0), (x1 - bw / 2 - 8 * u, y1)
        else:
            a, b = (x0, y0 + bh / 2 + 6 * u), (x1, y1 - bh / 2 - 6 * u)
        arrow(s.d, *a, *b, s.A, 0.9, 5 * u + 1, head=18 * u, k=k)
        if looping and i <= pk < i + 1:
            f = pk - i
            px, py = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
            glow_disc(s.fr, px, py, 22 * u, s.A, 0.9)
            disc(s.fr, px, py, 9 * u, (255, 255, 255))
    for i, (cx, cy) in enumerate(pos):
        p = s.p(i, 0.5)
        if p <= 0:
            continue
        cur = max([j for j in range(n) if s.t >= s.rt[j]], default=-1)
        active = (i == cur and not looping) or (looping and abs(pk - i) < 0.35)
        _node_box(s, cx, cy, bw, bh, items[i], p, active, num=i + 1)


def d_cycle(s: S):
    items = s.v["items"][:5]
    n = len(items)
    u = s.u
    bw = min(300 * u, s.w * 0.3)
    R = min(min(s.w, s.h) * 0.40, s.w / 2 - bw / 2 - 12 * u)
    bh = min(120 * u, R * 0.4)
    ang = [-math.pi / 2 + 2 * math.pi * i / n for i in range(n)]
    pos = [(s.cx + R * math.cos(a), s.cy + R * math.sin(a)) for a in ang]
    k = ease_io((s.t - 0.2) / max(0.8, s.all_in() - 0.2))
    s.d.arc((s.cx - R, s.cy - R, s.cx + R, s.cy + R), -90, -90 + 360 * k, fill=rgba(s.A, 0.55), width=int(5 * u + 1))
    for i in range(n):  # arrowheads mid-way between nodes
        a = ang[i] + math.pi / n
        if (a + math.pi / 2) / (2 * math.pi) > k:
            continue
        hx, hy = s.cx + R * math.cos(a), s.cy + R * math.sin(a)
        tx, ty = -math.sin(a), math.cos(a)
        hs = 20 * u
        s.d.polygon([(hx + tx * hs, hy + ty * hs), (hx - tx * hs * 0.4 + math.cos(a) * hs * 0.7, hy - ty * hs * 0.4 + math.sin(a) * hs * 0.7),
                     (hx - tx * hs * 0.4 - math.cos(a) * hs * 0.7, hy - ty * hs * 0.4 - math.sin(a) * hs * 0.7)], fill=rgba(s.A, 0.9))
    t_all = s.all_in()
    looping = s.t > t_all
    ph = ((s.t - t_all) / (0.9 * n)) % 1 if looping else 0
    if looping:
        a = -math.pi / 2 + 2 * math.pi * ph
        glow_disc(s.fr, s.cx + R * math.cos(a), s.cy + R * math.sin(a), 24 * u, s.A, 0.9)
        disc(s.fr, s.cx + R * math.cos(a), s.cy + R * math.sin(a), 10 * u, (255, 255, 255))
    if s.v["big"]:
        f, lines = fit(s.v["big"], "black", int(64 * u), int(24 * u), int(max(R * 0.6, 2 * R - bw * 1.15)), 2)
        text_c(s.d, s.cx, s.cy, lines, f, s.A, ease_out(s.t / 0.6))
    else:  # spinning loop icon
        r = R * 0.28
        a0 = (s.t * 120) % 360
        s.d.arc((s.cx - r, s.cy - r, s.cx + r, s.cy + r), a0, a0 + 290, fill=rgba(s.B, 0.8), width=int(9 * u))
    for i, (cx, cy) in enumerate(pos):
        p = s.p(i, 0.5)
        if p > 0:
            active = looping and min(abs(ph * n - i), n - abs(ph * n - i)) < 0.4
            cur = max([j for j in range(n) if s.t >= s.rt[j]], default=-1)
            _node_box(s, cx, cy, bw, bh, items[i], p, active or (not looping and i == cur))


def d_compare(s: S):
    v, u = s.v, s.u
    L, Rr = v["items"][:4], v["items2"][:4]
    side = s.w / s.h > 1.1
    gap = 60 * u
    if side:
        pw, ph = (s.w - gap) / 2, s.h * 0.96
        panels = [(s.x, s.y + s.h * 0.02), (s.x + pw + gap, s.y + s.h * 0.02)]
    else:
        pw, ph = s.w * 0.96, (s.h - gap) / 2
        panels = [(s.x + s.w * 0.02, s.y), (s.x + s.w * 0.02, s.y + ph + gap)]
    for k, ((px, py), title, its, col) in enumerate(zip(panels, [v["big"] or "A", v["sub"] or "B"], [L, Rr], [s.A, s.B])):
        p = ease_out((s.t - 0.1 - k * 0.25) / 0.5)
        box(s.fr, px, py + (1 - p) * 40 * u, pw, ph, CARD, p, outline=mixc(col, CARD, 0.3), rad=int(26 * u))
        hh = min(110 * u, ph * 0.2)
        box(s.fr, px, py + (1 - p) * 40 * u, pw, hh, col, p, rad=int(26 * u))
        f, lines = fit(title, "black", int(min(56 * u, hh * 0.55)), int(24 * u), int(pw * 0.9), 1)
        text_c(s.d, px + pw / 2, py + hh / 2 + (1 - p) * 40 * u, lines, f, INK, p)
        n = max(1, len(its))
        rh = (ph - hh - 30 * u) / n
        for i, it in enumerate(its):
            idx = i if k == 0 else len(L) + i
            q = s.p(idx, 0.45)
            if q <= 0:
                continue
            yy = py + hh + 15 * u + rh * (i + 0.5)
            disc(s.fr, px + 45 * u, yy, 11 * u, col, q)
            ff, ll = fit(it, True, int(min(46 * u, rh * 0.42)), int(22 * u), int(pw - 110 * u), 2)
            lh = ff.size * 1.12
            for j, line in enumerate(ll):
                s.d.text((px + 75 * u + (1 - q) * 30 * u, yy - lh * len(ll) / 2 + lh * (j + 0.5)), line, font=ff,
                         fill=rgba(TEXT, q), anchor="lm")
    # VS badge
    p = back_out((s.t - 0.5) / 0.5)
    if s.t > 0.5:
        r = 50 * u * p
        bx, by = (s.x + pw + gap / 2, s.cy) if side else (s.cx, s.y + ph + gap / 2)
        disc(s.fr, bx, by, r + 5 * u, INK)
        disc(s.fr, bx, by, r, (255, 255, 255))
        text_c(s.d, bx, by, ["VS"], font(int(38 * u * p) + 1, "black"), INK, 1)


def d_network(s: S):
    v, u = s.v, s.u
    labels = v["items"][:5]
    L = len(labels)
    counts = [int(clamp(round(c), 2, 7)) for c in (v["values"] + [4] * L)[:L]]
    mc = max(counts)
    lab_h = 70 * u
    top, bot = s.y + 10 * u, s.y + s.h - lab_h
    r = min((bot - top) / (mc * 2.6), s.w / (L * 5.5), 34 * u)
    xs = [s.x + s.w * (0.1 + 0.8 * i / max(1, L - 1)) for i in range(L)]
    ys = [[top + (bot - top) * (j + 0.5) / c for j in range(c)] for c in counts]
    t_all = s.all_in()
    wave = ((s.t - t_all) / 1.8) % 1 * (L + 0.6) - 0.3 if s.t > t_all else -9
    # edges
    for i in range(L - 1):
        pe = clamp((s.t - s.rt[i + 1] + 0.1) / 0.5)
        if pe <= 0:
            continue
        hot = math.exp(-((wave - (i + 0.5)) ** 2) / 0.08)
        for y0 in ys[i]:
            for y1 in ys[i + 1]:
                c = mixc((70, 80, 120), s.A, hot)
                s.d.line((xs[i], y0, xs[i] + (xs[i + 1] - xs[i]) * pe, y0 + (y1 - y0) * pe),
                         fill=rgba(c, 0.25 + 0.55 * hot), width=max(1, int(2 * u + hot * 2)))
    for i in range(L):
        p = s.p(i, 0.5)
        hot = math.exp(-((wave - i) ** 2) / 0.06)
        col = s.A if i in (0, L - 1) else s.B
        for j, y in enumerate(ys[i]):
            q = back_out(clamp((s.t - s.rt[i] - j * 0.05) / 0.4))
            if q <= 0:
                continue
            if hot > 0.05:
                glow_disc(s.fr, xs[i], y, r * 1.2, col, hot)
            disc(s.fr, xs[i], y, r * q, mixc(col, (255, 255, 255), hot * 0.6))
            disc(s.fr, xs[i], y, r * q * 0.62, mixc(CARD, col, 0.25 + 0.75 * hot))
        if p > 0:
            f, lines = fit(labels[i], True, int(34 * u), int(18 * u), int(s.w / L * 0.9), 2)
            text_c(s.d, xs[i], bot + lab_h * 0.55, lines, f, MUTED, p)


def d_tokens(s: S):
    v, u = s.v, s.u
    sent = v["big"]
    toks = v["items"][:12] or sent.split()[:12]
    n = len(toks)
    cols = palette(s.A, n)
    p0 = ease_out(s.t / 0.5)
    # the sentence in a "prompt" box
    bw = s.w * 0.9
    f, lines = fit(f"“{sent}”", True, int(60 * u), int(28 * u), int(bw - 80 * u), 2)
    bh = f.size * 1.25 * len(lines) + 60 * u
    by = s.y + s.h * 0.06
    box(s.fr, s.cx - bw / 2, by, bw, bh, CARD, p0, outline=(60, 70, 110), rad=int(22 * u))
    text_c(s.d, s.cx, by + bh / 2, lines, f, TEXT, p0 * (0.55 if s.t > s.rt[0] else 1))
    # chips laid out in rows
    cf = font(int(min(54 * u, s.w / 10)), True)
    pad, gx, gy = 26 * u, 18 * u, 70 * u
    ch = cf.size + 2 * pad * 0.7
    rows, cur, cw = [], [], 0
    for i, tk in enumerate(toks):
        w = cf.getlength(tk) + 2 * pad
        if cur and cw + gx + w > s.w * 0.94:
            rows.append(cur)
            cur, cw = [], 0
        cur.append((i, tk, w))
        cw += (gx if cw else 0) + w
    rows.append(cur)
    ty0 = by + bh + 80 * u
    idf = font(int(24 * u), False)
    for r_i, row in enumerate(rows):
        tw = sum(w for _, _, w in row) + gx * (len(row) - 1)
        x = s.cx - tw / 2
        y = ty0 + r_i * (ch + gy)
        for i, tk, w in row:
            p = s.p(i, 0.5)
            if p > 0:
                sy = by + bh / 2  # chips drop out of the sentence
                yy = sy + (y - sy) * ease_out(p)
                box(s.fr, x, yy, w, ch, mixc(CARD, cols[i], 0.35), clamp(p * 2), outline=cols[i], rad=int(14 * u),
                    glow=0.6 if s.t - s.rt[i] < 0.8 else 0)
                text_c(s.d, x + w / 2, yy + ch / 2, [tk], cf, TEXT, clamp(p * 2))
                tid = (sum(ord(c) * (k + 7) for k, c in enumerate(tk)) * 131) % 50000 + 200
                text_c(s.d, x + w / 2, yy + ch + 22 * u, [str(tid)], idf, cols[i], clamp((p - 0.5) * 2))
            x += w + gx
    if s.t > s.all_in():
        q = ease_out((s.t - s.all_in()) / 0.5)
        lf = font(int(34 * u), True)
        text_c(s.d, s.cx, ty0 + len(rows) * (ch + gy) + 20 * u, [f"{n} tokens"], lf, s.A, q)


def _vec_pos(label: str, i: int, near: bool, qx=0.6, n_far=6):
    """Near matches sit just above/left/right of the query (its label goes below); the unrelated
    points are spread evenly round a wider ring, so nothing overlaps."""
    if near:
        ang = math.radians([-90, -158, -22][i % 3])
        rad = 0.19
    else:
        k = i - 3
        ang = math.radians(35 + k * 360 / max(1, n_far) + (sum(map(ord, label)) % 15))
        rad = 0.37
    return rad * math.cos(ang), rad * math.sin(ang)


def d_vectors(s: S):
    v, u = s.v, s.u
    items = v["items"][:9]
    n = len(items)
    if s.portrait:
        side = min(s.w * 0.98, s.h * 0.96)
        px0, py0, pw, ph = s.cx - side / 2, s.cy - side / 2, side, side
        qfx = 0.5
    else:
        side = min(s.w * 0.95, s.h * 1.6)
        px0, py0, pw, ph = s.cx - side / 2, s.y + s.h * 0.02, side, s.h * 0.96
        qfx = 0.55
    p0 = ease_out(s.t / 0.5)
    # axes + grid
    for k in range(1, 6):
        gx = px0 + pw * k / 6
        gy = py0 + ph * k / 6
        s.d.line((gx, py0, gx, py0 + ph), fill=rgba((60, 68, 105), 0.35 * p0), width=1)
        s.d.line((px0, gy, px0 + pw, gy), fill=rgba((60, 68, 105), 0.35 * p0), width=1)
    arrow(s.d, px0, py0 + ph, px0 + pw, py0 + ph, MUTED, p0, 3 * u + 1, head=14 * u, k=p0)
    arrow(s.d, px0, py0 + ph, px0, py0, MUTED, p0, 3 * u + 1, head=14 * u, k=p0)
    lf = font(int(34 * u), True)
    pts = []
    qx, qy = px0 + pw * qfx, py0 + ph * 0.5
    sc = min(pw, ph)
    for i, it in enumerate(items):
        dx, dy = _vec_pos(it, i, i < 3, qfx, max(1, n - 3))
        x = qx + dx * sc * (1.25 if s.portrait else 1.7)
        y = qy + dy * sc * (1.15 if i < 3 else 1.0)
        pts.append((clamp(x, px0 + pw * 0.05, px0 + pw * 0.95), clamp(y, py0 + ph * 0.06, py0 + ph * 0.94)))
    tq = s.rt[n] if len(s.rt) > n else s.all_in()
    searched = s.t - tq - 0.4
    for i, (x, y) in enumerate(pts):
        p = back_out(clamp((s.t - s.rt[i]) / 0.4))
        if p <= 0:
            continue
        near = i < 3
        dim = 0.45 if (searched > 0.6 and not near) else 1
        col = s.A if near and searched > 0.6 else (150, 165, 210)
        if near and searched > 0.6:
            glow_disc(s.fr, x, y, 22 * u, s.A, 0.7)
        disc(s.fr, x, y, 12 * u * p, col, dim)
        lw_ = lf.getlength(items[i]) + 24 * u
        right = (x < qx - 5 or x > px0 + pw * 0.8) and x - lw_ > s.x - 30
        if not right and x + lw_ > s.x + s.w + 40:
            right = True
        s.d.text((x + (-20 if right else 20) * u, y - 4 * u), items[i], font=lf, fill=rgba(TEXT, dim * clamp(p)),
                 anchor="rm" if right else "lm")
    if s.t >= tq:
        q = back_out(clamp((s.t - tq) / 0.45))
        if searched > 0:  # radar pulse
            for k in range(2):
                ph_ = ((searched * 0.8 + k * 0.5) % 1)
                rr = 30 * u + ph_ * side * 0.3
                s.d.ellipse((qx - rr, qy - rr, qx + rr, qy + rr), outline=rgba(s.B, 0.6 * (1 - ph_)), width=int(3 * u + 1))
        for i in range(min(3, n)):
            k = ease_io((searched - 0.3 - i * 0.25) / 0.45)
            if k > 0:
                x, y = pts[i]
                s.d.line((qx, qy, qx + (x - qx) * k, qy + (y - qy) * k), fill=rgba(s.A, 0.85), width=int(3 * u + 1))
                if k >= 1:
                    sim = 0.94 - 0.05 * i
                    mf = font(int(26 * u), True)
                    s.d.text((qx + (x - qx) * 0.5, qy + (y - qy) * 0.5 - 18 * u), f"{sim:.2f}", font=mf,
                             fill=rgba(s.A, 1), anchor="mm", stroke_width=3, stroke_fill=INK)
        glow_disc(s.fr, qx, qy, 34 * u, s.B, 0.9)
        disc(s.fr, qx, qy, 17 * u * q, s.B)
        qf, ql = fit(v["big"], "black", int(46 * u), int(24 * u), int(pw * 0.4), 1)
        box(s.fr, qx - qf.getlength(ql[0]) / 2 - 18 * u, qy + 30 * u, qf.getlength(ql[0]) + 36 * u, qf.size + 22 * u,
            s.B, clamp(q), rad=int(12 * u))
        text_c(s.d, qx, qy + 30 * u + (qf.size + 22 * u) / 2, ql, qf, INK, clamp(q))


def _fmt(val: float, ref: list[float], unit: str) -> str:
    if all(abs(x) <= 1 for x in ref) and unit.strip() != "%":
        s = f"{val:.2f}"
    elif all(float(x).is_integer() for x in ref):
        s = f"{int(round(val)):,}"
    else:
        s = f"{val:.1f}"
    return s + ("%" if unit.strip() == "%" else "")


def d_bars(s: S):
    v, u = s.v, s.u
    items, vals = v["items"][:6], (v["values"] + [0] * 6)[:len(v["items"][:6])]
    n = len(items)
    mx = max([abs(x) for x in vals] + [1e-9])
    best = vals.index(max(vals)) if vals else -1
    lw = s.w * (0.3 if not s.portrait else 0.34)
    rh = min(110 * u, s.h / n * 0.75)
    gap = (s.h - rh * n) / (n + 1)
    vf = font(int(min(44 * u, rh * 0.5)), "black")
    for i, (lab, val) in enumerate(zip(items, vals)):
        p = s.p(i, 0.45)
        if p <= 0:
            continue
        y = s.y + gap + i * (rh + gap)
        f, lines = fit(lab, True, int(min(42 * u, rh * 0.45)), int(20 * u), int(lw - 30 * u), 2)
        lh = f.size * 1.1
        for k, line in enumerate(lines):
            s.d.text((s.x + lw - 24 * u, y + rh / 2 - lh * len(lines) / 2 + lh * (k + 0.5)), line, font=f,
                     fill=rgba(TEXT, p), anchor="rm")
        g = ease_io((s.t - s.rt[i]) / 0.9)
        full = (s.w - lw - 170 * u) * abs(val) / mx
        col = s.A if i == best else mixc(s.B, CARD, 0.35)
        box(s.fr, s.x + lw, y, s.w - lw - 170 * u, rh, (24, 28, 50), p, rad=int(rh / 2))
        if full * g > 8:
            box(s.fr, s.x + lw, y, max(rh, full * g), rh, col, p, rad=int(rh / 2), outline=None)
            if i == best and g >= 1:
                box(s.fr, s.x + lw, y, max(rh, full), rh, col, 0.0, outline=col, glow=0.6)
        s.d.text((s.x + lw + max(rh, full * g) + 18 * u, y + rh / 2), _fmt(val * g, vals, v["sub"]), font=vf,
                 fill=rgba(s.A if i == best else TEXT, p), anchor="lm")


def d_chat(s: S):
    v, u = s.v, s.u
    msgs = v["items"][:4]
    bw = s.w * (0.72 if not s.portrait else 0.84)
    f = font(int(42 * u), False)
    pad = 28 * u
    layout = []
    for i, m in enumerate(msgs):
        lines = wrap(m, f, bw - 2 * pad)[:5]
        layout.append((lines, len(lines) * f.size * 1.25 + 2 * pad))
    gap = 34 * u
    total = sum(h for _, h in layout) + gap * (len(msgs) - 1)
    # scroll so the newest visible bubble stays on screen
    shown = [i for i in range(len(msgs)) if s.t >= s.rt[i] - 0.7]
    vis_h = sum(layout[i][1] for i in shown) + gap * max(0, len(shown) - 1)
    off = max(0, vis_h - s.h) if total > s.h else 0
    y = s.y + (max(0, s.h - total) / 2 if total <= s.h else 0) - off
    for i, (lines, h) in enumerate(layout):
        user = i % 2 == 0
        x = s.x + s.w - bw - 10 * u if user else s.x + 90 * u
        t0 = s.rt[i]
        if not user and t0 - 0.7 <= s.t < t0:  # typing dots
            box(s.fr, x, y, 150 * u, 80 * u, CARD, 1, outline=s.A, rad=int(30 * u))
            for k in range(3):
                b = 0.5 + 0.5 * math.sin(s.t * 9 - k * 0.9)
                disc(s.fr, x + 42 * u + k * 33 * u, y + 40 * u - b * 8 * u, 9 * u, s.A, 0.5 + 0.5 * b)
            disc(s.fr, x - 50 * u, y + 40 * u, 32 * u, s.A)
            text_c(s.d, x - 50 * u, y + 40 * u, ["AI"], font(int(26 * u), "black"), INK)
        p = s.p(i, 0.4)
        if p > 0:
            yy = y + (1 - p) * 30 * u
            if user:
                box(s.fr, x, yy, bw, h, mixc(CARD, s.B, 0.55), p, rad=int(30 * u))
            else:
                box(s.fr, x, yy, bw, h, CARD, p, outline=s.A, rad=int(30 * u), glow=0.4)
                disc(s.fr, x - 50 * u, yy + 40 * u, 32 * u, s.A, p)
                text_c(s.d, x - 50 * u, yy + 40 * u, ["AI"], font(int(26 * u), "black"), INK, p)
            chars = 10 ** 6 if user else int((s.t - t0) * 55)
            for k, line in enumerate(lines):
                part = line[:max(0, chars)]
                chars -= len(line) + 1
                s.d.text((x + pad, yy + pad + f.size * 1.25 * (k + 0.5)), part, font=f, fill=rgba(TEXT, p), anchor="lm")
        if s.t >= t0 - 0.7:
            y += h + gap


def d_stat(s: S):
    v, u = s.v, s.u
    raw = v["big"]
    m = re.search(r"(\d[\d,]*\.?\d*)", raw)
    R = min(s.w, s.h) * 0.36
    k = ease_out((s.t - 0.2) / 1.4)
    s.d.arc((s.cx - R, s.cy - R - 30 * u, s.cx + R, s.cy + R - 30 * u), 0, 360, fill=rgba((40, 46, 80), 1), width=int(14 * u))
    s.d.arc((s.cx - R, s.cy - R - 30 * u, s.cx + R, s.cy + R - 30 * u), -90, -90 + 300 * k, fill=rgba(s.A, 1), width=int(14 * u))
    a = math.radians(-90 + 300 * k)
    glow_disc(s.fr, s.cx + R * math.cos(a), s.cy - 30 * u + R * math.sin(a), 22 * u, s.A, 0.9 * (k > 0.02))
    if m:
        num = float(m.group(1).replace(",", ""))
        dec = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
        cur = num * k
        txt = raw[:m.start()] + (f"{cur:,.{dec}f}" if "," in m.group(1) else f"{cur:.{dec}f}") + raw[m.end():]
    else:
        txt = raw
    f, lines = fit(raw, "black", int(160 * u), int(60 * u), int(R * 1.7), 1)
    text_c(s.d, s.cx, s.cy - 30 * u, [txt], f, TEXT, ease_out(s.t / 0.3))
    if v["sub"]:
        fs, sl = fit(v["sub"], True, int(48 * u), int(26 * u), int(s.w * 0.85), 2)
        p = ease_out((s.t - 0.9) / 0.5)
        text_c(s.d, s.cx, s.cy + R + 10 * u + fs.size * len(sl) * 0.6 + (1 - p) * 20 * u, sl, fs, MUTED, p)


DRAW = {"title": d_title, "definition": d_definition, "bullets": d_bullets, "flow": d_flow, "cycle": d_cycle,
        "compare": d_compare, "network": d_network, "tokens": d_tokens, "vectors": d_vectors, "bars": d_bars,
        "chat": d_chat, "stat": d_stat}


def cue_labels(v: dict) -> list[str]:
    t = v["type"]
    if t == "compare":
        return v["items"][:4] + v["items2"][:4]
    if t == "vectors":
        return v["items"][:9] + [v["big"]]
    if t == "tokens":
        return v["items"][:12] or v["big"].split()[:12]
    if t in ("bullets", "flow", "cycle", "chat", "bars", "network"):
        return v["items"][:{"bullets": 5, "flow": 6, "cycle": 5, "chat": 4, "bars": 6, "network": 5}[t]]
    return []


# ======================================================================  frame furniture

def _heading(fr, d, text, x, y, maxw, accent, t, u, center=False):
    if not text:
        return 0
    f, lines = fit(text.upper(), "black", int(46 * u), int(26 * u), int(maxw), 1)
    p = ease_out(t / 0.5)
    tw = f.getlength(lines[0])
    x0 = x - tw / 2 if center else x
    d.text((x0, y), lines[0], font=f, fill=rgba(TEXT, p), anchor="lt")
    k = ease_out((t - 0.15) / 0.6)
    d.rectangle((x0, y + f.size * 1.2, x0 + min(tw, 140 * u) * k, y + f.size * 1.2 + 6 * u), fill=rgba(accent, 1))
    return f.size * 1.2 + 30 * u


@lru_cache(maxsize=8)
def _pill(text: str, size: int, fg: tuple, bg: tuple) -> Image.Image:
    f = font(size, True)
    w, h = int(f.getlength(text) + size * 1.4), int(size * 1.9)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    m = _rrect(w, h, h // 2)
    im.paste(bg + (255,), (0, 0, w, h), m)
    ImageDraw.Draw(im).text((w / 2, h / 2), text, font=f, fill=fg, anchor="mm")
    return im


def _captions(fr, d, words, t_rel, W, y, accent):
    """Big word-by-word captions for the Short: 1-3 words at a time, the spoken one highlighted."""
    if not words:
        return
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) == 3 or re.search(r"[.,!?;:]$", w[2]) or (len(cur) >= 2 and len(w[2]) > 9):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    now = None
    for c in chunks:
        if c[0][0] - 0.05 <= t_rel < (c[-1][1] + 0.25):
            now = c
    if now is None:
        return
    toks = [re.sub(r"[\"“”]", "", w[2]).upper() for w in now]
    f = font(84, "black")
    gap = f.getlength(" ")
    tw = sum(f.getlength(x) for x in toks) + gap * (len(toks) - 1)
    if tw > W - 100:
        f = font(int(84 * (W - 100) / tw), "black")
        gap = f.getlength(" ")
        tw = sum(f.getlength(x) for x in toks) + gap * (len(toks) - 1)
    x = W / 2 - tw / 2
    pop = ease_out((t_rel - now[0][0]) / 0.12)
    for w, tk in zip(now, toks):
        on = w[0] - 0.03 <= t_rel < w[1] + 0.05
        d.text((x, y - (1 - pop) * 14), tk, font=f, fill=(accent if on else (255, 255, 255)) + (255,), anchor="lm",
               stroke_width=7, stroke_fill=(0, 0, 0, 255))
        x += f.getlength(tk) + gap


# ======================================================================  scene render

def render_scene(spec: dict) -> str:
    """spec: out, W, H, mode ('long'|'short'), accent, seed, v (visual dict), dur, lead, speech,
    words (scene-relative), t0 (scene start in the whole video), total, chapter, chapter_no."""
    W, H, A = spec["W"], spec["H"], tuple(spec["accent"])
    v = {"heading": "", "big": "", "sub": "", "items": [], "items2": [], "values": [], **spec["v"]}
    short = spec["mode"] == "short"
    dur = spec["dur"]
    frames = int(round(dur * FPS))
    u = min(W, H) / 1080
    rt = cue_times(cue_labels(v), spec["words"], spec["lead"], spec["speech"], dur)
    if v["type"] == "vectors" and len(rt) == len(v["items"][:9]) + 1:  # query appears after the points
        rt[-1] = max(rt[-1], rt[-2] + 0.6)
    proc = subprocess.Popen([FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                             "-pix_fmt", "yuv420p", "-r", str(FPS), spec["out"]], stdin=subprocess.PIPE)
    wm = _pill(config.CHANNEL_NAME.upper(), int((30 if short else 22) * u), (255, 255, 255), (30, 34, 60))
    chap = _pill(f"{spec.get('chapter_no', 0):02d}  {spec.get('chapter', '').upper()}", int(24 * u), INK, A) if spec.get("chapter") else None
    for fi in range(frames):
        t = fi / FPS
        T = spec["t0"] + t
        fr = bg_frame(W, H, A, spec["seed"], T)
        d = ImageDraw.Draw(fr, "RGBA")
        if short:
            content = (50, 360, W - 100, 1000)
            top = _heading(fr, d, v["heading"], W / 2, 250, W - 120, A, t, u * 1.15, center=True) if v["type"] != "title" else 0
            rect = (content[0], content[1] + max(0, top - 90), content[2], content[3] - max(0, top - 90))
        else:
            top = _heading(fr, d, v["heading"], 120, 150, W - 240, A, t, u) if v["type"] != "title" else 0
            rect = (120, 150 + top, W - 240, H - 150 - top - 110)
        s = S(fr, rect, A, v, t, rt, dur, short)
        DRAW.get(v["type"], d_bullets)(s)
        # furniture
        if short:
            fr.paste(wm, (int(W / 2 - wm.width / 2), 120), wm)
            _captions(fr, d, spec["words"], t - spec["lead"], W, 1500, A)
            d.rectangle((0, H - 14, W * clamp(T / spec["total"]), H), fill=A + (255,))
        else:
            fr.paste(wm, (int(W - wm.width - 40 * u), int(H - wm.height - 34 * u)), wm)
            if chap:
                fr.paste(chap, (int(40 * u), int(36 * u)), chap)
            d.rectangle((0, H - 6, W * clamp(T / spec["total"]), H), fill=A + (255,))
        # soft fade between scenes (the backdrop itself is continuous)
        a = min(clamp(t / 0.22), clamp((dur - t) / 0.18))
        if a < 1:
            fr = Image.blend(bg_frame(W, H, A, spec["seed"], T), fr, a)
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed on {spec['out']}")
    return spec["out"]


def still(spec: dict, t: float, rect=None) -> Image.Image:
    """One finished-looking frame of a scene (for the thumbnail), without the frame furniture."""
    W, H, A = spec["W"], spec["H"], tuple(spec["accent"])
    v = {"heading": "", "big": "", "sub": "", "items": [], "items2": [], "values": [], **spec["v"]}
    labels = cue_labels(v)
    rt = [0.0] * len(labels)
    fr = bg_frame(W, H, A, spec["seed"], 0)
    rect = rect or ((50, 360, W - 100, 1000) if H > W else (120, 150, W - 240, H - 260))
    s = S(fr, rect, A, v, t, rt, t + 5, H > W)
    DRAW.get(v["type"], d_bullets)(s)
    return fr
