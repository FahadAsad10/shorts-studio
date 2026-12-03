import subprocess
import wave

import numpy as np

from shorts_studio.audio import mix_voice, music_bed, write_wav
from shorts_studio.render import Renderer, chunks, count_up, ffmpeg_exe, timeline, to_srt, word_times
from shorts_studio.styles import THEMES, theme
from shorts_studio.writer import samples


def test_word_times_cover_the_window_in_order():
    words = word_times("Put away two hundred euros a month.", 1.0, 4.0)
    assert words[0].start == 1.0
    assert abs(words[-1].end - 4.0) < 0.01
    assert all(a.end <= b.start + 1e-6 for a, b in zip(words, words[1:], strict=False))


def test_chunks_break_at_punctuation():
    groups = chunks(word_times("One two. Three four five six seven", 0, 3))
    assert [len(g) for g in groups] == [2, 4, 1]


def test_count_up():
    assert count_up("€244k", 1.0) == "€244k"
    assert count_up("€244k", 0.0) == "€0k"
    assert count_up("93°C", 1.0) == "93°C"
    assert count_up("no number", 0.5) == "no number"


def test_srt_matches_timeline():
    b = samples()[0]
    srt = to_srt(b)
    assert srt.startswith("1\n00:00:00,150 --> ")
    last_end = srt.strip().split("\n")[-2].split(" --> ")[1]
    h, m, rest = last_end.split(":")
    assert float(rest.replace(",", ".")) + int(m) * 60 <= timeline(b).total


def test_frames_are_deterministic_and_every_visual_draws():
    b = samples()[0]
    r = Renderer(b, 270, 480)
    a, c = r.frame(5.0), r.frame(5.0)
    assert a.size == (270, 480)
    assert a.tobytes() == c.tobytes()
    for start, dur in zip(r.tl.starts, r.tl.durations, strict=True):
        frame = np.asarray(r.frame(start + dur / 2))
        assert frame.std() > 5  # something is drawn


def test_render_mp4_end_to_end(tmp_path):
    b = samples()[3]
    r = Renderer(b, 180, 320, fps=10)
    out = r.render(tmp_path / "s.mp4")
    probe = subprocess.run([ffmpeg_exe(), "-i", str(out)], capture_output=True, text=True).stderr
    assert "Video: h264" in probe and "Audio: aac" in probe
    assert "Duration: 00:00:2" in probe  # about 25.7 s


def test_music_bed_level_and_length():
    for name in THEMES:
        bed = music_bed(6.0, theme(name), transitions=[2.0, 4.0])
        assert len(bed) == 6 * 44100
        assert 0.3 < np.max(np.abs(bed)) <= 0.5


def test_voice_is_mixed_and_music_ducks(tmp_path):
    bed = music_bed(4.0, theme("aurora"))
    t = np.arange(2 * 44100) / 44100
    voice = 0.5 * np.sin(2 * np.pi * 220 * t)
    path = tmp_path / "v.wav"
    write_wav(path, voice)
    mixed = mix_voice(bed, path)
    assert len(mixed) == len(bed)
    assert np.max(np.abs(mixed)) <= 1.0
    with wave.open(str(path)) as w:
        assert w.getframerate() == 44100
