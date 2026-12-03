"""Colour themes. The browser studio (web/index.html) uses the same values."""

from __future__ import annotations

from dataclasses import dataclass

RGB = tuple[int, int, int]


@dataclass(frozen=True)
class Theme:
    name: str
    base: RGB
    orbs: tuple[RGB, RGB, RGB]
    accent: RGB
    accent_text: RGB
    text: RGB
    muted: RGB
    chords: tuple[tuple[int, ...], ...]  # MIDI notes for the music bed


THEMES = {
    "aurora": Theme(
        "aurora",
        (8, 8, 16),
        ((88, 70, 255), (0, 200, 190), (190, 60, 255)),
        (124, 255, 203),
        (8, 8, 16),
        (245, 245, 250),
        (170, 170, 190),
        ((57, 60, 64, 67), (53, 57, 60, 64), (48, 52, 55, 60), (55, 59, 62, 67)),
    ),
    "sunset": Theme(
        "sunset",
        (14, 7, 10),
        ((255, 94, 58), (255, 170, 60), (200, 40, 110)),
        (255, 200, 87),
        (20, 8, 8),
        (255, 246, 238),
        (210, 180, 170),
        ((53, 57, 60, 64), (55, 59, 62, 65), (57, 60, 64, 67), (52, 55, 59, 64)),
    ),
    "ocean": Theme(
        "ocean",
        (5, 10, 18),
        ((20, 110, 255), (0, 210, 255), (60, 60, 200)),
        (110, 220, 255),
        (4, 12, 24),
        (238, 246, 255),
        (160, 185, 210),
        ((50, 54, 57, 62), (52, 55, 59, 62), (47, 50, 54, 57), (45, 52, 55, 59)),
    ),
    "forest": Theme(
        "forest",
        (6, 12, 9),
        ((40, 170, 100), (170, 210, 80), (20, 110, 90)),
        (190, 240, 120),
        (8, 16, 10),
        (240, 250, 240),
        (165, 195, 170),
        ((55, 59, 62, 66), (52, 55, 59, 62), (50, 54, 57, 62), (57, 60, 64, 67)),
    ),
    "mono": Theme(
        "mono",
        (9, 9, 11),
        ((120, 120, 140), (70, 70, 90), (160, 160, 175)),
        (255, 255, 255),
        (9, 9, 11),
        (245, 245, 247),
        (160, 160, 170),
        ((57, 60, 64, 67), (55, 59, 62, 65), (53, 57, 60, 64), (52, 55, 59, 64)),
    ),
}


def theme(name: str) -> Theme:
    return THEMES.get(name, THEMES["aurora"])
