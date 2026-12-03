"""Turn a topic or a long text into a storyboard.

ClaudeWriter asks Claude for a validated Storyboard (structured outputs).
offline_storyboard() is a free, deterministic fallback used by the demo and tests:
it cuts the text into scenes, finds numbers to animate and words to highlight.
"""

from __future__ import annotations

import json
import os
import re
from importlib import resources
from typing import Any

from .schema import Scene, Storyboard

MODEL = "claude-opus-5-5"

SYSTEM = """You write scripts for vertical short videos (TikTok, Reels, YouTube Shorts), 25-45 seconds long.

Write for someone scrolling with the sound off:
- Scene 1 is the hook: a specific, surprising promise or question in the first 2 seconds. No "In this video".
- 4-7 scenes in total. Each headline is at most 7 words and makes sense alone.
- Narration is plain spoken language, 8-28 words per scene, one idea per scene.
- Use a stat scene only for a real number from the source or simple arithmetic you can show. Never invent statistics.
- If the source is a long article or transcript, keep its facts and its voice; cut everything else.
- The last scene is a short call to action (visual "cta").
- emphasis: 1-3 words copied exactly from that scene's narration.
- Health, money or legal topics: keep it general and add a one-line caution where it matters."""


class ClaudeWriter:
    def __init__(self, client: Any | None = None, model: str = MODEL) -> None:
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client
        self.model = model

    @staticmethod
    def available() -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))

    def write(self, source: str, style: str = "aurora", handle: str = "@yourbrand") -> Storyboard:
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": f"Style: {style}. Handle: {handle}.\n\n"
                    f"Topic or source text:\n<source>\n{source}\n</source>",
                }
            ],
            output_format=Storyboard,
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise RuntimeError("Claude declined to write this storyboard; try another topic.")
        board: Storyboard = response.parsed_output
        board.style, board.handle = style, handle  # type: ignore[assignment]
        return board


# ---------------------------------------------------------------- offline
STOP_WORDS = (
    "a an the and or but if then so to of in on for with at by from as is are was were be been it its "
    "this that these those you your we our they their i me my he she his her them do does did not no can "
    "will just than very more most into out up about over also have has had what which who when where "
    "why how all any each"
)
STOP = frozenset(STOP_WORDS.split())
NUMBER = re.compile(
    r"(?:[€$£]\s?)?\d[\d,.]*\s?(?:%|percent|°C|min(?:utes)?|hours?|days?|weeks?|months?|years?|k\b|m\b|x\b)?", re.I
)


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text.strip())
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“€$£])", text)
    return [p.strip() for p in parts if len(p.split()) >= 3]


def _headline(sentence: str, limit: int = 6) -> str:
    words = re.sub(r"[\"“”]", "", sentence).rstrip(".!?").split()
    if len(words) <= limit:
        return " ".join(words)
    keep = [w for w in words if w.lower().strip(",;:") not in STOP] or words
    return " ".join(keep[:limit]).rstrip(",;:")


def _emphasis(sentence: str) -> list[str]:
    words = [w.strip(",.;:!?\"'()") for w in sentence.split()]
    candidates = [w for w in words if w and w.lower() not in STOP and (len(w) >= 6 or any(c.isdigit() for c in w))]
    ranked = sorted(dict.fromkeys(candidates), key=lambda w: (-any(c.isdigit() for c in w), -len(w)))
    return ranked[:2]


def _trim(sentence: str, max_words: int = 28) -> str:
    words = sentence.split()
    return sentence if len(words) <= max_words else " ".join(words[:max_words]).rstrip(",;:") + "…"


def offline_storyboard(source: str, style: str = "aurora", handle: str = "@yourbrand") -> Storyboard:
    """Rule-based storyboard. Good enough to preview; Claude writes the real script."""
    sentences = _sentences(source)
    if not sentences:  # a bare topic like "how to save money"
        topic = source.strip().rstrip(".?!") or "Your topic"
        sentences = [
            f"Here is the one thing most people get wrong about {topic.lower()}.",
            "Start small, with a single step you can take today.",
            "Repeat it until it feels automatic, then add the next step.",
            "Track what changes so you can see that it works.",
        ]
    picked = sentences[:6]
    hook = picked[0]
    scenes = [Scene(headline=_headline(hook), narration=_trim(hook), visual="title", emphasis=_emphasis(hook))]
    for s in picked[1:]:
        num = NUMBER.search(s)
        has_stat = bool(num and any(c.isdigit() for c in num.group(0)) and len(num.group(0).strip()) >= 2)
        quote = s.startswith(('"', "“")) or len(s.split()) <= 9
        scenes.append(
            Scene(
                headline=_headline(s),
                narration=_trim(s.strip('"“”')),
                visual="stat" if has_stat else ("quote" if quote else "point"),
                stat=num.group(0).strip() if has_stat and num else None,
                emphasis=_emphasis(s),
            )
        )
    scenes.append(
        Scene(
            headline="Follow for more", narration="Follow for more ideas like this.", visual="cta", emphasis=["Follow"]
        )
    )
    tags = [w.lower() for w in re.findall(r"[A-Za-z]{5,}", source) if w.lower() not in STOP]
    hashtags = list(dict.fromkeys(tags))[:4] or ["shorts"]
    return Storyboard(
        title=_headline(hook, 8),
        hook=hook,
        style=style,  # type: ignore[arg-type]
        handle=handle,
        scenes=scenes[:9],
        caption=_trim(hook, 30),
        hashtags=hashtags,
    )


def samples() -> list[Storyboard]:
    data = json.loads(resources.files("shorts_studio").joinpath("samples.json").read_text(encoding="utf-8"))
    return [Storyboard.model_validate(d) for d in data]
