import subprocess
from pathlib import Path
from types import SimpleNamespace

from shorts_studio.clips import ClaudeClipPicker, ClipPick, ClipPlan, find_clips_offline, parse_srt, render_clip
from shorts_studio.render import ffmpeg_exe

SRT = (Path(__file__).parent.parent / "examples" / "small-shop-podcast.srt").read_text()


def test_parse_srt():
    cues = parse_srt(SRT)
    assert len(cues) == 35
    assert cues[0].start == 0.5
    assert cues[0].text.startswith("Welcome back")
    assert all(c.end > c.start for c in cues)


def test_offline_picks_are_valid_and_find_the_hook():
    cues = parse_srt(SRT)
    clips = find_clips_offline(cues, k=3)
    assert len(clips) == 3
    for c in clips:
        assert 20 <= c.duration <= 60
    spans = sorted((c.start, c.end) for c in clips)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:], strict=False))
    assert clips[0].title.startswith("Here's the biggest mistake")


def test_claude_picker_maps_cue_indexes():
    cues = parse_srt(SRT)
    plan = ClipPlan(clips=[ClipPick(first_cue=8, last_cue=13, title="My biggest mistake", why="story", score=90)])
    client = SimpleNamespace(
        beta=SimpleNamespace(messages=SimpleNamespace(parse=lambda **kw: SimpleNamespace(parsed_output=plan)))
    )
    clips = ClaudeClipPicker(client=client).pick(cues, k=1)
    assert clips[0].start == cues[8].start and clips[0].end == cues[13].end
    assert len(clips[0].cues) == 6


def test_render_clip_reframes_to_vertical(tmp_path):
    src = tmp_path / "talk.mp4"
    subprocess.run(
        [ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=10:duration=8",
         "-f", "lavfi", "-i", "sine=duration=8", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
         "-shortest", str(src)],
        check=True,
    )  # fmt: skip
    cues = parse_srt(
        "1\n00:00:01,000 --> 00:00:03,000\nHello there friend.\n\n2\n00:00:03,000 --> 00:00:05,000\nBye now.\n"
    )
    from shorts_studio.clips import Clip

    clip = Clip(1.0, 5.0, "Test", "", 50, cues)
    out = render_clip(src, clip, tmp_path / "c.mp4", width=180, height=320, fps=10)
    probe = subprocess.run([ffmpeg_exe(), "-i", str(out)], capture_output=True, text=True).stderr
    assert "180x320" in probe
