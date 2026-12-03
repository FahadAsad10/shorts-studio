"""Repurpose: find the best short clips in a long video's transcript, then cut them to 9:16.

find_clips_offline() scores every 20-60 s window of the transcript with simple signals
(a hook in the first line, numbers, a complete ending, a good length). ClaudeClipPicker
asks Claude to choose instead. render_clip() cuts the clip, reframes it vertically over a
blurred copy of itself and burns in word-by-word captions.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

from .render import chunks, ease_out, ffmpeg_exe, font, rgba, word_times
from .styles import theme


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


TS = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")


def parse_srt(text: str) -> list[Cue]:
    cues = []
    for block in re.split(r"\n\s*\n", text.strip().replace("\r\n", "\n")):
        lines = [ln for ln in block.strip().split("\n") if ln.strip()]
        for k, line in enumerate(lines):
            m = TS.search(line)
            if m:
                g = [int(x) for x in m.groups()]
                start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                body = " ".join(lines[k + 1 :]).strip()
                if body:
                    cues.append(Cue(start, end, re.sub(r"<[^>]+>", "", body)))
                break
    return cues


class ClipPick(BaseModel):
    first_cue: int = Field(description="Index of the first transcript line in the clip")
    last_cue: int = Field(description="Index of the last transcript line in the clip")
    title: str = Field(description="On-screen title for the clip, at most 7 words")
    why: str = Field(description="One sentence: why this works as a standalone short")
    score: int = Field(description="0-100, how likely it is to hold a viewer")


class ClipPlan(BaseModel):
    clips: list[ClipPick]


@dataclass
class Clip:
    start: float
    end: float
    title: str
    why: str
    score: int
    cues: list[Cue]

    @property
    def duration(self) -> float:
        return round(self.end - self.start, 2)

    @property
    def text(self) -> str:
        return " ".join(c.text for c in self.cues)


HOOK_WORDS = re.compile(
    r"\b(why|how|secret|mistake|never|always|nobody|everyone|truth|actually|stop|biggest|worst|best|"
    r"surprising|wrong|the reason|here's|imagine|what if)\b",
    re.I,
)
STRONG = re.compile(r"\b(love|hate|scared|crazy|insane|changed|failed|lost|won|quit|fired|broke|million)\b", re.I)


def _score(window: list[Cue]) -> tuple[int, list[str]]:
    first = window[0].text
    text = " ".join(c.text for c in window)
    dur = window[-1].end - window[0].start
    reasons, s = [], 40.0
    if first.rstrip().endswith("?") or HOOK_WORDS.search(first):
        s += 18
        reasons.append("opens with a hook")
    if len(HOOK_WORDS.findall(first)) >= 2:
        s += 10
    if re.match(r"^(and|but|so|because|which|that)\b", first.strip(), re.I):
        s -= 15
        reasons.append("starts mid-thought")
    if re.match(r"^(okay|ok|well|thanks|thank you|welcome|um|uh)\b", first.strip(), re.I):
        s -= 20
        reasons.append("slow start")
    nums = len(re.findall(r"\d", text))
    if nums:
        s += min(12, 3 * nums)
        reasons.append("has concrete numbers")
    strong = len(STRONG.findall(text))
    if strong:
        s += min(10, 4 * strong)
        reasons.append("emotional language")
    if window[-1].text.rstrip().endswith((".", "!", "?")):
        s += 8
        reasons.append("ends on a full sentence")
    else:
        s -= 10
    s -= abs(dur - 38) * 0.4  # 30-45 s is the sweet spot
    return int(max(0, min(100, round(s)))), reasons


def find_clips_offline(cues: list[Cue], k: int = 3, min_len: float = 20, max_len: float = 60) -> list[Clip]:
    cands: list[tuple[int, int, int, list[str]]] = []
    for i in range(len(cues)):
        for j in range(i, len(cues)):
            dur = cues[j].end - cues[i].start
            if dur > max_len:
                break
            if dur >= min_len:
                sc, why = _score(cues[i : j + 1])
                cands.append((sc, i, j, why))
    cands.sort(key=lambda c: (-c[0], c[1]))
    picked: list[Clip] = []
    used: list[tuple[float, float]] = []
    for sc, i, j, why in cands:
        a, b = cues[i].start, cues[j].end
        if any(a < e and b > s for s, e in used):
            continue
        words = re.sub(r"[^\w\s'%€$-]", "", cues[i].text).split()
        title = " ".join(words[:7])
        picked.append(Clip(a, b, title, ", ".join(why) or "steady pacing", sc, cues[i : j + 1]))
        used.append((a, b))
        if len(picked) == k:
            break
    return sorted(picked, key=lambda c: -c.score)


class ClaudeClipPicker:
    SYSTEM = (
        "You are a short-form video editor. From a numbered transcript, choose the moments that work as standalone "
        "20-60 second vertical clips: a strong first line, one complete idea, a satisfying last line. Clips must not "
        "overlap. Prefer specific stories, numbers and opinions over introductions and housekeeping."
    )

    def __init__(self, client: Any | None = None, model: str = "claude-opus-5-5") -> None:
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client, self.model = client, model

    @staticmethod
    def available() -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))

    def pick(self, cues: list[Cue], k: int = 3) -> list[Clip]:
        lines = "\n".join(f"[{n}] {c.start:.1f}-{c.end:.1f}s {c.text}" for n, c in enumerate(cues))
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=self.SYSTEM,
            messages=[{"role": "user", "content": f"Pick the best {k} clips.\n\n<transcript>\n{lines}\n</transcript>"}],
            output_format=ClipPlan,
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        plan: ClipPlan | None = response.parsed_output
        if plan is None:
            raise RuntimeError("Claude did not return a clip plan.")
        out = []
        for p in plan.clips[:k]:
            i, j = max(0, p.first_cue), min(len(cues) - 1, p.last_cue)
            if j < i:
                continue
            out.append(Clip(cues[i].start, cues[j].end, p.title, p.why, p.score, cues[i : j + 1]))
        return out


# --------------------------------------------------------------- rendering
def _overlay(clip: Clip, t: float, w: int, h: int, style: str) -> Image.Image:
    th = theme(style)
    s = w / 1080
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    # title card at the top for the first 4 seconds, then a small label
    a = 1.0 if t < 4 else max(0.0, 1 - (t - 4) / 0.4)
    if a > 0:
        f = font(int(64 * s))
        d.rounded_rectangle([60 * s, 170 * s, w - 60 * s, 330 * s], radius=28 * s, fill=rgba(th.accent, 0.95 * a))
        d.text((w / 2, 250 * s), clip.title, font=f, fill=rgba(th.accent_text, a), anchor="mm")
    # captions
    words = []
    for c in clip.cues:
        words += word_times(c.text, c.start - clip.start, c.end - clip.start)
    group = next((g for g in chunks(words) if g[0].start <= t < g[-1].end + 0.1), None)
    if group:
        f = font(int(64 * s))
        space = d.textlength(" ", font=f) + 10 * s
        widths = [d.textlength(x.text, font=f) for x in group]
        x = (w - sum(widths) - space * (len(group) - 1)) / 2
        y = h * 0.70 + (1 - ease_out((t - group[0].start) / 0.18)) * 16 * s
        for word, wd in zip(group, widths, strict=True):
            now = word.start <= t < word.end
            if now:
                d.rounded_rectangle(
                    [x - 11 * s, y - 10 * s, x + wd + 11 * s, y + f.size + 6 * s],
                    radius=14 * s,
                    fill=rgba(th.accent, 0.95),
                )
            else:
                d.text((x + 3 * s, y + 4 * s), word.text, font=f, fill=(0, 0, 0, 150))
            d.text((x, y), word.text, font=f, fill=rgba(th.accent_text if now else th.text, 1))
            x += wd + space
    return layer


def render_clip(
    video: str | Path,
    clip: Clip,
    out: str | Path,
    width: int = 720,
    height: int = 1280,
    fps: int = 30,
    style: str = "aurora",
) -> Path:
    """Cut [start, end], reframe to 9:16 (video centred over a blurred fill), burn captions."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    ff = ffmpeg_exe()
    graph = (
        f"[0:v]fps={fps},split[a][b];"
        f"[a]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},boxblur=20:2,"
        f"eq=brightness=-0.12[bg];"
        f"[b]scale={width}:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2-H*0.06,format=rgb24[v]"
    )
    reader = subprocess.Popen(
        [ff, "-loglevel", "error", "-ss", f"{clip.start:.3f}", "-t", f"{clip.duration:.3f}", "-i", str(video),
         "-filter_complex", graph, "-map", "[v]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE,
    )  # fmt: skip
    writer = subprocess.Popen(
        [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
         "-r", str(fps), "-i", "-", "-ss", f"{clip.start:.3f}", "-t", f"{clip.duration:.3f}", "-i", str(video),
         "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE,
    )  # fmt: skip
    assert reader.stdout is not None and writer.stdin is not None
    size = width * height * 3
    k = 0
    try:
        while True:
            raw = reader.stdout.read(size)
            if len(raw) < size:
                break
            frame = Image.frombytes("RGB", (width, height), raw).convert("RGBA")
            frame = Image.alpha_composite(frame, _overlay(clip, k / fps, width, height, style))
            writer.stdin.write(frame.convert("RGB").tobytes())
            k += 1
    finally:
        writer.stdin.close()
        reader.wait()
        code = writer.wait()
    if code != 0 or k == 0:
        raise RuntimeError("ffmpeg could not render the clip")
    return out
