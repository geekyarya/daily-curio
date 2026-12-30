"""Turn illustrated shots + narration into a finished video (landscape video or vertical Short).

Each shot is a still illustration brought to life with an eased camera move (Ken Burns), crossfades between
shots, subtle particle overlays (dust, embers, snow...), list-item title cards, an animated intro and an end card.
"""
from __future__ import annotations

import math
import random
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import audio
from .images import cover
from .script import Shot

ROOT = Path(__file__).resolve().parent.parent
FONTS = {"sans": (ROOT / "assets" / "fonts" / "Mukta-ExtraBold.ttf", ""),  # Hindi (Devanagari) + Latin
         "serif": (ROOT / "assets" / "fonts" / "Cinzel.ttf", "Black"),
         "heavy": (ROOT / "assets" / "fonts" / "Montserrat.ttf", "Black")}
FALLBACK_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]

XFADE = 0.7
PAD_IN, PAD_OUT, GAP, MIN_SHOT = 0.25, 0.3, 0.12, 3.0
CARD_SECONDS = 3.4


# ----------------------------------------------------------------------------- text

def font(size: int, family: str = "sans") -> ImageFont.FreeTypeFont:
    path, weight = FONTS[family]
    if path.exists():
        f = ImageFont.truetype(str(path), size)
        if weight:
            try:
                f.set_variation_by_name(weight)
            except Exception:  # noqa: BLE001
                pass
        return f
    for p in FALLBACK_FONTS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def wrap(text: str, fnt, max_w: int) -> list[str]:
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines, cur = [], ""
    for w in text.split():
        trial = f"{cur} {w}".strip()
        if d.textlength(trial, font=fnt) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def text_block(text: str, size: int, max_w: int, fill="#ffffff", stroke="#1b1408", family: str = "sans") -> Image.Image:
    """Bold outlined text with a soft shadow, as a transparent image."""
    fnt = font(size, family)
    lines = wrap(text, fnt, max_w)
    sw = max(4, size // 9)
    lh = int(size * 1.15)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    pad = sw * 5  # room for the outline + blurred shadow, so it never gets clipped into a visible box
    w = int(max(probe.textlength(l, font=fnt) for l in lines)) + pad * 2
    h = lh * (len(lines) - 1) + size + pad * 2 + size // 4
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ds, d = ImageDraw.Draw(shadow), ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        lw = d.textlength(l, font=fnt)
        x, y = (w - lw) / 2, pad + i * lh
        ds.text((x + sw, y + sw), l, font=fnt, fill=(0, 0, 0, 130), stroke_width=sw, stroke_fill=(0, 0, 0, 130))
        d.text((x, y), l, font=fnt, fill=fill, stroke_width=sw, stroke_fill=stroke)
    return Image.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(sw)), img)


def paste_scaled(frame: Image.Image, im: Image.Image, cx: float, cy: float, scale: float = 1.0) -> None:
    if scale <= 0.01:
        return
    if abs(scale - 1) > 0.01:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    frame.paste(im, (int(cx - im.width / 2), int(cy - im.height / 2)), im)


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def pop(x: float) -> float:
    """Scale curve for pop-in text: 0 -> slight overshoot -> 1."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    return ease(x) + 0.2 * math.sin(x * math.pi) * (1 - x)


# ----------------------------------------------------------------------------- particles

class Particles:
    COUNTS = {"snow": 70, "rain": 90, "leaves": 22, "petals": 26, "bubbles": 22, "sparkles": 30, "fireflies": 26,
              "dust": 55, "embers": 45}

    def __init__(self, kind: str, W: int, H: int, seed: int):
        self.kind, self.W, self.H = kind, W, H
        rnd = random.Random(seed)
        self.p = [(rnd.random(), rnd.random(), rnd.uniform(.6, 1.4), rnd.uniform(0, 6.28))
                  for _ in range(self.COUNTS.get(kind, 0))]
        self.sprites = self._sprites(kind, max(W, H) / 1920) if self.p else []

    @staticmethod
    def _sprites(kind: str, u: float) -> list[Image.Image]:
        out: list[Image.Image] = []

        def canvas(s):
            return Image.new("RGBA", (s, s), (0, 0, 0, 0))

        if kind == "snow":
            for r in (5, 7, 9):
                s = int(r * 4 * u) + 2
                im = canvas(s)
                ImageDraw.Draw(im).ellipse((s / 4, s / 4, 3 * s / 4, 3 * s / 4), fill=(255, 255, 255, 230))
                out.append(im.filter(ImageFilter.GaussianBlur(1)))
        elif kind == "rain":
            s = int(40 * u)
            im = Image.new("RGBA", (4, s), (0, 0, 0, 0))
            ImageDraw.Draw(im).line((2, 0, 2, s), fill=(200, 225, 255, 150), width=2)
            out.append(im)
        elif kind in ("leaves", "petals"):
            cols = ([(240, 140, 40), (220, 90, 40), (250, 190, 60)] if kind == "leaves"
                    else [(255, 182, 203), (255, 205, 220), (250, 160, 190)])
            for c in cols:
                s = int(34 * u)
                base = canvas(s)
                ImageDraw.Draw(base).ellipse((s * .15, s * .35, s * .85, s * .65), fill=c + (235,))
                out += [base.rotate(a, resample=Image.BILINEAR) for a in range(0, 180, 30)]
        elif kind == "bubbles":
            for r in (14, 20, 28):
                s = int(r * 2.4 * u)
                im = canvas(s)
                d = ImageDraw.Draw(im)
                d.ellipse((2, 2, s - 3, s - 3), outline=(255, 255, 255, 200), width=max(2, int(3 * u)), fill=(200, 235, 255, 40))
                d.ellipse((s * .25, s * .2, s * .42, s * .35), fill=(255, 255, 255, 220))
                out.append(im)
        elif kind == "sparkles":
            for r in (14, 20):
                s = int(r * 3 * u)
                im = canvas(s)
                c = s / 2
                ImageDraw.Draw(im).polygon([(c, 0), (c * 1.15, c * .85), (s, c), (c * 1.15, c * 1.15), (c, s),
                                            (c * .85, c * 1.15), (0, c), (c * .85, c * .85)], fill=(255, 245, 190, 255))
                out.append(im.filter(ImageFilter.GaussianBlur(0.6)))
        elif kind == "dust":
            for r in (3, 4, 6):
                s = int(r * 5 * u) + 2
                im = canvas(s)
                ImageDraw.Draw(im).ellipse((s * .3, s * .3, s * .7, s * .7), fill=(255, 240, 210, 150))
                out.append(im.filter(ImageFilter.GaussianBlur(s * .12)))
        elif kind == "embers":
            for r, c in ((4, (255, 170, 60)), (6, (255, 120, 40)), (5, (255, 210, 120))):
                s = int(r * 6 * u) + 2
                im = canvas(s)
                ImageDraw.Draw(im).ellipse((s * .32, s * .32, s * .68, s * .68), fill=c + (255,))
                out.append(im.filter(ImageFilter.GaussianBlur(s * .1)))
        elif kind == "fireflies":
            s = int(36 * u)
            im = canvas(s)
            ImageDraw.Draw(im).ellipse((s * .3, s * .3, s * .7, s * .7), fill=(255, 240, 140, 255))
            out.append(im.filter(ImageFilter.GaussianBlur(s * .12)))
        return out

    def draw(self, frame: Image.Image, t: float) -> None:
        W, H, k = self.W, self.H, self.kind
        for i, (x0, y0, sp, ph) in enumerate(self.p):
            spr = self.sprites[i % len(self.sprites)]
            scale = 1.0
            if k == "snow":
                x, y = x0 * W + math.sin(t * .8 * sp + ph) * 30, (y0 * H + t * 70 * sp) % (H + 40) - 20
            elif k == "rain":
                x, y = (x0 * W - t * 120) % W, (y0 * H + t * 900 * sp) % (H + 60) - 30
            elif k in ("leaves", "petals"):
                spr = self.sprites[(i * 6 + int(t * 4 * sp)) % len(self.sprites)]
                x = (x0 * W + t * 60 * sp + math.sin(t * 1.3 + ph) * 50) % (W + 60) - 30
                y = (y0 * H + t * 55 * sp) % (H + 60) - 30
            elif k == "bubbles":
                x, y = x0 * W + math.sin(t * 1.1 * sp + ph) * 25, H + 40 - ((1 - y0) * H + t * 80 * sp) % (H + 80)
            elif k == "sparkles":
                x, y = x0 * W, y0 * H * 0.8
                scale = max(0.0, math.sin(t * 2.2 * sp + ph)) ** 3
            elif k == "dust":
                x = (x0 * W + t * 14 * sp + math.sin(t * .5 + ph) * 40) % W
                y = (y0 * H - t * 9 * sp + math.cos(t * .4 + ph) * 30) % H
                scale = 0.6 + 0.4 * math.sin(t * 1.5 * sp + ph)
            elif k == "embers":
                x = x0 * W + math.sin(t * 1.7 * sp + ph) * 35
                y = H + 30 - ((1 - y0) * H + t * 140 * sp) % (H + 60)
                scale = 0.5 + 0.5 * abs(math.sin(t * 4 * sp + ph))
            elif k == "fireflies":
                x, y = x0 * W + math.sin(t * .4 * sp + ph) * 60, y0 * H * .85 + math.cos(t * .5 * sp + ph) * 40
                scale = 0.55 + 0.45 * math.sin(t * 3 * sp + ph)
            else:
                return
            paste_scaled(frame, spr, x, y, scale)


# ----------------------------------------------------------------------------- timeline

@dataclass
class Seg:
    start: float
    end: float
    speaker: str
    text: str


@dataclass
class Timeline:
    shots: list[tuple[float, float]] = field(default_factory=list)
    segs: list[Seg] = field(default_factory=list)
    intro: float = 0.0
    outro: float = 0.0
    duration: float = 0.0
    music: list[str] = field(default_factory=list)


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?।])\s+", text.strip())  # । = Hindi full stop (danda)
    return [p for p in parts if p.strip()]


_NARRATOR = None


def _pieces(text: str) -> list[tuple[str, float]]:
    """Split narration into sentence-sized lines, with the pause that follows each ("..." = dramatic beat)."""
    out = []
    beats = [b.strip() for b in re.split(r"\s*(?:\.\.\.|…)\s*", text.strip()) if b.strip()]
    for bi, b in enumerate(beats):
        ss = sentences(b)
        for si, x in enumerate(ss):
            last_of_beat = si == len(ss) - 1
            out.append((x, 0.5 if last_of_beat and bi < len(beats) - 1 else (0.22 if not last_of_beat else 0.0)))
    return out


def _parler_clips(shots, cfg, tag, log):
    """Voice the whole video with the realistic narrator in one go (batched). None -> fall back to edge-tts."""
    global _NARRATOR
    try:
        from .parler import Narrator
        speak = cfg.get("_speech", {}).get(tag) or [s.narration for s in shots]
        plan = []  # per shot: list of (caption text, spoken text, pause after)
        for shot, sp in zip(shots, speak):
            a, b = _pieces(shot.narration), _pieces(sp)
            if len(a) == len(b):
                plan.append([(x[0], y[0], x[1]) for x, y in zip(a, b)])
            else:  # sentence counts differ: speak it as one line, caption it whole
                plan.append([(shot.narration, sp.replace("...", ","), 0.0)])
        if _NARRATOR is None:
            n = cfg["narrator"]
            _NARRATOR = Narrator(n.get("speaker", "Aman"), n.get("batch", 6), log)
        items = [(spk, getattr(shot, "delivery", "normal")) for shot, lines in zip(shots, plan) for _, spk, _ in lines]
        clips = iter(_NARRATOR.synth_many(items))
        out = []
        for lines in plan:
            parts, sents, t = [], [], 0.0
            for cap, _, pause in lines:
                c = next(clips)
                sents.append((t, t + len(c) / audio.SR, cap))
                parts += [c, np.zeros(int(audio.SR * pause), np.float32)]
                t += len(c) / audio.SR + pause
            out.append((np.concatenate(parts), sents))
        return out
    except Exception as e:  # noqa: BLE001
        log(f"::warning::Realistic narrator failed ({e}); using the backup voice")
        return None


def record(shots: list[Shot], cfg: dict, work: Path, intro: float, outro: float, tag: str, log=print) -> tuple[Timeline, Path]:
    """Voice every sentence of narration and lay the shots out on a timeline."""
    voice_cfg = cfg["narrator_voice"]
    sr = audio.SR
    tl = Timeline(intro=intro, outro=outro)
    chunks: list[np.ndarray] = []
    n = 0  # samples so far, so timings match the audio exactly

    def add(x: np.ndarray):
        nonlocal n
        chunks.append(x)
        n += len(x)

    def silence(sec: float):
        add(np.zeros(int(sr * sec), np.float32))

    pre = _parler_clips(shots, cfg, tag, log) if cfg.get("narrator", {}).get("engine") == "parler" else None
    silence(intro)
    idx = 0
    for shot_i, shot in enumerate(shots):
        s0 = n / sr
        style = cfg.get("delivery_styles", {}).get(getattr(shot, "delivery", "normal"), {})
        v = dict(voice_cfg, **{k: style[k] for k in ("rate", "pitch") if k in style})
        silence(PAD_IN + style.get("pause_before", 0.0))
        if pre is not None:
            clip, sents = pre[shot_i]
        else:
            clip, sents = audio.tts_passage(shot.narration, v, work, f"{tag}{idx:03d}", log)
        idx += 1
        t0 = n / sr
        add(clip)
        for a, b, text in sents:  # caption timings straight from the voice engine
            tl.segs.append(Seg(t0 + a, t0 + min(b, len(clip) / sr), "narrator", text))
        silence(PAD_OUT + style.get("pause_after", 0.0))
        if n / sr - s0 < MIN_SHOT:
            silence(MIN_SHOT - (n / sr - s0))
        tl.shots.append((s0, n / sr))
    silence(outro)
    voice = np.concatenate(chunks)
    tl.duration = len(voice) / sr
    path = work / f"{tag}_voice.wav"
    audio.write_wav(path, voice * 0.95)
    log(f"  {tag}: {len(tl.segs)} sentences, {tl.duration:.1f}s")
    return tl, path


def write_srt(tl: Timeline, path: Path) -> None:
    def ts(x: float) -> str:
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    path.write_text("\n".join(f"{i}\n{ts(s.start)} --> {ts(s.end)}\n{s.text}\n" for i, s in enumerate(tl.segs, 1)))


# ----------------------------------------------------------------------------- captions

YELLOW = (255, 214, 0)


def caption_chunks(segs: list[Seg], max_chars: int = 26) -> list[tuple[float, float, str]]:
    """Split each sentence into short word groups, timed in proportion to their length."""
    out = []
    for s in segs:
        words = s.text.split()
        groups, cur = [], []
        for w in words:
            if cur and len(" ".join(cur + [w])) > max_chars:
                groups.append(cur)
                cur = []
            cur.append(w)
        if cur:
            groups.append(cur)
        total = sum(len(" ".join(g)) + 1 for g in groups) or 1
        t = s.start
        for g in groups:
            d = (s.end - s.start) * (len(" ".join(g)) + 1) / total
            out.append((t, t + d, " ".join(g)))
            t += d
    return out


def is_key(word: str) -> bool:
    """Highlight numbers and English words (names, brands, units) like popular Hindi explainer channels."""
    w = word.strip(".,!?।:;\"'()")
    return any(c.isdigit() for c in w) or (sum(c.isascii() and c.isalpha() for c in w) >= 2)


def caption_image(text: str, size: int) -> Image.Image:
    fnt = font(size)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    space = probe.textlength(" ", font=fnt)
    words = text.split()
    widths = [probe.textlength(w, font=fnt) for w in words]
    pad, sw = int(size * 0.28), max(3, size // 10)
    keys = [is_key(w) for w in words]
    W = int(sum(widths) + space * len(words) + pad * 2 * sum(keys) + sw * 6)
    H = int(size * 1.75)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = sw * 2
    for w, ww, key in zip(words, widths, keys):
        y = (H - size * 1.25) / 2
        if key:
            d.rounded_rectangle((x, y - size * 0.02, x + ww + pad * 2, y + size * 1.3), radius=int(size * 0.18),
                                fill=YELLOW + (255,))
            d.text((x + pad, y), w, font=fnt, fill=(15, 12, 8))
            x += ww + pad * 2 + space
        else:
            d.text((x, y), w, font=fnt, fill="white", stroke_width=sw, stroke_fill=(10, 8, 6))
            x += ww + space
    return img.crop((0, 0, int(x + sw * 2), H))


def chapter_card(text: str, W: int, H: int) -> Image.Image:
    """Big centred white title with a yellow underline."""
    size = int(min(W, H) * 0.085)
    tb = text_block(text, size, int(W * 0.86), fill="white", stroke="#0b0805")
    bar_w, bar_h = int(min(tb.width * 0.55, W * 0.5)), max(6, size // 9)
    img = Image.new("RGBA", (tb.width, tb.height + bar_h * 3), (0, 0, 0, 0))
    img.paste(tb, (0, 0), tb)
    ImageDraw.Draw(img).rounded_rectangle(((tb.width - bar_w) // 2, tb.height - bar_h, (tb.width + bar_w) // 2,
                                          tb.height), radius=bar_h // 2, fill=YELLOW + (255,))
    return img


# ----------------------------------------------------------------------------- film

CLIP_EXTS = {".mp4", ".mov", ".webm", ".m4v"}


def grade(img: Image.Image) -> Image.Image:
    """Cinematic 'mystery' grade for stills: a little less colour, more contrast, cool shadows."""
    from PIL import ImageEnhance
    img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(0.85)).enhance(1.07)
    return Image.blend(img, Image.new("RGB", img.size, (18, 32, 52)), 0.07)


CLIP_GRADE = "eq=saturation=0.85:contrast=1.07,colorbalance=bs=0.05:bm=0.02:rs=-0.02"


class Clip:
    """Streams a stock-footage clip as frames for one shot (decoded on demand, so memory stays small)."""

    def __init__(self, path: Path, W: int, H: int, fps: int, t0: float, need: float):
        self.path, self.W, self.H, self.fps, self.t0, self.need = path, W, H, fps, t0, need
        self.proc = None
        self.idx = -1
        self.last: Image.Image | None = None

    def _open(self):
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(self.path)], capture_output=True, text=True).stdout.strip() or 0) or 1.0
        slow = min(max(self.need / dur, 1.0), 1.5)  # stretch short clips a little before looping them
        vf = (f"setpts={slow:.3f}*PTS,fps={self.fps},scale={self.W}:{self.H}:force_original_aspect_ratio=increase,"
              f"crop={self.W}:{self.H},{CLIP_GRADE}")
        self.proc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-stream_loop", "-1", "-i", str(self.path),
                                      "-vf", vf, "-t", f"{self.need:.2f}", "-an", "-f", "rawvideo",
                                      "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)

    def frame(self, t: float) -> Image.Image:
        if self.proc is None:
            self._open()
        k = max(0, int((t - self.t0) * self.fps))
        size = self.W * self.H * 3
        while self.idx < k:
            buf = self.proc.stdout.read(size)
            if len(buf) < size:
                break
            self.last = Image.frombytes("RGB", (self.W, self.H), buf)
            self.idx += 1
        return (self.last or Image.new("RGB", (self.W, self.H))).copy()

    def poster(self) -> Image.Image:
        out = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", "1", "-i", str(self.path), "-frames:v", "1",
                              "-vf", f"scale={self.W}:{self.H}:force_original_aspect_ratio=increase,crop={self.W}:{self.H},"
                              f"{CLIP_GRADE}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(out) >= self.W * self.H * 3:
            return Image.frombytes("RGB", (self.W, self.H), out[: self.W * self.H * 3])
        return Image.new("RGB", (self.W, self.H))

    def close(self):
        if self.proc:
            self.proc.kill()


def vignette(W: int, H: int, strength: int = 120) -> Image.Image:
    m = Image.radial_gradient("L").resize((W, H), Image.BILINEAR).point(lambda v: int(max(0, v - 90) / 165 * strength))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    out.putalpha(m)
    return out


class Film:
    def __init__(self, shots: list[Shot], images: list[Path], tl: Timeline, size: tuple[int, int], fps: int,
                 title: str, channel: str, end_line: str, title_image: Path | None, captions: bool, seed: int,
                 thanks: str = "Thanks for watching!"):
        self.tl, self.fps = tl, fps
        self.W, self.H = size
        self.portrait = self.H > self.W
        self.captions = captions
        self.src = []
        for i, p in enumerate(images):
            if Path(p).suffix.lower() in CLIP_EXTS:  # real footage
                a, b = tl.shots[i]
                last = i == len(images) - 1
                self.src.append(Clip(Path(p), self.W, self.H, fps, a - XFADE / 2, (b - a) + XFADE + (tl.outro + 1 if last else 0)))
            else:
                self.src.append(grade(self._prep(p, 1.16)))  # headroom for camera moves
        self.fx = [Particles("none" if isinstance(self.src[i], Clip) else s.effect, self.W, self.H, seed + i)
                   for i, s in enumerate(shots)]
        self.vig = vignette(self.W, self.H)
        rnd = random.Random(seed)
        self.moves = [s.camera if s.camera != "still" else rnd.choice(["zoom_in", "zoom_out"]) for s in shots]
        maxw = int(self.W * 0.86)
        big = int(self.H * 0.1) if not self.portrait else int(self.W * 0.085)
        self.title_img = text_block(title, big, maxw)
        self.channel_img = text_block(channel.upper(), int(big * 0.5), maxw, fill="#ffd34d", family="serif")
        self.end_img = text_block(thanks, int(big * 1.1), maxw, fill="#ffd34d")
        self.lesson_img = text_block(end_line, int(big * 0.55), maxw)
        self.cards = {i: chapter_card(s.card, self.W, self.H) for i, s in enumerate(shots) if s.card}
        self.dim = Image.new("RGB", (self.W, self.H), (0, 0, 0))
        self.chunks = caption_chunks(tl.segs)
        # second camera angle per shot: a close-up on a random part of the picture (a "cut" mid-shot)
        self.close = [(rnd.uniform(.3, .7), rnd.uniform(.3, .6), rnd.uniform(1.3, 1.45)) for _ in shots]
        self.mark = self._watermark(channel)
        first = self.src[0].poster() if isinstance(self.src[0], Clip) else self.src[0]
        self.title_bg = grade(self._prep(title_image, 1.12)) if title_image else cover(first, (int(self.W * 1.12), int(self.H * 1.12)))
        last = self.src[-1].poster() if isinstance(self.src[-1], Clip) else self.src[-1].resize((self.W, self.H), Image.BILINEAR)
        self.end_bg = Image.blend(last.filter(ImageFilter.GaussianBlur(14)), Image.new("RGB", last.size, "#120c06"), 0.45)
        self.cap_cache: dict[int, Image.Image] = {}

    def _watermark(self, channel: str) -> Image.Image:
        size = int(min(self.W, self.H) * 0.03)
        tb = text_block(channel, size, self.W, fill="white", stroke="#0b0805")
        icon_p = ROOT / "assets" / "branding" / "profile.png"
        if not icon_p.exists():
            return tb
        ic = Image.open(icon_p).convert("RGBA").resize((int(size * 1.6), int(size * 1.6)), Image.LANCZOS)
        m = Image.new("L", ic.size, 0)
        ImageDraw.Draw(m).ellipse((0, 0, ic.width - 1, ic.height - 1), fill=255)
        ic.putalpha(m)
        out = Image.new("RGBA", (ic.width + tb.width, max(ic.height, tb.height)), (0, 0, 0, 0))
        out.paste(ic, (0, (out.height - ic.height) // 2), ic)
        out.paste(tb, (ic.width - size // 3, (out.height - tb.height) // 2), tb)
        a = out.getchannel("A").point(lambda v: int(v * 0.85))
        out.putalpha(a)
        return out

    def _prep(self, path: Path, over: float) -> Image.Image:
        img = cover(Image.open(path).convert("RGB"), (int(self.W * over), int(self.H * over)))
        return img.filter(ImageFilter.UnsharpMask(radius=1.4, percent=55, threshold=2))  # crisp after upscaling

    @property
    def scale_args(self) -> list[str]:
        """Upscale landscape videos to 1440p on encode: YouTube gives 1440p uploads its higher-quality VP9/AV1
        encodes, which look noticeably sharper even for 1080p viewers."""
        h = getattr(self, "upload_height", 0)
        if self.portrait or not h or h <= self.H:
            return []
        return ["-vf", f"scale={h * 16 // 9}:{h}:flags=lanczos"]

    def _camera(self, img: Image.Image, move: str, p: float) -> Image.Image:
        sw, sh = img.size
        e = ease(p)
        zmax = sw / self.W
        if move == "zoom_in":
            z, fx, fy = 1 + (zmax - 1) * e, .5, .45
        elif move == "zoom_out":
            z, fx, fy = zmax - (zmax - 1) * e, .5, .45
        else:
            z = zmax
            fx, fy = {"pan_left": (1 - e, .5), "pan_right": (e, .5),
                      "pan_up": (.5, 1 - e), "pan_down": (.5, e)}.get(move, (.5, .5))
        bw, bh = sw / z, sh / z
        x0, y0 = (sw - bw) * fx, (sh - bh) * fy
        return img.resize((self.W, self.H), Image.BILINEAR, box=(x0, y0, x0 + bw, y0 + bh))

    def _close_up(self, i: int, p: float) -> Image.Image:
        img = self.src[i]
        sw, sh = img.size
        cx, cy, z = self.close[i]
        z = (sw / self.W) * (z + 0.08 * ease(p))
        bw, bh = sw / z, sh / z
        x0 = min(max(cx * sw - bw / 2, 0), sw - bw)
        y0 = min(max(cy * sh - bh / 2, 0), sh - bh)
        return img.resize((self.W, self.H), Image.BILINEAR, box=(x0, y0, x0 + bw, y0 + bh))

    def _shot_frame(self, i: int, t: float) -> Image.Image:
        a, b = self.tl.shots[i]
        d = b - a
        if isinstance(self.src[i], Clip):
            return self.src[i].frame(t)
        if d > 7.0:  # long shot: wide move for the first part, then cut to a close-up
            cut = a + d * 0.55
            if t < cut:
                f = self._camera(self.src[i], self.moves[i], (t - a + XFADE / 2) / (cut - a + XFADE / 2))
            else:
                f = self._close_up(i, (t - cut) / (b - cut + XFADE / 2))
        else:
            p = (t - a + XFADE / 2) / (d + XFADE)  # keep moving through the crossfades
            f = self._camera(self.src[i], self.moves[i], p)
        self.fx[i].draw(f, t)
        return f

    def _caption(self, idx: int) -> Image.Image:
        if idx not in self.cap_cache:
            size = int(min(self.W, self.H) * (0.066 if self.portrait else 0.058))
            img = caption_image(self.chunks[idx][2], size)
            if img.width > self.W * 0.94:
                img = img.resize((int(self.W * 0.94), int(img.height * self.W * 0.94 / img.width)), Image.LANCZOS)
            self.cap_cache[idx] = img
        return self.cap_cache[idx]

    def frame(self, fi: int) -> Image.Image:
        t = fi / self.fps
        tl = self.tl
        if t < tl.intro:
            return self._fade(self._title_frame(t), t)
        if t >= tl.duration - tl.outro:
            s = tl.duration - tl.outro
            f = self.end_bg.copy()
            y = self.H * 0.38
            paste_scaled(f, self.end_img, self.W / 2, y, pop((t - s - 0.2) / 0.6))
            paste_scaled(f, self.lesson_img, self.W / 2, y + (self.end_img.height + self.lesson_img.height) / 2, pop((t - s - 0.9) / 0.6))
            xa = (t - s) / 0.5
            if xa < 1:  # dissolve from the last shot into the end card
                f = Image.blend(self._shot_frame(len(self.src) - 1, t), f, xa)
            return self._fade(f, t)

        i = next((k for k, (a, b) in enumerate(tl.shots) if a <= t < b), len(tl.shots) - 1)
        a, b = tl.shots[i]
        f = self._shot_frame(i, t)
        if i > 0 and t - a < XFADE / 2:
            f = Image.blend(self._shot_frame(i - 1, t), f, 0.5 + (t - a) / XFADE)
        elif i < len(tl.shots) - 1 and b - t < XFADE / 2:
            f = Image.blend(f, self._shot_frame(i + 1, t), 0.5 - (b - t) / XFADE)
        if tl.intro and i == 0 and t - a < XFADE:  # dissolve from the title card into the first shot
            f = Image.blend(self._title_frame(t), f, (t - a) / XFADE)
        f.paste(self.vig, (0, 0), self.vig)
        card_on = i in self.cards and t - a < CARD_SECONDS
        if card_on:  # list item / chapter title, centred
            k = max(0.0, min(1.0, (t - a) / 0.3, (CARD_SECONDS - (t - a)) / 0.35))
            f = Image.blend(f, self.dim, 0.35 * k)
            paste_scaled(f, self.cards[i], self.W / 2, self.H * (0.42 if self.portrait else 0.45),
                         pop((t - a) / 0.45) * (1 if t - a < 1 else k))
        if tl.intro == 0 and t < 3.0:  # cold open: title over the opening shot (no title card delay)
            paste_scaled(f, self.title_img, self.W / 2, self.H * 0.17, pop(t / 0.6) * min(1.0, (3 - t) / 0.4))
        if self.captions and not card_on:
            cur = next((k for k, c in enumerate(self.chunks) if c[0] <= t < c[1]), None)
            if cur is not None:
                cap = self._caption(cur)
                f.paste(cap, ((self.W - cap.width) // 2, int(self.H * (0.74 if self.portrait else 0.93)) - cap.height), cap)
        m = self.mark
        f.paste(m, (int(self.W * 0.02), int(self.H * (0.03 if self.portrait else 0.035))), m)
        return self._fade(f, t)

    def _title_frame(self, t: float) -> Image.Image:
        p = t / (self.tl.intro + XFADE)
        f = Image.blend(self._camera(self.title_bg, "zoom_in", p), Image.new("RGB", (self.W, self.H)), 0.15)
        y1 = self.H * 0.15
        paste_scaled(f, self.channel_img, self.W / 2, y1, pop((t - 0.2) / 0.6))
        paste_scaled(f, self.title_img, self.W / 2, y1 + (self.channel_img.height + self.title_img.height) / 2,
                     pop((t - 0.6) / 0.7))
        return f

    def _fade(self, f: Image.Image, t: float) -> Image.Image:
        k = min(1.0, t / 0.5, (self.tl.duration - t) / 0.8)
        return f if k >= 1 else Image.blend(Image.new("RGB", f.size), f, max(0.0, k))

    def encode(self, audio_path: Path, out: Path, log=print) -> None:
        proc = subprocess.Popen([
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.W}x{self.H}", "-r", str(self.fps), "-i", "-",
            "-i", str(audio_path),
            *self.scale_args,
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-profile:v", "high", "-pix_fmt", "yuv420p",
            "-g", str(self.fps * 2), "-bf", "2", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(out)],
            stdin=subprocess.PIPE)
        total = int(self.tl.duration * self.fps)
        for fi in range(total):
            proc.stdin.write(self.frame(fi).tobytes())
            if fi % (self.fps * 30) == 0:
                log(f"    frame {fi}/{total}")
        proc.stdin.close()
        for c in self.src:
            if isinstance(c, Clip):
                c.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed")


def make_video(shots, images, cfg, work: Path, out: Path, *, portrait: bool, title: str, end_line: str,
               title_image: Path | None, seed: int, tag: str, log=print) -> Timeline:
    size = (1080, 1920) if portrait else (1920, 1080)
    intro, outro = (0.0, 2.0) if portrait else (0.0, 5.0)  # start straight on the hook
    tl, voice = record(shots, cfg, work, intro, outro, tag, log)
    mixed = work / f"{tag}_mix.wav"
    events = [(max(0.0, tl.shots[i][0] - 0.35), "whoosh") for i, s in enumerate(shots) if s.card]
    events.append((max(0.0, tl.duration - tl.outro - 0.1), "impact"))  # land the ending
    sfx = audio.sfx_track(events, tl.duration, work / f"{tag}_sfx.wav")
    tl.music = audio.mix(voice, mixed, tl.duration, seed, ROOT / "assets" / "music", sfx_wav=sfx)
    film = Film(shots, images, tl, size, cfg["fps"], title, cfg["channel_name"], end_line, title_image,
                portrait or cfg.get("burn_captions", False), seed, cfg.get("ui", {}).get("thanks", "Thanks for watching!"))
    film.upload_height = cfg.get("upload_height", 0)
    log(f"  rendering {tag} ({tl.duration:.0f}s)")
    film.encode(mixed, out, log)
    return tl


def _torn_rect(w: int, h: int, color, seed: int) -> Image.Image:
    """A rectangle with brush-stroke / torn-paper ends."""
    rnd = random.Random(seed)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pts = [(0, 0)]
    for x in range(0, w + 1, max(8, w // 60)):
        pts.append((x, rnd.randint(0, max(2, h // 12))))
    for y in range(0, h + 1, max(6, h // 10)):
        pts.append((w - rnd.randint(0, max(4, h // 5)), y))
    for x in range(w, -1, -max(8, w // 60)):
        pts.append((x, h - rnd.randint(0, max(2, h // 12))))
    for y in range(h, -1, -max(6, h // 10)):
        pts.append((rnd.randint(0, max(4, h // 5)), y))
    ImageDraw.Draw(img).polygon(pts, fill=color)
    return img


def thumbnail(image: Path, text: str, out: Path) -> None:
    """Explainer-style thumbnail: vivid image + torn two-tone headline banner (white/red + yellow/black)."""
    from PIL import ImageEnhance
    img = cover(Image.open(image).convert("RGB"), (1280, 720))
    img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.3)).enhance(1.12)
    words = text.split()
    if not words:
        img.save(out, quality=92)
        return
    k = max(1, len(words) // 2)
    parts = [(" ".join(words[:k]), (255, 255, 255, 255), (214, 25, 25)), (" ".join(words[k:]), YELLOW + (255,), (10, 8, 6))]
    parts = [p for p in parts if p[0]]
    size, h = 104, 150
    fnt = font(size)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    widths = [int(probe.textlength(p[0], font=fnt)) + 70 for p in parts]
    scale = min(1.0, 1220 / sum(widths))
    if scale < 1:
        size, h = int(size * scale), int(h * scale)
        fnt = font(size)
        widths = [int(probe.textlength(p[0], font=fnt)) + int(70 * scale) for p in parts]
    banner = Image.new("RGBA", (sum(widths) + 20, h + 20), (0, 0, 0, 0))
    x = 10
    for n, ((txt, bg, fg), w) in enumerate(zip(parts, widths)):
        seg = _torn_rect(w + 14, h, bg, seed=n + len(txt))
        d = ImageDraw.Draw(seg)
        tw = probe.textlength(txt, font=fnt)
        d.text(((w + 14 - tw) / 2, (h - size * 1.25) / 2), txt, font=fnt, fill=fg,
               stroke_width=2 if fg == (10, 8, 6) else 0, stroke_fill=fg)
        banner.paste(seg, (x, 10), seg)
        x += w
    shadow = Image.new("RGBA", banner.size, (0, 0, 0, 0))
    shadow.putalpha(banner.getchannel("A").point(lambda v: int(v * 0.6)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(8))
    bx = (1280 - banner.width) // 2
    img.paste((0, 0, 0), (bx + 6, 22), shadow)
    img.paste(banner, (bx, 16), banner)
    ImageDraw.Draw(img).rectangle((bx + 20, 16 + banner.height - 4, bx + banner.width - 20, 16 + banner.height + 2),
                                  fill=(214, 25, 25))
    img.save(out, quality=92)


def _fit_font(text: str, max_w: int, start: int, family: str = "sans") -> ImageFont.FreeTypeFont:
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    size = start
    while size > 40 and probe.textlength(text, font=font(size, family)) > max_w:
        size -= 4
    return font(size, family)


def thumbnail_mystery(image: Path, text: str, out: Path) -> None:
    """Mystery-channel thumbnail: dramatic image, dark left side, huge 2-line headline, glowing red arrow."""
    from PIL import ImageEnhance
    W, H = 1280, 720
    img = cover(Image.open(image).convert("RGB"), (W, H))
    img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.12)).enhance(1.15)
    shade = Image.linear_gradient("L").rotate(-90, expand=True).resize((W, H))
    shade = shade.point(lambda v: int(max(0, v - 40) * 0.95))  # dark on the left, clear on the right
    img.paste(Image.new("RGB", (W, H), (6, 6, 10)), (0, 0), shade)

    words = text.split()
    if not words:
        img.save(out, quality=93)
        return
    k = max(1, round(len(words) / 2))
    lines = [" ".join(words[:k]), " ".join(words[k:])] if len(words) > 1 else [text]
    lines = [l for l in lines if l]
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    y = H * 0.5 - len(lines) * 88
    for n, line in enumerate(lines):
        fnt = _fit_font(line, 700, 168)
        d.text((44, y), line, font=fnt, fill=(255, 212, 0) if n == 0 else (255, 255, 255),
               stroke_width=12, stroke_fill=(0, 0, 0))
        y += fnt.size * 1.12
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow.putalpha(layer.getchannel("A").filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.8)))
    img.paste((0, 0, 0), (8, 10), shadow)

    # glowing red arrow pointing from the headline towards the subject on the right
    arrow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    a = ImageDraw.Draw(arrow)
    x0, y0, x1, y1 = 760, H * 0.70, 980, H * 0.50
    a.line((x0, y0, x1, y1), fill=(235, 20, 20, 255), width=26)
    ang = math.atan2(y1 - y0, x1 - x0)
    tip = (x1 + 34 * math.cos(ang), y1 + 34 * math.sin(ang))
    left = (x1 + 30 * math.cos(ang + 2.4), y1 + 30 * math.sin(ang + 2.4))
    right = (x1 + 30 * math.cos(ang - 2.4), y1 + 30 * math.sin(ang - 2.4))
    a.polygon([tip, left, right], fill=(235, 20, 20, 255))
    glow = arrow.filter(ImageFilter.GaussianBlur(12))
    img.paste((255, 40, 40), (0, 0), glow.getchannel("A").point(lambda v: int(v * 0.9)))
    img.paste(arrow, (0, 0), arrow)
    img.paste(layer, (0, 0), layer)
    img.save(out, quality=93)


def thumbnail_documentary(image: Path, text: str, out: Path) -> None:
    """Documentary-channel thumbnail: glowing cinematic scene, headline at the bottom in two lines,
    a white set-up line over a huge neon-green punch line (text given as "SET-UP | PUNCH")."""
    from PIL import ImageEnhance
    W, H = 1280, 720
    img = cover(Image.open(image).convert("RGB"), (W, H))
    img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.15)).enhance(1.12)
    grad = Image.linear_gradient("L").resize((W, H)).point(lambda v: int(max(0, v - 110) / 145 * 235))
    img.paste(Image.new("RGB", (W, H), (0, 0, 0)), (0, 0), grad)  # darken the bottom for the headline

    if "|" in text:
        top, punch = [t.strip() for t in text.split("|", 1)]
    else:
        words = text.split()
        top, punch = " ".join(words[:-1]), (words[-1] if words else "")
    top, punch = top.upper(), punch.upper()
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f2 = _fit_font(punch, 1180, 190, "heavy")
    f1 = _fit_font(top, 1100, min(96, int(f2.size * 0.62)), "heavy")
    y2 = H - 40 - f2.size * 1.02
    y1 = y2 - f1.size * 1.02
    for txt, fnt, y, fill, sw in ((top, f1, y1, (255, 255, 255), 7), (punch, f2, y2, (57, 255, 20), 10)):
        if not txt:
            continue
        w = d.textlength(txt, font=fnt)
        d.text(((W - w) / 2, y), txt, font=fnt, fill=fill, stroke_width=sw, stroke_fill=(0, 0, 0))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    glow.putalpha(layer.getchannel("A").filter(ImageFilter.GaussianBlur(16)).point(lambda v: int(v * 0.85)))
    img.paste((0, 0, 0), (0, 6), glow)
    img.paste(layer, (0, 0), layer)
    img.save(out, quality=93)
