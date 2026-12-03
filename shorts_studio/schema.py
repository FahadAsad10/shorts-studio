"""The storyboard: the one format every part of the studio speaks.

Claude (or the offline writer) produces it, the Python renderer turns it into an MP4,
and the browser studio plays and exports the same JSON.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Style = Literal["aurora", "sunset", "ocean", "mono", "forest"]
Visual = Literal["title", "stat", "point", "quote", "cta"]


class Scene(BaseModel):
    headline: str = Field(description="Big on-screen text, at most 7 words")
    narration: str = Field(description="What the voiceover says and the captions show, 8-28 words")
    visual: Visual = Field(description="title for the hook, stat for a number, point for a tip, quote, cta for the end")
    stat: str | None = Field(
        default=None, description="The number to animate when visual is stat, e.g. '€244k' or '73%'"
    )
    emphasis: list[str] = Field(default_factory=list, description="1-3 words from the narration to highlight")


class Storyboard(BaseModel):
    title: str
    hook: str = Field(description="The first line, written to stop the scroll in under 2 seconds")
    style: Style = "aurora"
    handle: str = "@yourbrand"
    scenes: list[Scene] = Field(min_length=3, max_length=9)
    caption: str = Field(description="Post caption for TikTok / Reels / Shorts, 1-2 sentences")
    hashtags: list[str] = Field(default_factory=list, description="3-6 hashtags without the # sign")


WORDS_PER_SECOND = 2.6
MIN_SCENE, MAX_SCENE = 2.2, 7.5


def scene_duration(scene: Scene) -> float:
    """Seconds on screen: long enough to read the captions at a natural speaking pace."""
    words = len(scene.narration.split())
    return round(min(MAX_SCENE, max(MIN_SCENE, words / WORDS_PER_SECOND + 0.6)), 2)


def total_duration(board: Storyboard) -> float:
    return round(sum(scene_duration(s) for s in board.scenes), 2)
