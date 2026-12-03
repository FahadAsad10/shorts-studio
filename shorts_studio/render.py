"""Render a storyboard into a vertical MP4 with Pillow and ffmpeg.

Every frame is a pure function of time, so any frame can be rendered on its own
(thumbnails, tests) and the video is identical on every run.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .audio import music_bed, write_wav
from .schema import Scene, Storyboard, scene_duration
from .styles import Theme, theme

FONT_DIR = resources.files("shorts_studio").joinpath("fonts")


@lru_cache(maxsize=64)
def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    name = "InterDisplay-ExtraBold.otf" if bold else "Inter-SemiBold.otf"
    return ImageFont.truetype(str(FONT_DIR.joinpath(name)), size)


def ffmpeg_exe() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def ease_out(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


# ----------------------------------------------------------------- timing
@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


def word_times(narration: str, start: float, end: float) -> list[Word]:
    """Spread words over [start, end] by length, like natural speech."""
    words = narration.split()
    if not words:
        return []
    weights = [len(w) + 2 + (3 if w[-1] in ",.;:!?" else 0) for w in words]
    total = sum(weights)
    out, t = [], start
    for w, wt in zip(words, weights, strict=True):
        d = (end - start) * wt / total
        out.append(Word(w, round(t, 3), round(t + d, 3)))
        t += d
    return out


def chunks(words: list[Word], size: int = 4) -> list[list[Word]]:
    groups, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= size or w.text[-1] in ",.;:!?…":
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


@dataclass
class Timeline:
    starts: list[float]
    durations: list[float]

    @property
    def total(self) -> float:
        return self.starts[-1] + self.durations[-1]

    def at(self, t: float) -> tuple[int, float]:
        for i, (s, d) in enumerate(zip(self.starts, self.durations, strict=True)):
            if t < s + d:
                return i, t - s
        return len(self.starts) - 1, self.durations[-1]


def timeline(board: Storyboard, durations: list[float] | None = None) -> Timeline:
    durs = durations or [scene_duration(s) for s in board.scenes]
    starts = [round(sum(durs[:i]), 3) for i in range(len(durs))]
    return Timeline(starts, durs)


def to_srt(board: Storyboard, tl: Timeline | None = None) -> str:
    tl = tl or timeline(board)

    def ts(x: float) -> str:
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    lines, n = [], 1
    for scene, s, d in zip(board.scenes, tl.starts, tl.durations, strict=True):
        for group in chunks(word_times(scene.narration, s + 0.15, s + d - 0.25)):
            lines.append(f"{n}\n{ts(group[0].start)} --> {ts(group[-1].end)}\n{' '.join(w.text for w in group)}\n")
            n += 1
    return "\n".join(lines)


# ---------------------------------------------------------------- drawing
def wrap(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def fit_font(
    draw, text: str, max_w: int, start: int, min_size: int, max_lines: int
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    size = start
    while size > min_size:
        f = font(size)
        lines = wrap(draw, text, f, max_w)
        if len(lines) <= max_lines and all(draw.textlength(li, font=f) <= max_w for li in lines):
            return f, lines
        size -= 4
    f = font(min_size)
    return f, wrap(draw, text, f, max_w)


def rgba(c: tuple[int, int, int], a: float) -> tuple[int, int, int, int]:
    return (c[0], c[1], c[2], int(max(0.0, min(1.0, a)) * 255))


STAT_RE = re.compile(r"^(?P<pre>[^\d]*)(?P<num>\d[\d,]*\.?\d*)(?P<post>.*)$")


def count_up(stat: str, p: float) -> str:
    m = STAT_RE.match(stat.strip())
    if not m:
        return stat
    raw = m.group("num").replace(",", "")
    value = float(raw)
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    shown = value * ease_out(p)
    num = f"{shown:,.{decimals}f}" if "," in m.group("num") else f"{shown:.{decimals}f}"
    return f"{m.group('pre')}{num}{m.group('post')}"


class Renderer:
    def __init__(
        self,
        board: Storyboard,
        width: int = 720,
        height: int = 1280,
        fps: int = 30,
        durations: list[float] | None = None,
    ) -> None:
        self.board = board
        self.w, self.h, self.fps = width, height, fps
        self.th: Theme = theme(board.style)
        self.tl = timeline(board, durations)
        self.s = width / 1080  # layout is designed at 1080 wide
        self._vignette = self._make_vignette()
        self._points = self._point_numbers()

    # background ---------------------------------------------------------
    def _make_vignette(self) -> np.ndarray:
        h, w = self.h // 4, self.w // 4
        y, x = np.mgrid[0:h, 0:w]
        d = np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2)
        return np.clip(1.15 - 0.45 * d**2, 0.35, 1.0)[..., None]

    def background(self, t: float) -> Image.Image:
        h, w = self.h // 4, self.w // 4
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        img = np.zeros((h, w, 3), np.float32) + np.array(self.th.base, np.float32)
        scene_i, _ = self.tl.at(t)
        for k, color in enumerate(self.th.orbs):
            phase = k * 2.1 + scene_i * 0.6
            cx = w * (0.5 + 0.38 * math.sin(t * 0.23 + phase))
            cy = h * (0.30 + 0.45 * ((k + 1) / 3) + 0.08 * math.cos(t * 0.31 + phase))
            r = w * (0.55 + 0.12 * math.sin(t * 0.4 + k))
            g = np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (r * r))[..., None]
            img += g * np.array(color, np.float32) * 0.42
        img = img * self._vignette
        small = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
        return small.resize((self.w, self.h), Image.BILINEAR).convert("RGBA")

    def _point_numbers(self) -> dict[int, int]:
        out, n = {}, 0
        for i, sc in enumerate(self.board.scenes):
            if sc.visual == "point":
                n += 1
                out[i] = n
        return out

    # one frame ----------------------------------------------------------
    def frame(self, t: float) -> Image.Image:
        bg = self.background(t)
        layer = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        i, lt = self.tl.at(t)
        scene = self.board.scenes[i]
        dur = self.tl.durations[i]
        fade_in = ease_out(lt / 0.35)
        fade_out = 1.0 if i == len(self.board.scenes) - 1 else min(1.0, (dur - lt) / 0.22)
        alpha = max(0.0, min(fade_in, fade_out))
        self._chrome(d, i, lt, dur)
        self._scene(d, scene, i, lt, alpha)
        self._captions(d, scene, i, lt, dur)
        return Image.alpha_composite(bg, layer).convert("RGB")

    def _chrome(self, d: ImageDraw.ImageDraw, i: int, lt: float, dur: float) -> None:
        s, th = self.s, self.th
        n = len(self.board.scenes)
        x0, top, gap = 54 * s, 60 * s, 10 * s
        seg = (self.w - 2 * x0 - gap * (n - 1)) / n
        for k in range(n):
            x = x0 + k * (seg + gap)
            d.rounded_rectangle([x, top, x + seg, top + 7 * s], radius=4 * s, fill=rgba(th.text, 0.22))
            p = 1.0 if k < i else (min(1.0, lt / dur) if k == i else 0.0)
            if p > 0:
                d.rounded_rectangle(
                    [x, top, x + max(7 * s, seg * p), top + 7 * s], radius=4 * s, fill=rgba(th.text, 0.9)
                )
        f = font(int(34 * s), bold=False)
        d.ellipse([x0, top + 34 * s, x0 + 46 * s, top + 80 * s], fill=rgba(th.accent, 0.95))
        d.text((x0 + 62 * s, top + 38 * s), self.board.handle, font=f, fill=rgba(th.text, 0.92))

    def _scene(self, d: ImageDraw.ImageDraw, sc: Scene, i: int, lt: float, a: float) -> None:
        s, th, w = self.s, self.th, self.w
        rise = (1 - ease_out(lt / 0.45)) * 60 * s
        max_w = int(w * 0.84)
        cx = w / 2
        if sc.visual == "stat" and sc.stat:
            f_head, lines = fit_font(d, sc.headline, max_w, int(64 * s), int(40 * s), 2)
            y = self.h * 0.25 + rise
            for li in lines:
                d.text((cx, y), li, font=f_head, fill=rgba(th.muted, a), anchor="ma")
                y += f_head.size * 1.15
            f_stat, _ = fit_font(d, sc.stat, max_w, int(250 * s), int(110 * s), 1)
            shown = count_up(sc.stat, lt / 0.9)
            d.text((cx + 4 * s, y + 34 * s), shown, font=f_stat, fill=rgba((0, 0, 0), a * 0.35), anchor="ma")
            d.text((cx, y + 30 * s), shown, font=f_stat, fill=rgba(th.accent, a), anchor="ma")
            return
        if sc.visual == "cta":
            f_head, lines = fit_font(d, sc.headline, max_w, int(104 * s), int(60 * s), 3)
            y = self.h * 0.30 + rise
            for li in lines:
                d.text((cx, y), li, font=f_head, fill=rgba(th.text, a), anchor="ma")
                y += f_head.size * 1.08
            pulse = 1 + 0.04 * math.sin(lt * 6)
            bw, bh = 400 * s * pulse, 104 * s * pulse
            by = y + 50 * s
            d.rounded_rectangle([cx - bw / 2, by, cx + bw / 2, by + bh], radius=bh / 2, fill=rgba(th.accent, a))
            d.text((cx, by + bh / 2), "Follow", font=font(int(46 * s)), fill=rgba(th.accent_text, a), anchor="mm")
            d.text(
                (cx, by + bh + 40 * s),
                self.board.handle,
                font=font(int(40 * s), False),
                fill=rgba(th.muted, a),
                anchor="ma",
            )
            return
        big = sc.visual == "title"
        f_head, lines = fit_font(d, sc.headline, max_w, int((128 if big else 104) * s), int(58 * s), 4)
        block_h = len(lines) * f_head.size * 1.08
        y = self.h * (0.36 if big else 0.34) - block_h / 2 + rise
        if sc.visual == "point":
            num = f"{self._points.get(i, 1):02d}"
            d.text((cx, y - 120 * s), num, font=font(int(76 * s)), fill=rgba(th.accent, a), anchor="ma")
        if sc.visual == "quote":
            d.text((cx, y - 170 * s), "“", font=font(int(220 * s)), fill=rgba(th.accent, a * 0.9), anchor="ma")
        for li in lines:
            d.text((cx + 3 * s, y + 4 * s), li, font=f_head, fill=rgba((0, 0, 0), a * 0.35), anchor="ma")
            d.text((cx, y), li, font=f_head, fill=rgba(th.text, a), anchor="ma")
            y += f_head.size * 1.08
        if big:
            bar = 220 * s * ease_out((lt - 0.2) / 0.5)
            d.rounded_rectangle(
                [cx - bar / 2, y + 26 * s, cx + bar / 2, y + 38 * s], radius=6 * s, fill=rgba(th.accent, a)
            )

    def _captions(self, d: ImageDraw.ImageDraw, sc: Scene, i: int, lt: float, dur: float) -> None:
        s, th = self.s, self.th
        words = word_times(sc.narration, 0.15, dur - 0.25)
        groups = chunks(words)
        active = next((g for g in groups if g[0].start <= lt < g[-1].end + 0.12), None)
        if active is None:
            return
        f = font(int(62 * s))
        emph = {e.lower().strip(",.!?") for e in sc.emphasis}
        texts = [w.text for w in active]
        space = d.textlength(" ", font=f) + 10 * s
        widths = [d.textlength(tx, font=f) for tx in texts]
        total = sum(widths) + space * (len(texts) - 1)
        if total > self.w * 0.9:  # long words: two lines
            f = font(int(50 * s))
            space = d.textlength(" ", font=f) + 10 * s
            widths = [d.textlength(tx, font=f) for tx in texts]
            total = sum(widths) + space * (len(texts) - 1)
        x = (self.w - total) / 2
        y = self.h * 0.64
        pop = ease_out((lt - active[0].start) / 0.18)
        y += (1 - pop) * 18 * s
        pad_x, pad_y = 11 * s, 10 * s
        for word, wd in zip(active, widths, strict=True):
            is_now = word.start <= lt < word.end
            key = word.text.lower().strip(',.!?;:…"')
            color = th.accent if key in emph else th.text
            if is_now:
                d.rounded_rectangle(
                    [x - pad_x, y - pad_y, x + wd + pad_x, y + f.size + pad_y * 0.6],
                    radius=14 * s,
                    fill=rgba(th.accent, 0.95),
                )
                color = th.accent_text
            else:
                d.text((x + 3 * s, y + 4 * s), word.text, font=f, fill=rgba((0, 0, 0), 0.55 * pop))
            d.text((x, y), word.text, font=f, fill=rgba(color, pop))
            x += wd + space

    # output -------------------------------------------------------------
    def render(self, out: str | Path, music: bool = True, voice_wav: str | Path | None = None, progress=None) -> Path:
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        total = self.tl.total
        n_frames = int(math.ceil(total * self.fps))
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "audio.wav"
            bed = music_bed(total, self.th, transitions=self.tl.starts[1:]) if music else np.zeros(int(total * 44100))
            if voice_wav is not None:
                from .audio import mix_voice

                bed = mix_voice(bed, voice_wav)
            write_wav(audio, bed)
            cmd = [
                ffmpeg_exe(), "-y", "-loglevel", "error",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.w}x{self.h}", "-r", str(self.fps), "-i", "-",
                "-i", str(audio),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out),
            ]  # fmt: skip
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            assert proc.stdin is not None
            try:
                for k in range(n_frames):
                    proc.stdin.write(self.frame(k / self.fps).tobytes())
                    if progress is not None:
                        progress(k + 1, n_frames)
            finally:
                proc.stdin.close()
                code = proc.wait()
            if code != 0:
                raise RuntimeError(f"ffmpeg failed with exit code {code}")
        return out
