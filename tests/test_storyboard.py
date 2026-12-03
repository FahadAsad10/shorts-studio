import json
from types import SimpleNamespace

import pytest

from shorts_studio.__main__ import main
from shorts_studio.schema import Scene, Storyboard, scene_duration, total_duration
from shorts_studio.writer import ClaudeWriter, offline_storyboard, samples

ARTICLE = (
    "Most people quit the gym by February. Motivation fades after about 3 weeks. "
    "Habits last longer than motivation does. Book your workouts like meetings. "
    "Start with 20 minutes, not 90."
)


def test_samples_are_valid_and_short_form_length():
    boards = samples()
    assert len(boards) == 5
    for b in boards:
        assert 20 <= total_duration(b) <= 60
        assert b.scenes[-1].visual == "cta"
        for s in b.scenes:
            assert len(s.headline.split()) <= 7
            for word in s.emphasis:
                assert word.lower() in s.narration.lower()


def test_scene_duration_follows_reading_speed():
    short = Scene(headline="Hi", narration="Two words", visual="title")
    long = Scene(headline="Hi", narration=" ".join(["word"] * 60), visual="point")
    assert scene_duration(short) == 2.2
    assert scene_duration(long) == 7.5


def test_offline_writer_from_article():
    b = offline_storyboard(ARTICLE, style="ocean", handle="@gym")
    assert b.style == "ocean" and b.handle == "@gym"
    assert b.scenes[0].visual == "title"
    assert b.scenes[-1].visual == "cta"
    stats = [s.stat for s in b.scenes if s.visual == "stat"]
    assert any("3" in s for s in stats)


def test_offline_writer_from_bare_topic():
    b = offline_storyboard("saving money")
    assert len(b.scenes) >= 4
    assert "saving money" in b.scenes[0].narration


def test_claude_writer_uses_structured_output():
    board = samples()[0]
    calls = []

    def parse(**kw):
        calls.append(kw)
        return SimpleNamespace(stop_reason="end_turn", parsed_output=board.model_copy())

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    out = ClaudeWriter(client=client).write("compound interest", style="mono", handle="@me")
    assert out.style == "mono" and out.handle == "@me"
    assert calls[0]["output_format"] is Storyboard
    assert calls[0]["model"] == "claude-opus-5-5"
    assert "compound interest" in calls[0]["messages"][0]["content"]


def test_claude_writer_refusal_raises():
    client = SimpleNamespace(
        beta=SimpleNamespace(
            messages=SimpleNamespace(parse=lambda **kw: SimpleNamespace(stop_reason="refusal", parsed_output=None))
        )
    )
    with pytest.raises(RuntimeError):
        ClaudeWriter(client=client).write("x")


def test_cli_write_offline(tmp_path):
    out = tmp_path / "b.json"
    main(["write", ARTICLE, "--offline", "-o", str(out)])
    Storyboard.model_validate(json.loads(out.read_text()))
